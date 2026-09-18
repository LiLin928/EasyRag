"""测试分段编辑和删除功能。"""
import uuid
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import asset_service
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.models.metadata import KbMetadataField
from app.exceptions import BizException, ErrorCode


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