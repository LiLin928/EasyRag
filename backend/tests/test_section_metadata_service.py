"""章节元数据服务单元测试。

测试章节元数据的创建、关键词提取、父子关系等功能。
"""
import uuid
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.section_metadata import SectionMetadata
from app.models.tree_node import TreeNode
from app.models.document import Document
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.services.section_metadata_service import SectionMetadataService
from app.schemas.section_metadata import SectionMetadataCreate


@pytest.mark.asyncio
async def test_create_section_metadata(session: AsyncSession):
    """测试创建章节元数据。"""
    # 1. 创建测试数据（使用随机用户名避免冲突）
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,  # 添加 user_id
        name=f"测试知识库_{uuid.uuid4().hex[:8]}",
        description="测试用知识库"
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
        file_key="test/test.pdf"
    )
    session.add(doc)
    await session.flush()

    # 创建树节点
    node1 = TreeNode(
        id=uuid.uuid4(),
        document_id=doc.id,
        level=0,
        title="第一章 概述",
        parent_content="这是第一章的内容，介绍基本概念。"
    )
    node2 = TreeNode(
        id=uuid.uuid4(),
        document_id=doc.id,
        level=1,
        title="1.1 背景",
        parent_id=node1.id,
        parent_content="这是第一节的背景介绍。"
    )
    session.add_all([node1, node2])
    await session.commit()

    # 2. 创建章节元数据
    service = SectionMetadataService(session)
    metadata_list = await service.create_section_metadata(
        document_id=str(doc.id),
        tree_nodes=[node1, node2],
        extract_keywords=True
    )

    # 3. 验证结果
    assert len(metadata_list) == 2

    # 验证第一个元数据
    metadata1 = metadata_list[0]
    assert metadata1.document_id == doc.id
    assert metadata1.tree_node_id == node1.id
    assert metadata1.level == 1  # TreeNode.level + 1
    assert metadata1.title == "第一章 概述"
    assert len(metadata1.keywords) > 0  # 应该提取到关键词

    # 验证第二个元数据
    metadata2 = metadata_list[1]
    assert metadata2.document_id == doc.id
    assert metadata2.tree_node_id == node2.id
    assert metadata2.level == 2
    assert metadata2.title == "1.1 背景"
    assert metadata2.parent_section_id == metadata1.id  # 父子关系


@pytest.mark.asyncio
async def test_extract_keywords(session: AsyncSession):
    """测试关键词提取。"""
    service = SectionMetadataService(session)

    # 测试关键词提取
    title = "财务报表分析"
    content = "本章节介绍财务报表的基本概念和分析方法。"
    keywords = service._extract_keywords(title, content, top_k=5)

    # 验证结果
    assert len(keywords) > 0
    assert len(keywords) <= 5
    # 关键词应该包含"财务"、"报表"等词
    assert any("财务" in kw or "报表" in kw for kw in keywords)


@pytest.mark.asyncio
async def test_parent_relation(session: AsyncSession):
    """测试父子章节关系。"""
    # 1. 创建测试数据
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_p_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,
        name=f"测试知识库_p_{uuid.uuid4().hex[:8]}",
        description="测试用知识库"
    )
    session.add(kb)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        kb_id=kb.id,
        user_id=user.id,
        name="test2.pdf",
        ext="pdf",
        size=1024,
        file_key="test/test2.pdf"
    )
    session.add(doc)
    await session.flush()

    # 创建树节点（三级结构）
    node1 = TreeNode(
        id=uuid.uuid4(),
        document_id=doc.id,
        level=0,
        title="第一章"
    )
    session.add(node1)
    await session.flush()

    node2 = TreeNode(
        id=uuid.uuid4(),
        document_id=doc.id,
        level=1,
        title="第一节",
        parent_id=node1.id
    )
    session.add(node2)
    await session.flush()

    node3 = TreeNode(
        id=uuid.uuid4(),
        document_id=doc.id,
        level=2,
        title="第一条",
        parent_id=node2.id
    )
    session.add(node3)
    await session.commit()

    # 2. 创建章节元数据
    service = SectionMetadataService(session)
    metadata_list = await service.create_section_metadata(
        document_id=str(doc.id),
        tree_nodes=[node1, node2, node3],
        extract_keywords=False
    )

    # 3. 验证父子关系
    assert len(metadata_list) == 3

    # 第一层
    metadata1 = metadata_list[0]
    assert metadata1.parent_section_id is None

    # 第二层
    metadata2 = metadata_list[1]
    assert metadata2.parent_section_id == metadata1.id

    # 第三层
    metadata3 = metadata_list[2]
    assert metadata3.parent_section_id == metadata2.id


@pytest.mark.asyncio
async def test_update_summary(session: AsyncSession):
    """测试更新摘要。"""
    # 1. 创建测试数据
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_s_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,
        name=f"测试知识库_s_{uuid.uuid4().hex[:8]}",
        description="测试用知识库"
    )
    session.add(kb)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        kb_id=kb.id,
        user_id=user.id,
        name="test3.pdf",
        ext="pdf",
        size=1024,
        file_key="test/test3.pdf"
    )
    session.add(doc)
    await session.flush()

    node = TreeNode(
        id=uuid.uuid4(),
        document_id=doc.id,
        level=0,
        title="测试章节"
    )
    session.add(node)
    await session.commit()

    # 创建元数据
    service = SectionMetadataService(session)
    metadata_list = await service.create_section_metadata(
        document_id=str(doc.id),
        tree_nodes=[node],
        extract_keywords=False
    )

    assert len(metadata_list) == 1
    metadata = metadata_list[0]
    assert metadata.summary is None

    # 2. 更新摘要
    updated_metadata = await service.update_summary(
        section_id=str(metadata.id),
        summary="这是一个测试摘要。",
        summary_model="gpt-3.5-turbo"
    )

    # 3. 验证结果
    assert updated_metadata is not None
    assert updated_metadata.summary == "这是一个测试摘要。"
    assert updated_metadata.summary_model == "gpt-3.5-turbo"


@pytest.mark.asyncio
async def test_get_by_document(session: AsyncSession):
    """测试按文档查询章节元数据。"""
    # 1. 创建测试数据
    user = User(
        id=uuid.uuid4(),
        username=f"test_user_g_{uuid.uuid4().hex[:8]}",
        hashed_password="hashed_password"
    )
    session.add(user)
    await session.flush()

    kb = KnowledgeBase(
        id=uuid.uuid4(),
        user_id=user.id,
        name=f"测试知识库_g_{uuid.uuid4().hex[:8]}",
        description="测试用知识库"
    )
    session.add(kb)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        kb_id=kb.id,
        user_id=user.id,
        name="test4.pdf",
        ext="pdf",
        size=1024,
        file_key="test/test4.pdf"
    )
    session.add(doc)
    await session.flush()

    # 创建不同层级的树节点
    node1 = TreeNode(
        id=uuid.uuid4(),
        document_id=doc.id,
        level=0,
        title="第一章"
    )
    node2 = TreeNode(
        id=uuid.uuid4(),
        document_id=doc.id,
        level=1,
        title="第一节"
    )
    session.add_all([node1, node2])
    await session.commit()

    # 2. 创建章节元数据
    service = SectionMetadataService(session)
    await service.create_section_metadata(
        document_id=str(doc.id),
        tree_nodes=[node1, node2],
        extract_keywords=False
    )

    # 3. 查询所有元数据
    all_metadata = await service.get_by_document(str(doc.id))
    assert len(all_metadata) == 2

    # 4. 按层级查询
    level1_metadata = await service.get_by_document(str(doc.id), level=1)
    assert len(level1_metadata) == 1
    assert level1_metadata[0].title == "第一章"

    level2_metadata = await service.get_by_document(str(doc.id), level=2)
    assert len(level2_metadata) == 1
    assert level2_metadata[0].title == "第一节"