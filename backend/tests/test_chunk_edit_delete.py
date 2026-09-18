"""测试分段编辑和删除功能。"""
import uuid
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import asset_service
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.models.metadata import KbMetadataField
from app.exceptions import BizException, ErrorCode
from app.security.password import hash_password
from app.security.jwt import create_access_token


# 使用服务层定义的常量
MAX_CHUNK_CONTENT_LENGTH = asset_service._MAX_CHUNK_CONTENT_LENGTH


@pytest.mark.asyncio
async def test_update_chunk_content_success(session: AsyncSession):
    """测试成功更新分段内容。"""
    # 准备：创建用户、知识库、文档、分段
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,
        name=f"测试知识库_{uuid.uuid4().hex[:8]}",
        retrieval_mode="chunk",
    )
    session.add(kb)
    await session.flush()

    # 创建元数据字段定义
    author_field = KbMetadataField(
        id=uuid.uuid4(),
        kb_id=kb.id,
        key="author",
        name="作者",
        scope="chunk",
        data_type="string",
        required=False,
        filterable=True,
    )
    category_field = KbMetadataField(
        id=uuid.uuid4(),
        kb_id=kb.id,
        key="category",
        name="分类",
        scope="chunk",
        data_type="string",
        required=False,
        filterable=True,
    )
    session.add(author_field)
    session.add(category_field)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        kb_id=kb.id,
        user_id=user.id,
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
        id=uuid.uuid4(),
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
        user_id=str(user.id),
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


@pytest.mark.asyncio
async def test_update_chunk_content_empty(session: AsyncSession):
    """测试更新分段内容为空时抛出异常。"""
    # 准备：创建用户、知识库、文档、分段
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,
        name=f"测试知识库_{uuid.uuid4().hex[:8]}",
        retrieval_mode="chunk",
    )
    session.add(kb)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        kb_id=kb.id,
        user_id=user.id,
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
        id=uuid.uuid4(),
        kb_id=str(kb.id),
        document_id=doc.id,
        content="原始内容",
        char_count=4,
        seq=0,
        enabled=True,
    )
    session.add(chunk)
    await session.commit()
    chunk_id = str(chunk.id)

    # 执行与断言
    with pytest.raises(BizException) as exc_info:
        await asset_service.update_chunk_content(
            chunk_id=chunk_id,
            user_id=str(user.id),
            content="",
        )

    assert exc_info.value.code == ErrorCode.PARAM_ERROR
    assert "分段内容不能为空" in exc_info.value.message


@pytest.mark.asyncio
async def test_update_chunk_content_too_long(session: AsyncSession):
    """测试更新分段内容超过10000字符时抛出异常。"""
    # 准备：创建用户、知识库、文档、分段
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,
        name=f"测试知识库_{uuid.uuid4().hex[:8]}",
        retrieval_mode="chunk",
    )
    session.add(kb)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        kb_id=kb.id,
        user_id=user.id,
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
        id=uuid.uuid4(),
        kb_id=str(kb.id),
        document_id=doc.id,
        content="原始内容",
        char_count=4,
        seq=0,
        enabled=True,
    )
    session.add(chunk)
    await session.commit()
    chunk_id = str(chunk.id)

    # 执行与断言
    long_content = "x" * (MAX_CHUNK_CONTENT_LENGTH + 1)
    with pytest.raises(BizException) as exc_info:
        await asset_service.update_chunk_content(
            chunk_id=chunk_id,
            user_id=str(user.id),
            content=long_content,
        )

    assert exc_info.value.code == ErrorCode.PARAM_ERROR
    assert f"超过{MAX_CHUNK_CONTENT_LENGTH}字符限制" in exc_info.value.message


@pytest.mark.asyncio
async def test_delete_chunks_single(session: AsyncSession):
    """测试成功删除单个分段。"""
    from unittest.mock import AsyncMock, MagicMock, patch

    # 准备：创建用户、知识库、文档、分段
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,
        name=f"测试知识库_{uuid.uuid4().hex[:8]}",
        retrieval_mode="chunk",
    )
    session.add(kb)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        kb_id=kb.id,
        user_id=user.id,
        name="test.pdf",
        ext="pdf",
        size=1024,
        mode="fast",
        status="done",
        file_key="test.pdf",
        chunk_count=2,
    )
    session.add(doc)
    await session.flush()

    chunk1 = Chunk(
        id=uuid.uuid4(),
        kb_id=str(kb.id),
        document_id=doc.id,
        content="内容1",
        char_count=3,
        seq=0,
        metadata_={},
        enabled=True,
    )
    chunk2 = Chunk(
        id=uuid.uuid4(),
        kb_id=str(kb.id),
        document_id=doc.id,
        content="内容2",
        char_count=3,
        seq=1,
        metadata_={},
        enabled=True,
    )
    session.add_all([chunk1, chunk2])
    await session.commit()
    chunk1_id = str(chunk1.id)
    user_id = str(user.id)

    # 构造一个替换 async_session() 的上下文管理器 patch
    def _patch_session(sess):
        """构造一个替换 async_session() 的上下文管理器 patch。"""
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=sess)
        ctx.__aexit__ = AsyncMock(return_value=None)
        return patch.object(asset_service, "async_session", return_value=ctx)

    # 使用patch使delete_chunks使用fixture提供的session
    with _patch_session(session):
        result = await asset_service.delete_chunks([chunk1_id], user_id)

    # 断言：返回结果正确
    assert result["deleted"] == 1
    assert result["failed"] == 0

    # 断言：chunk已从数据库删除
    result_chunk = await session.execute(
        select(Chunk).where(Chunk.id == uuid.UUID(chunk1_id))
    )
    assert result_chunk.scalar_one_or_none() is None

    # 断言：文档chunk_count已更新
    await session.refresh(doc)
    assert doc.chunk_count == 1


@pytest.mark.asyncio
async def test_delete_chunks_batch(session: AsyncSession):
    """测试批量删除多个分段。"""
    from unittest.mock import AsyncMock, MagicMock, patch

    # 准备：创建用户、知识库、文档、分段
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,
        name=f"测试知识库_{uuid.uuid4().hex[:8]}",
        retrieval_mode="chunk",
    )
    session.add(kb)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        kb_id=kb.id,
        user_id=user.id,
        name="test.pdf",
        ext="pdf",
        size=1024,
        mode="fast",
        status="done",
        file_key="test.pdf",
        chunk_count=5,
    )
    session.add(doc)
    await session.flush()

    chunks = []
    for i in range(5):
        chunks.append(Chunk(
            id=uuid.uuid4(),
            kb_id=str(kb.id),
            document_id=doc.id,
            content=f"内容{i}",
            char_count=3,
            seq=i,
            metadata_={},
            enabled=True,
        ))
    session.add_all(chunks)
    await session.commit()
    chunk_ids = [str(c.id) for c in chunks[:3]]
    user_id = str(user.id)
    doc_id = doc.id

    # 构造一个替换 async_session() 的上下文管理器 patch
    def _patch_session(sess):
        """构造一个替换 async_session() 的上下文管理器 patch。"""
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=sess)
        ctx.__aexit__ = AsyncMock(return_value=None)
        return patch.object(asset_service, "async_session", return_value=ctx)

    # 使用patch使delete_chunks使用fixture提供的session
    with _patch_session(session):
        result = await asset_service.delete_chunks(chunk_ids, user_id)

    # 断言：返回结果正确
    assert result["deleted"] == 3
    assert result["failed"] == 0

    # 断言：chunk已从数据库删除，剩余2个
    remaining = await session.execute(
        select(Chunk).where(Chunk.document_id == doc_id)
    )
    assert len(remaining.scalars().all()) == 2

    # 断言：文档chunk_count已更新
    await session.refresh(doc)
    assert doc.chunk_count == 2


# ============== API 集成测试 ==============


@pytest.fixture
async def test_user(session: AsyncSession):
    """创建测试用户。"""
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_{uuid.uuid4().hex[:8]}",
        hashed_password=hash_password("password123"),
    )
    session.add(user)
    await session.flush()
    return user


@pytest.fixture
def auth_headers(test_user: User):
    """创建认证头。"""
    token = create_access_token(test_user.id)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_api_update_chunk_content(client: AsyncClient, test_user: User, auth_headers: dict):
    """测试更新分段内容 API。"""
    from unittest.mock import AsyncMock, MagicMock, patch
    from app.api.deps import get_current_user

    # 创建模拟的chunk对象
    mock_chunk = MagicMock()
    mock_chunk.id = uuid.uuid4()
    mock_chunk.content = "修改后的内容"
    mock_chunk.char_count = 6
    mock_chunk.metadata_ = {"author": "李四", "category": "技术"}
    mock_chunk.embedding_model = None
    mock_chunk.document_id = uuid.uuid4()
    mock_chunk.kb_id = str(uuid.uuid4())
    mock_chunk.seq = 0
    mock_chunk.enabled = True
    mock_chunk.embedding = None

    # 创建模拟的数据库会话
    mock_session = AsyncMock()

    # 创建模拟的 async_session 上下文管理器
    class MockAsyncSessionContext:
        async def __aenter__(self):
            return mock_session
        async def __aexit__(self, *args):
            pass

    # 模拟 get_current_user 返回测试用户
    async def mock_get_current_user():
        return test_user

    # 使用 patch
    with patch('app.api.v2.assets.async_session', return_value=MockAsyncSessionContext()), \
         patch('app.services.asset_service.async_session', return_value=MockAsyncSessionContext()), \
         patch('app.services.asset_service.update_chunk_content', new_callable=AsyncMock) as mock_update:

        # 设置模拟返回值
        mock_update.return_value = mock_chunk

        # 覆盖依赖
        client._transport.app.dependency_overrides[get_current_user] = mock_get_current_user

        # 调用 API
        response = await client.patch(
            f"/api/v2/chunks/{mock_chunk.id}/content",
            json={
                "content": "修改后的内容",
                "metadata": {"author": "李四", "category": "技术"}
            },
            headers=auth_headers,
        )

        # 清理依赖覆盖
        client._transport.app.dependency_overrides.clear()

    # 断言响应
    assert response.status_code == 200
    data = response.json()
    assert data["code"] == 0
    assert data["data"]["content"] == "修改后的内容"
    assert data["data"]["char_count"] == 6
    assert data["data"]["metadata"]["author"] == "李四"
    assert data["data"]["metadata"]["category"] == "技术"
    assert data["data"]["embedding_model"] is None


@pytest.mark.asyncio
async def test_api_delete_single_chunk(client: AsyncClient, test_user: User, auth_headers: dict):
    """测试删除单个分段 API。"""
    from unittest.mock import AsyncMock, MagicMock, patch
    from app.api.deps import get_current_user

    # 创建模拟的chunk对象
    mock_chunk = MagicMock()
    mock_chunk.id = uuid.uuid4()
    mock_chunk.document_id = uuid.uuid4()

    # 创建模拟的document对象
    mock_doc = MagicMock()
    mock_doc.chunk_count = 1

    # 创建模拟的数据库会话
    mock_session = AsyncMock()

    # 设置session.get返回模拟文档
    async def mock_get(cls, doc_id):
        return mock_doc
    mock_session.get = mock_get

    # 创建模拟的 async_session 上下文管理器
    class MockAsyncSessionContext:
        async def __aenter__(self):
            return mock_session
        async def __aexit__(self, *args):
            pass

    # 模拟 get_current_user 返回测试用户
    async def mock_get_current_user():
        return test_user

    # 使用 patch
    with patch('app.api.v2.assets.async_session', return_value=MockAsyncSessionContext()), \
         patch('app.services.asset_service.async_session', return_value=MockAsyncSessionContext()), \
         patch('app.services.asset_service._chunk_from', new_callable=AsyncMock) as mock_chunk_from, \
         patch('app.services.asset_service.delete_chunks', new_callable=AsyncMock) as mock_delete:

        # 设置模拟返回值
        mock_chunk_from.return_value = mock_chunk
        mock_delete.return_value = {"deleted": 1, "failed": 0}

        # 覆盖依赖
        client._transport.app.dependency_overrides[get_current_user] = mock_get_current_user

        # 调用 API
        response = await client.delete(
            f"/api/v2/chunks/{mock_chunk.id}",
            headers=auth_headers,
        )

        # 清理依赖覆盖
        client._transport.app.dependency_overrides.clear()

    # 断言响应
    assert response.status_code == 200
    data = response.json()
    assert data["code"] == 0
    assert data["data"]["deleted"] is True
    assert data["data"]["document_chunk_count"] == 1


@pytest.mark.asyncio
async def test_api_delete_batch_chunks(client: AsyncClient, test_user: User, auth_headers: dict):
    """测试批量删除分段 API。"""
    from unittest.mock import AsyncMock, patch
    from app.api.deps import get_current_user

    # 创建模拟的chunk ID列表
    chunk_ids = [str(uuid.uuid4()) for _ in range(3)]

    # 创建模拟的数据库会话
    mock_session = AsyncMock()

    # 创建模拟的 async_session 上下文管理器
    class MockAsyncSessionContext:
        async def __aenter__(self):
            return mock_session
        async def __aexit__(self, *args):
            pass

    # 模拟 get_current_user 返回测试用户
    async def mock_get_current_user():
        return test_user

    # 使用 patch
    with patch('app.api.v2.assets.async_session', return_value=MockAsyncSessionContext()), \
         patch('app.services.asset_service.async_session', return_value=MockAsyncSessionContext()), \
         patch('app.services.asset_service.delete_chunks', new_callable=AsyncMock) as mock_delete:

        # 设置模拟返回值
        mock_delete.return_value = {"deleted": 3, "failed": 0}

        # 覆盖依赖
        client._transport.app.dependency_overrides[get_current_user] = mock_get_current_user

        # 调用 API
        response = await client.post(
            "/api/v2/chunks/batch-delete",
            json={"ids": chunk_ids},
            headers=auth_headers,
        )

        # 清理依赖覆盖
        client._transport.app.dependency_overrides.clear()

    # 断言响应
    assert response.status_code == 200
    data = response.json()
    assert data["code"] == 0
    assert data["data"]["deleted"] == 3
    assert data["data"]["failed"] == 0


@pytest.mark.asyncio
async def test_update_chunk_content_unauthorized(client: AsyncClient, test_user: User, auth_headers: dict):
    """测试无权限更新分段内容。"""
    from unittest.mock import AsyncMock, patch
    from app.api.deps import get_current_user

    # 创建另一个用户
    other_user = User(
        id=uuid.uuid4(),
        username=f"other_user_{uuid.uuid4().hex[:8]}",
        hashed_password=hash_password("password123"),
    )

    # 创建模拟的chunk ID
    chunk_id = str(uuid.uuid4())

    # 创建模拟的数据库会话
    mock_session = AsyncMock()

    # 创建模拟的 async_session 上下文管理器
    class MockAsyncSessionContext:
        async def __aenter__(self):
            return mock_session
        async def __aexit__(self, *args):
            pass

    # 模拟 get_current_user 返回测试用户
    async def mock_get_current_user():
        return test_user

    # 使用 patch
    with patch('app.api.v2.assets.async_session', return_value=MockAsyncSessionContext()), \
         patch('app.services.asset_service.async_session', return_value=MockAsyncSessionContext()), \
         patch('app.services.asset_service.update_chunk_content', new_callable=AsyncMock) as mock_update:

        # 设置模拟抛出权限异常
        mock_update.side_effect = BizException(ErrorCode.FORBIDDEN, "无权访问该分段")

        # 覆盖依赖
        client._transport.app.dependency_overrides[get_current_user] = mock_get_current_user

        # 尝试用test_user的token修改other_user的分段
        response = await client.patch(
            f"/api/v2/chunks/{chunk_id}/content",
            json={"content": "修改内容"},
            headers=auth_headers,
        )

        # 清理依赖覆盖
        client._transport.app.dependency_overrides.clear()

    # 断言：应该返回权限错误
    assert response.status_code == 200
    data = response.json()
    assert data["code"] == ErrorCode.FORBIDDEN