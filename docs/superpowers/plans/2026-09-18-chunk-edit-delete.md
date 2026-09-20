# 知识库分段修改功能实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现知识库分段的编辑内容和删除功能，支持单个和批量操作，自动触发向量化。

**Architecture:** 采用三层架构 - API层处理HTTP请求/响应，服务层处理业务逻辑和权限校验，ORM层处理数据持久化。编辑时清空向量并异步触发重建，删除时更新文档统计。

**Tech Stack:** FastAPI (API), SQLAlchemy 2.0 async (ORM), Pydantic (Schema), Celery (异步任务), Vue 3 + TypeScript (前端), Element Plus (UI)

---

## 文件结构映射

**后端新增/修改文件：**
- `backend/app/api/v2/assets.py` - 添加 3 个 API 端点
- `backend/app/services/asset_service.py` - 添加 2 个服务方法
- `backend/tests/test_chunk_edit_delete.py` - 新增测试文件（服务层 + API 集成测试）

**前端新增/修改文件：**
- `frontend/src/views/knowledge/components/ChunkContentEditor.vue` - 新增编辑器组件
- `frontend/src/views/knowledge/components/SegmentsTab.vue` - 修改操作列和批量操作栏
- `frontend/src/api/knowledge.ts` - 添加 API 调用方法
- `frontend/src/stores/knowledge.ts` - 添加 store 方法

---

## Task 1: 后端服务层 - 更新分段内容功能

**Files:**
- Create: `backend/tests/test_chunk_edit_delete.py`
- Modify: `backend/app/services/asset_service.py:148-208`

- [ ] **Step 1: 编写失败测试 - 更新分段内容成功场景**

```python
# backend/tests/test_chunk_edit_delete.py
"""测试分段编辑和删除功能。"""
import pytest
from app.services import asset_service
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.knowledge_base import KnowledgeBase
from app.exceptions import BizException, ErrorCode


@pytest.mark.asyncio
async def test_update_chunk_content_success(async_client, test_user):
    """测试成功更新分段内容。"""
    # 准备：创建知识库、文档、分段
    async with async_client.app.state.async_session() as session:
        kb = KnowledgeBase(
            name="测试知识库",
            user_id=test_user.id,
            retrieval_mode="chunk",
        )
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id,
            user_id=test_user.id,
            name="test.pdf",
            ext="pdf",
            size=1024,
            mode="fast",
            status="done",
            file_key="test.pdf",
        )
        session.add(doc)
        await session.flush()

        chunk = Chunk(
            kb_id=str(kb.id),
            document_id=doc.id,
            content="原始内容",
            char_count=4,
            seq=0,
            metadata_={"author": "张三"},
            enabled=True,
        )
        session.add(chunk)
        await session.commit()
        chunk_id = str(chunk.id)

    # 执行：更新内容
    updated = await asset_service.update_chunk_content(
        chunk_id=chunk_id,
        user_id=str(test_user.id),
        content="修改后的内容",
        metadata={"author": "李四", "category": "技术"},
    )

    # 断言
    assert updated.content == "修改后的内容"
    assert updated.char_count == 6
    assert updated.metadata_["author"] == "李四"
    assert updated.metadata_["category"] == "技术"
    assert updated.embedding is None
    assert updated.embedding_model is None
```

- [ ] **Step 2: 运行测试验证失败**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_update_chunk_content_success -v
```

预期输出：`FAILED` - `AttributeError: module 'app.services.asset_service' has no attribute 'update_chunk_content'`

- [ ] **Step 3: 实现服务方法 - update_chunk_content**

```python
# backend/app/services/asset_service.py (在文件末尾添加)
async def update_chunk_content(
    chunk_id: str,
    user_id: str,
    content: str,
    metadata: dict | None = None
) -> Chunk:
    """更新分段内容和元数据，触发重新向量化。

    Args:
        chunk_id: 分段ID
        user_id: 用户ID
        content: 新的内容文本
        metadata: 可选的元数据更新

    Returns:
        更新后的Chunk对象

    Raises:
        BizException: 分段不存在、无权限、内容验证失败
    """
    # 1. 验证内容
    if not content or not content.strip():
        raise BizException(ErrorCode.PARAM_ERROR, "分段内容不能为空")

    if len(content) > 10000:
        raise BizException(ErrorCode.PARAM_ERROR, "分段内容超过10000字符限制")

    # 2. 查询分段并验证权限
    async with async_session() as session:
        chunk = await _chunk_from(session, chunk_id, user_id, for_update=True)

        # 3. 更新字段
        chunk.content = content.strip()
        chunk.char_count = len(content.strip())
        chunk.embedding = None
        chunk.embedding_model = None

        if metadata is not None:
            clean = await _clean_metadata(
                session,
                chunk.kb_id,
                user_id,
                "chunk",
                metadata,
                require_complete=False,
            )
            current = dict(chunk.metadata_ or {})
            current.update(clean)
            chunk.metadata_ = current

        session.add(chunk)
        await session.commit()
        await session.refresh(chunk)

    # 4. 触发向量化（异步，失败不影响保存）
    try:
        from app.core.celery_app import celery_app
        celery_app.send_task(
            "app.worker.tasks.parse_tasks.reembed_chunks",
            args=[str(chunk.kb_id), [str(chunk.document_id)], [str(chunk.id)]],
            queue="parse",
        )
    except Exception as e:
        import logging
        logging.error(f"Failed to submit reembed task: {e}")
        # 不抛出异常，保存已成功

    return chunk
```

- [ ] **Step 4: 运行测试验证通过**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_update_chunk_content_success -v
```

预期输出：`PASSED`

- [ ] **Step 5: 提交代码**

```bash
git add backend/tests/test_chunk_edit_delete.py backend/app/services/asset_service.py
git commit -m "feat: add update_chunk_content service method"
```

---

## Task 2: 后端服务层 - 内容验证测试

**Files:**
- Modify: `backend/tests/test_chunk_edit_delete.py`

- [ ] **Step 1: 编写测试 - 空内容验证**

```python
# backend/tests/test_chunk_edit_delete.py (添加到文件末尾)
@pytest.mark.asyncio
async def test_update_chunk_content_empty(async_client, test_user):
    """测试空内容抛出异常。"""
    async with async_client.app.state.async_session() as session:
        kb = KnowledgeBase(name="测试KB", user_id=test_user.id, retrieval_mode="chunk")
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id, user_id=test_user.id, name="test.pdf",
            ext="pdf", size=1024, mode="fast", status="done", file_key="test.pdf"
        )
        session.add(doc)
        await session.flush()

        chunk = Chunk(
            kb_id=str(kb.id), document_id=doc.id, content="原始内容",
            char_count=4, seq=0, metadata_={}, enabled=True
        )
        session.add(chunk)
        await session.commit()
        chunk_id = str(chunk.id)

    with pytest.raises(BizException) as exc:
        await asset_service.update_chunk_content(
            chunk_id=chunk_id, user_id=str(test_user.id), content=""
        )

    assert exc.value.code == ErrorCode.PARAM_ERROR
    assert "不能为空" in exc.value.message
```

- [ ] **Step 2: 运行测试验证通过**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_update_chunk_content_empty -v
```

预期输出：`PASSED`

- [ ] **Step 3: 编写测试 - 超长内容验证**

```python
# backend/tests/test_chunk_edit_delete.py (添加到文件末尾)
@pytest.mark.asyncio
async def test_update_chunk_content_too_long(async_client, test_user):
    """测试超长内容抛出异常。"""
    async with async_client.app.state.async_session() as session:
        kb = KnowledgeBase(name="测试KB", user_id=test_user.id, retrieval_mode="chunk")
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id, user_id=test_user.id, name="test.pdf",
            ext="pdf", size=1024, mode="fast", status="done", file_key="test.pdf"
        )
        session.add(doc)
        await session.flush()

        chunk = Chunk(
            kb_id=str(kb.id), document_id=doc.id, content="原始内容",
            char_count=4, seq=0, metadata_={}, enabled=True
        )
        session.add(chunk)
        await session.commit()
        chunk_id = str(chunk.id)

    long_content = "x" * 10001

    with pytest.raises(BizException) as exc:
        await asset_service.update_chunk_content(
            chunk_id=chunk_id, user_id=str(test_user.id), content=long_content
        )

    assert exc.value.code == ErrorCode.PARAM_ERROR
    assert "10000字符限制" in exc.value.message
```

- [ ] **Step 4: 运行测试验证通过**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_update_chunk_content_too_long -v
```

预期输出：`PASSED`

- [ ] **Step 5: 提交代码**

```bash
git add backend/tests/test_chunk_edit_delete.py
git commit -m "test: add validation tests for chunk content update"
```

---

## Task 3: 后端服务层 - 删除分段功能

**Files:**
- Modify: `backend/tests/test_chunk_edit_delete.py`
- Modify: `backend/app/services/asset_service.py:210-248`

- [ ] **Step 1: 编写测试 - 成功删除单个分段**

```python
# backend/tests/test_chunk_edit_delete.py (添加到文件末尾)
@pytest.mark.asyncio
async def test_delete_chunks_single(async_client, test_user):
    """测试成功删除单个分段。"""
    async with async_client.app.state.async_session() as session:
        kb = KnowledgeBase(name="测试KB", user_id=test_user.id, retrieval_mode="chunk")
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id, user_id=test_user.id, name="test.pdf",
            ext="pdf", size=1024, mode="fast", status="done",
            file_key="test.pdf", chunk_count=2
        )
        session.add(doc)
        await session.flush()

        chunk1 = Chunk(
            kb_id=str(kb.id), document_id=doc.id, content="内容1",
            char_count=3, seq=0, metadata_={}, enabled=True
        )
        chunk2 = Chunk(
            kb_id=str(kb.id), document_id=doc.id, content="内容2",
            char_count=3, seq=1, metadata_={}, enabled=True
        )
        session.add_all([chunk1, chunk2])
        await session.commit()
        chunk1_id = str(chunk1.id)
        doc_id = str(doc.id)

    # 执行删除
    result = await asset_service.delete_chunks([chunk1_id], str(test_user.id))

    # 断言结果
    assert result["deleted"] == 1
    assert result["failed"] == 0

    # 断言数据库状态
    async with async_client.app.state.async_session() as session:
        # 分段已删除
        remaining = await session.execute(
            select(Chunk).where(Chunk.document_id == doc_id)
        )
        assert len(remaining.scalars().all()) == 1

        # 文档chunk_count已更新
        doc = await session.get(Document, doc_id)
        assert doc.chunk_count == 1
```

- [ ] **Step 2: 运行测试验证失败**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_delete_chunks_single -v
```

预期输出：`FAILED` - `AttributeError: module 'app.services.asset_service' has no attribute 'delete_chunks'`

- [ ] **Step 3: 实现服务方法 - delete_chunks**

```python
# backend/app/services/asset_service.py (在 update_chunk_content 后添加)
async def delete_chunks(chunk_ids: list[str], user_id: str) -> dict:
    """批量删除分段。

    Args:
        chunk_ids: 分段ID列表
        user_id: 用户ID

    Returns:
        {"deleted": 删除数量, "failed": 失败数量}
    """
    deleted_count = 0
    failed_count = 0

    async with async_session() as session:
        for chunk_id in chunk_ids:
            try:
                # 验证权限并删除
                chunk = await _chunk_from(session, chunk_id, user_id, for_update=False)

                # 更新文档的chunk_count
                doc = await session.get(Document, chunk.document_id)
                if doc:
                    doc.chunk_count = max(0, doc.chunk_count - 1)
                    session.add(doc)

                # 删除chunk
                await session.delete(chunk)
                deleted_count += 1

            except BizException:
                failed_count += 1

        await session.commit()

    return {"deleted": deleted_count, "failed": failed_count}
```

需要在文件顶部添加导入：

```python
# 在文件开头的导入部分添加
from sqlalchemy import delete, func, or_, select
```

- [ ] **Step 4: 运行测试验证通过**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_delete_chunks_single -v
```

预期输出：`PASSED`

- [ ] **Step 5: 提交代码**

```bash
git add backend/tests/test_chunk_edit_delete.py backend/app/services/asset_service.py
git commit -m "feat: add delete_chunks service method"
```

---

## Task 4: 后端服务层 - 批量删除测试

**Files:**
- Modify: `backend/tests/test_chunk_edit_delete.py`

- [ ] **Step 1: 编写测试 - 批量删除多个分段**

```python
# backend/tests/test_chunk_edit_delete.py (添加到文件末尾)
@pytest.mark.asyncio
async def test_delete_chunks_batch(async_client, test_user):
    """测试批量删除多个分段。"""
    async with async_client.app.state.async_session() as session:
        kb = KnowledgeBase(name="测试KB", user_id=test_user.id, retrieval_mode="chunk")
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id, user_id=test_user.id, name="test.pdf",
            ext="pdf", size=1024, mode="fast", status="done",
            file_key="test.pdf", chunk_count=5
        )
        session.add(doc)
        await session.flush()

        chunks = []
        for i in range(5):
            chunks.append(Chunk(
                kb_id=str(kb.id), document_id=doc.id, content=f"内容{i}",
                char_count=3, seq=i, metadata_={}, enabled=True
            ))
        session.add_all(chunks)
        await session.commit()
        chunk_ids = [str(c.id) for c in chunks[:3]]
        doc_id = str(doc.id)

    # 执行批量删除
    result = await asset_service.delete_chunks(chunk_ids, str(test_user.id))

    # 断言结果
    assert result["deleted"] == 3
    assert result["failed"] == 0

    # 断言数据库状态
    async with async_client.app.state.async_session() as session:
        remaining = await session.execute(
            select(Chunk).where(Chunk.document_id == doc_id)
        )
        assert len(remaining.scalars().all()) == 2

        doc = await session.get(Document, doc_id)
        assert doc.chunk_count == 2
```

- [ ] **Step 2: 运行测试验证通过**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_delete_chunks_batch -v
```

预期输出：`PASSED`

- [ ] **Step 3: 提交代码**

```bash
git add backend/tests/test_chunk_edit_delete.py
git commit -m "test: add batch delete chunks test"
```

---

## Task 5: 后端 API 层 - 更新分段内容端点

**Files:**
- Modify: `backend/tests/test_chunk_edit_delete.py`
- Modify: `backend/app/api/v2/assets.py`

- [ ] **Step 1: 编写 API 集成测试**

```python
# backend/tests/test_chunk_edit_delete.py (添加到文件末尾)
@pytest.mark.asyncio
async def test_api_update_chunk_content(async_client, test_user, auth_headers):
    """测试更新分段内容 API。"""
    # 准备数据
    async with async_client.app.state.async_session() as session:
        kb = KnowledgeBase(name="测试KB", user_id=test_user.id, retrieval_mode="chunk")
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id, user_id=test_user.id, name="test.pdf",
            ext="pdf", size=1024, mode="fast", status="done", file_key="test.pdf"
        )
        session.add(doc)
        await session.flush()

        chunk = Chunk(
            kb_id=str(kb.id), document_id=doc.id, content="原始内容",
            char_count=4, seq=0, metadata_={"author": "张三"}, enabled=True
        )
        session.add(chunk)
        await session.commit()
        chunk_id = str(chunk.id)

    # 调用 API
    response = await async_client.patch(
        f"/api/v2/chunks/{chunk_id}/content",
        json={
            "content": "修改后的内容",
            "metadata": {"author": "李四", "category": "技术"}
        },
        headers=auth_headers,
    )

    # 断言响应
    assert response.status_code == 200
    data = response.json()
    assert data["code"] == 0
    assert data["data"]["content"] == "修改后的内容"
    assert data["data"]["char_count"] == 6
    assert data["data"]["metadata"]["author"] == "李四"
    assert data["data"]["metadata"]["category"] == "技术"
    assert data["data"]["embedding_model"] is None
```

- [ ] **Step 2: 运行测试验证失败**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_api_update_chunk_content -v
```

预期输出：`FAILED` - `404 Not Found`

- [ ] **Step 3: 添加 API 路由**

```python
# backend/app/api/v2/assets.py (在文件末尾添加)

class ChunkContentUpdate(BaseModel):
    content: str
    metadata: dict | None = None


@router.patch("/chunks/{chunk_id}/content")
async def update_chunk_content(
    chunk_id: str, body: ChunkContentUpdate, me=Depends(get_current_user)
):
    """更新分段内容和元数据。

    Args:
        chunk_id: 分段 ID
        body: 更新内容（content 必填，metadata 可选）

    Returns:
        更新后的分段信息
    """
    chunk = await asset_service.update_chunk_content(
        chunk_id, me.id, body.content, body.metadata
    )
    return ok(asset_service.asset_output(chunk, "chunk"))
```

- [ ] **Step 4: 运行测试验证通过**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_api_update_chunk_content -v
```

预期输出：`PASSED`

- [ ] **Step 5: 提交代码**

```bash
git add backend/tests/test_chunk_edit_delete.py backend/app/api/v2/assets.py
git commit -m "feat: add PATCH /chunks/{id}/content API endpoint"
```

---

## Task 6: 后端 API 层 - 删除分段端点

**Files:**
- Modify: `backend/tests/test_chunk_edit_delete.py`
- Modify: `backend/app/api/v2/assets.py`

- [ ] **Step 1: 编写 API 测试 - 删除单个分段**

```python
# backend/tests/test_chunk_edit_delete.py (添加到文件末尾)
@pytest.mark.asyncio
async def test_api_delete_single_chunk(async_client, test_user, auth_headers):
    """测试删除单个分段 API。"""
    async with async_client.app.state.async_session() as session:
        kb = KnowledgeBase(name="测试KB", user_id=test_user.id, retrieval_mode="chunk")
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id, user_id=test_user.id, name="test.pdf",
            ext="pdf", size=1024, mode="fast", status="done",
            file_key="test.pdf", chunk_count=2
        )
        session.add(doc)
        await session.flush()

        chunk = Chunk(
            kb_id=str(kb.id), document_id=doc.id, content="内容",
            char_count=2, seq=0, metadata_={}, enabled=True
        )
        session.add(chunk)
        await session.commit()
        chunk_id = str(chunk.id)

    response = await async_client.delete(
        f"/api/v2/chunks/{chunk_id}",
        headers=auth_headers,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["code"] == 0
    assert data["data"]["deleted"] is True
    assert data["data"]["document_chunk_count"] == 1
```

- [ ] **Step 2: 编写 API 测试 - 批量删除**

```python
# backend/tests/test_chunk_edit_delete.py (添加到文件末尾)
@pytest.mark.asyncio
async def test_api_delete_batch_chunks(async_client, test_user, auth_headers):
    """测试批量删除分段 API。"""
    async with async_client.app.state.async_session() as session:
        kb = KnowledgeBase(name="测试KB", user_id=test_user.id, retrieval_mode="chunk")
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id, user_id=test_user.id, name="test.pdf",
            ext="pdf", size=1024, mode="fast", status="done",
            file_key="test.pdf", chunk_count=5
        )
        session.add(doc)
        await session.flush()

        chunks = []
        for i in range(5):
            chunks.append(Chunk(
                kb_id=str(kb.id), document_id=doc.id, content=f"内容{i}",
                char_count=3, seq=i, metadata_={}, enabled=True
            ))
        session.add_all(chunks)
        await session.commit()
        chunk_ids = [str(c.id) for c in chunks[:3]]

    response = await async_client.post(
        "/api/v2/chunks/batch-delete",
        json={"ids": chunk_ids},
        headers=auth_headers,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["code"] == 0
    assert data["data"]["deleted"] == 3
    assert data["data"]["failed"] == 0
```

- [ ] **Step 3: 运行测试验证失败**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_api_delete_single_chunk tests/test_chunk_edit_delete.py::test_api_delete_batch_chunks -v
```

预期输出：`FAILED` - `404 Not Found`

- [ ] **Step 4: 添加 API 路由**

```python
# backend/app/api/v2/assets.py (在 update_chunk_content 后添加)

class BatchDelete(BaseModel):
    ids: list[str] = Field(min_length=1)


@router.delete("/chunks/{chunk_id}")
async def delete_single_chunk(chunk_id: str, me=Depends(get_current_user)):
    """删除单个分段。

    Args:
        chunk_id: 分段 ID

    Returns:
        {"deleted": true, "document_chunk_count": 更新后的文档分段数}
    """
    async with async_session() as session:
        chunk = await asset_service._chunk_from(session, chunk_id, me.id)
        doc_id = chunk.document_id

    result = await asset_service.delete_chunks([chunk_id], me.id)

    # 获取更新后的文档分段数
    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        doc_chunk_count = doc.chunk_count if doc else 0

    return ok({
        "deleted": result["deleted"] > 0,
        "document_chunk_count": doc_chunk_count,
    })


@router.post("/chunks/batch-delete")
async def batch_delete_chunks(body: BatchDelete, me=Depends(get_current_user)):
    """批量删除分段。

    Args:
        body: 分段 ID 列表

    Returns:
        {"deleted": 删除数量, "failed": 失败数量}
    """
    result = await asset_service.delete_chunks(body.ids, me.id)
    return ok(result)
```

- [ ] **Step 5: 运行测试验证通过**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_api_delete_single_chunk tests/test_chunk_edit_delete.py::test_api_delete_batch_chunks -v
```

预期输出：`PASSED`

- [ ] **Step 6: 提交代码**

```bash
git add backend/tests/test_chunk_edit_delete.py backend/app/api/v2/assets.py
git commit -m "feat: add DELETE /chunks/{id} and POST /chunks/batch-delete API endpoints"
```

---

## Task 7: 后端权限和错误处理测试

**Files:**
- Modify: `backend/tests/test_chunk_edit_delete.py`

- [ ] **Step 1: 编写权限测试**

```python
# backend/tests/test_chunk_edit_delete.py (添加到文件末尾)
@pytest.mark.asyncio
async def test_update_chunk_content_unauthorized(async_client, test_user, auth_headers):
    """测试无权限更新分段内容。"""
    from app.models.user import User
    from app.security.password import hash_password

    # 创建另一个用户
    async with async_client.app.state.async_session() as session:
        other_user = User(
            username="other",
            password_hash=hash_password("password"),
            role="user",
        )
        session.add(other_user)
        await session.flush()

        kb = KnowledgeBase(name="测试KB", user_id=other_user.id, retrieval_mode="chunk")
        session.add(kb)
        await session.flush()

        doc = Document(
            kb_id=kb.id, user_id=other_user.id, name="test.pdf",
            ext="pdf", size=1024, mode="fast", status="done", file_key="test.pdf"
        )
        session.add(doc)
        await session.flush()

        chunk = Chunk(
            kb_id=str(kb.id), document_id=doc.id, content="内容",
            char_count=2, seq=0, metadata_={}, enabled=True
        )
        session.add(chunk)
        await session.commit()
        chunk_id = str(chunk.id)

    response = await async_client.patch(
        f"/api/v2/chunks/{chunk_id}/content",
        json={"content": "修改内容"},
        headers=auth_headers,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["code"] == ErrorCode.FORBIDDEN
```

- [ ] **Step 2: 运行测试验证通过**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py::test_update_chunk_content_unauthorized -v
```

预期输出：`PASSED`

- [ ] **Step 3: 提交代码**

```bash
git add backend/tests/test_chunk_edit_delete.py
git commit -m "test: add permission test for chunk content update"
```

---

## Task 8: 前端 API 层 - 添加调用方法

**Files:**
- Modify: `frontend/src/api/knowledge.ts`

- [ ] **Step 1: 添加 API 方法**

```typescript
// frontend/src/api/knowledge.ts (在文件末尾添加)

// ========== 分段内容编辑和删除 ==========

export function updateChunkContent(
  chunkId: string,
  data: { content: string; metadata?: Record<string, unknown> }
): Promise<ChunkAsset> {
  return request.patch(`/chunks/${chunkId}/content`, data)
}

export function deleteSingleChunk(chunkId: string): Promise<{
  deleted: boolean
  document_chunk_count: number
}> {
  return request.delete(`/chunks/${chunkId}`)
}

export function batchDeleteChunks(ids: string[]): Promise<{
  deleted: number
  failed: number
}> {
  return request.post('/chunks/batch-delete', { ids })
}
```

- [ ] **Step 2: 提交代码**

```bash
git add frontend/src/api/knowledge.ts
git commit -m "feat: add chunk content update and delete API methods"
```

---

## Task 9: 前端 Store 层 - 添加操作方法

**Files:**
- Modify: `frontend/src/stores/knowledge.ts`

- [ ] **Step 1: 添加 store 方法**

```typescript
// frontend/src/stores/knowledge.ts (在 queueReembedding 后添加)

  async function updateChunkContent(
    kbId: string,
    chunkId: string,
    content: string,
    metadata?: Record<string, unknown>
  ): Promise<ChunkAsset> {
    const requestEpoch = kbRequestEpoch
    const parentChild = currentKb.value?.retrieval_mode === 'parent_child'
    // 注意：父子模式的子分段暂不支持内容编辑
    const chunk = await kbApi.updateChunkContent(chunkId, { content, metadata })
    if (!isKbResponseCurrent(kbId, requestEpoch)) return chunk
    const index = chunkList.value.findIndex((item) => item.id === chunk.id)
    if (index > -1) chunkList.value[index] = chunk
    return chunk
  }

  async function deleteChunks(kbId: string, chunkIds: string[]): Promise<void> {
    const requestEpoch = kbRequestEpoch
    const parentChild = currentKb.value?.retrieval_mode === 'parent_child'
    // 注意：父子模式的子分段暂不支持删除
    let result: { deleted: number; failed: number }
    if (chunkIds.length === 1) {
      const res = await kbApi.deleteSingleChunk(chunkIds[0])
      result = { deleted: res.deleted ? 1 : 0, failed: res.deleted ? 0 : 1 }
    } else {
      result = await kbApi.batchDeleteChunks(chunkIds)
    }
    if (!isKbResponseCurrent(kbId, requestEpoch)) return
    // 刷新列表
    await loadChunks(kbId, chunkFilter.value)
  }
```

- [ ] **Step 2: 在 store 返回中暴露方法**

```typescript
// frontend/src/stores/knowledge.ts (在 return 语句中添加)
    // 分段操作
    loadChunks,
    loadChildChunks,
    saveChunkMetadata,
    setChunkEnabled,
    queueReembedding,
    updateChunkContent,
    deleteChunks,
```

- [ ] **Step 3: 提交代码**

```bash
git add frontend/src/stores/knowledge.ts
git commit -m "feat: add updateChunkContent and deleteChunks store methods"
```

---

## Task 10: 前端组件 - ChunkContentEditor

**Files:**
- Create: `frontend/src/views/knowledge/components/ChunkContentEditor.vue`

- [ ] **Step 1: 创建编辑器组件**

```vue
<!-- frontend/src/views/knowledge/components/ChunkContentEditor.vue -->
<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { useKnowledgeStore } from '@/stores/knowledge'
import type { ChunkAsset, MetadataField } from '@/types/knowledge'

interface Props {
  visible: boolean
  kbId: string
  chunk: ChunkAsset | null
}

const props = defineProps<Props>()
const emit = defineEmits<{
  'update:visible': [value: boolean]
  saved: [chunk: ChunkAsset]
}>()

const knowledgeStore = useKnowledgeStore()

const content = ref('')
const metadata = ref<Record<string, unknown>>({})
const saving = ref(false)
const advancedExpanded = ref(false)

const charCount = computed(() => content.value.length)

const chunkFields = computed<MetadataField[]>(() =>
  knowledgeStore.metadataFields.filter(
    (field) => field.kb_id === props.kbId && field.scope === 'chunk' && field.editable
  )
)

watch(
  () => props.chunk,
  (newChunk) => {
    if (newChunk) {
      content.value = newChunk.content
      metadata.value = { ...newChunk.metadata }
    }
  },
  { immediate: true }
)

async function handleSave(): Promise<void> {
  if (!content.value.trim()) {
    ElMessage.warning('分段内容不能为空')
    return
  }
  if (content.value.length > 10000) {
    ElMessage.warning('分段内容不能超过 10000 字符')
    return
  }

  saving.value = true
  try {
    const updated = await knowledgeStore.updateChunkContent(
      props.kbId,
      props.chunk!.id,
      content.value,
      Object.keys(metadata.value).length > 0 ? metadata.value : undefined
    )
    ElMessage.success('保存成功')
    emit('saved', updated)
    emit('update:visible', false)
  } catch (error) {
    // 错误已在 store 中处理
  } finally {
    saving.value = false
  }
}

function handleCancel(): void {
  emit('update:visible', false)
}
</script>

<template>
  <el-dialog
    :model-value="visible"
    @update:model-value="emit('update:visible', $event)"
    title="编辑分段内容"
    width="680px"
    :close-on-click-modal="false"
  >
    <div v-if="chunk" class="editor-container">
      <!-- 元信息 -->
      <div class="meta-info">
        <el-tag size="small">文档：{{ chunk.document_name }}</el-tag>
        <el-tag v-if="chunk.section_path" size="small" style="margin-left: 8px">
          章节：{{ chunk.section_path }}
        </el-tag>
        <el-tag v-if="chunk.page_number" size="small" style="margin-left: 8px">
          页码：第 {{ chunk.page_number }} 页
        </el-tag>
      </div>

      <!-- 内容编辑区 -->
      <el-input
        v-model="content"
        type="textarea"
        :rows="12"
        placeholder="请输入分段内容"
        maxlength="10000"
        show-word-limit
      />

      <div class="char-count">
        字符数：{{ charCount }}
      </div>

      <!-- 高级设置 -->
      <el-collapse v-if="chunkFields.length > 0" v-model="advancedExpanded">
        <el-collapse-item title="元数据设置" name="advanced">
          <el-form label-width="100px">
            <el-form-item
              v-for="field in chunkFields"
              :key="field.id"
              :label="field.name"
            >
              <el-input
                v-if="field.data_type === 'text'"
                v-model="metadata[field.key]"
                :placeholder="`请输入${field.name}`"
              />
              <el-input-number
                v-else-if="field.data_type === 'number'"
                v-model="metadata[field.key]"
                :placeholder="`请输入${field.name}`"
              />
              <el-date-picker
                v-else-if="field.data_type === 'date'"
                v-model="metadata[field.key]"
                type="date"
                :placeholder="`请选择${field.name}`"
              />
              <el-select
                v-else-if="field.data_type === 'select'"
                v-model="metadata[field.key]"
                :placeholder="`请选择${field.name}`"
              >
                <el-option
                  v-for="option in field.options"
                  :key="option"
                  :label="option"
                  :value="option"
                />
              </el-select>
            </el-form-item>
          </el-form>
        </el-collapse-item>
      </el-collapse>
    </div>

    <template #footer>
      <el-button @click="handleCancel">取消</el-button>
      <el-button type="primary" :loading="saving" @click="handleSave">
        保存
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.editor-container {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.meta-info {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.char-count {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
```

- [ ] **Step 2: 提交代码**

```bash
git add frontend/src/views/knowledge/components/ChunkContentEditor.vue
git commit -m "feat: create ChunkContentEditor component"
```

---

## Task 11: 前端组件 - 修改 SegmentsTab

**Files:**
- Modify: `frontend/src/views/knowledge/components/SegmentsTab.vue`

- [ ] **Step 1: 导入编辑器组件并添加状态**

```vue
<!-- frontend/src/views/knowledge/components/SegmentsTab.vue -->
<!-- 在 <script setup> 开头添加导入 -->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useKnowledgeStore } from '@/stores/knowledge'
import MetadataEditor from './MetadataEditor.vue'
import ChunkContentEditor from './ChunkContentEditor.vue'  // 新增
import type { ChunkAsset, MetadataField } from '@/types/knowledge'

<!-- 在 editorMetadata 后添加状态 -->
const contentEditorVisible = ref(false)
const editingChunk = ref<ChunkAsset | null>(null)
```

- [ ] **Step 2: 添加编辑和删除方法**

```typescript
// frontend/src/views/knowledge/components/SegmentsTab.vue (在文件中添加)

// 打开内容编辑器
function openContentEditor(chunk: ChunkAsset): void {
  editingChunk.value = chunk
  contentEditorVisible.value = true
}

// 处理内容保存成功
function handleContentSaved(chunk: ChunkAsset): void {
  contentEditorVisible.value = false
  editingChunk.value = null
  void load()
}

// 删除确认
async function handleDeleteChunks(ids: string[]): Promise<void> {
  const message =
    ids.length === 1
      ? '确定要删除这个分段吗？删除后无法恢复。'
      : `确定要删除选中的 ${ids.length} 个分段吗？删除后无法恢复。`

  await ElMessageBox.confirm(message, '删除确认', {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning',
  })

  try {
    await knowledgeStore.deleteChunks(props.kbId, ids)
    ElMessage.success('删除成功')
    await load()
  } catch (error) {
    // 错误已在 store 中处理
  }
}
```

- [ ] **Step 3: 修改模板 - 添加操作按钮**

```vue
<!-- frontend/src/views/knowledge/components/SegmentsTab.vue -->
<!-- 在 <template> 中修改操作列 -->
<el-table-column label="操作" width="220" fixed="right" align="center">
  <template #default="{ row }">
    <el-tooltip content="详情" placement="top">
      <el-button
        icon="View"
        circle
        text
        type="primary"
        @click="drawerVisible = true; currentChunk = row"
      />
    </el-tooltip>
    <el-tooltip content="编辑内容" placement="top">
      <el-button
        icon="EditPen"
        circle
        text
        type="primary"
        @click="openContentEditor(row)"
      />
    </el-tooltip>
    <el-tooltip content="元数据" placement="top">
      <el-button
        icon="Edit"
        circle
        text
        type="primary"
        @click="editorMode = 'single'; editorIds = [row.id]; editorMetadata = { ...row.metadata }; editorVisible = true"
      />
    </el-tooltip>
    <el-tooltip content="重建向量" placement="top">
      <el-button
        icon="Refresh"
        circle
        text
        type="primary"
        @click="handleRebuild([row.id])"
      />
    </el-tooltip>
    <el-tooltip content="删除" placement="top">
      <el-button
        icon="Delete"
        circle
        text
        type="danger"
        @click="handleDeleteChunks([row.id])"
      />
    </el-tooltip>
  </template>
</el-table-column>
```

- [ ] **Step 4: 修改模板 - 批量操作栏**

```vue
<!-- frontend/src/views/knowledge/components/SegmentsTab.vue -->
<!-- 修改批量操作栏 -->
<div v-if="selectedIds.length" class="batch-bar">
  <span>已选 {{ selectedIds.length }} 项</span>
  <el-button
    v-if="selectedIds.length === 1"
    size="small"
    icon="EditPen"
    @click="openContentEditor(selectedChunks[0])"
  >
    编辑内容
  </el-button>
  <el-button size="small" icon="Edit" @click="editorMode = 'batch'; editorIds = selectedIds; editorMetadata = {}; editorVisible = true">
    批量元数据
  </el-button>
  <el-button size="small" icon="Open" @click="setEnabled(selectedIds, true)">
    批量启用
  </el-button>
  <el-button size="small" icon="TurnOff" @click="setEnabled(selectedIds, false)">
    批量禁用
  </el-button>
  <el-button size="small" icon="Refresh" @click="handleRebuild(selectedIds)">
    重建向量
  </el-button>
  <el-button size="small" icon="Delete" type="danger" @click="handleDeleteChunks(selectedIds)">
    批量删除
  </el-button>
</div>
```

- [ ] **Step 5: 添加编辑器组件到模板**

```vue
<!-- frontend/src/views/knowledge/components/SegmentsTab.vue -->
<!-- 在文件末尾添加 -->
<ChunkContentEditor
  v-model:visible="contentEditorVisible"
  :kb-id="props.kbId"
  :chunk="editingChunk"
  @saved="handleContentSaved"
/>
```

- [ ] **Step 6: 提交代码**

```bash
git add frontend/src/views/knowledge/components/SegmentsTab.vue
git commit -m "feat: integrate ChunkContentEditor and add delete functionality to SegmentsTab"
```

---

## Task 12: 运行完整测试套件

**Files:**
- 无文件修改，仅运行测试

- [ ] **Step 1: 运行后端所有测试**

```bash
cd backend
uv run pytest tests/test_chunk_edit_delete.py -v
```

预期输出：所有测试通过

- [ ] **Step 2: 运行完整测试套件确保无破坏性变更**

```bash
cd backend
uv run pytest -v
```

预期输出：所有测试通过

- [ ] **Step 3: 提交所有变更**

```bash
git add .
git commit -m "feat: complete chunk edit and delete functionality

- Backend: add update_chunk_content and delete_chunks service methods
- Backend: add PATCH /chunks/{id}/content API endpoint
- Backend: add DELETE /chunks/{id} and POST /chunks/batch-delete API endpoints
- Backend: add comprehensive unit and integration tests
- Frontend: create ChunkContentEditor component
- Frontend: integrate editor and delete buttons into SegmentsTab
- Frontend: add API and store methods for chunk operations
- All tests passing"
```

---

## 实施完成检查清单

- [ ] 后端服务层实现完成并测试通过
- [ ] 后端 API 层实现完成并测试通过
- [ ] 前端 API 层方法添加完成
- [ ] 前端 Store 方法添加完成
- [ ] 前端编辑器组件创建完成
- [ ] 前端 SegmentsTab 集成完成
- [ ] 所有测试通过（后端单元测试 + API 集成测试）
- [ ] 代码已提交到版本控制

---

**实施注意事项：**

1. **TDD 流程**：每个功能先写失败测试，再实现，最后验证通过
2. **频繁提交**：每完成一个小功能立即提交，便于回滚
3. **类型一致性**：确保前后端类型定义匹配
4. **权限验证**：所有操作必须验证用户权限
5. **错误处理**：妥善处理边界情况和错误场景
6. **向量化失败**：保存成功但向量化失败时，前端显示警告但不阻塞操作