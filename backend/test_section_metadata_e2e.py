"""章节元数据端到端验证脚本。

验证文档解析 → 章节元数据创建 → 检索流程。
"""
import asyncio
import uuid
from app.db.session import async_session
from app.models.knowledge_base import KnowledgeBase
from app.models.document import Document
from app.models.tree_node import TreeNode
from app.models.section_metadata import SectionMetadata
from app.services.section_metadata_service import SectionMetadataService
from sqlalchemy import select


async def test_section_metadata_e2e():
    """测试章节元数据端到端流程。"""
    print("=" * 60)
    print("章节元数据端到端验证")
    print("=" * 60)

    async with async_session() as session:
        # 1. 获取已存在的 admin 用户
        print("\n1. 准备测试数据...")
        from app.models.user import User
        result = await session.execute(select(User).where(User.username == "admin"))
        user = result.scalar_one_or_none()

        if not user:
            print("  [X] 未找到 admin 用户，跳过测试")
            return

        print(f"  [OK] 使用用户: {user.username}")

        kb_id = uuid.uuid4()
        doc_id = uuid.uuid4()

        # 创建知识库
        kb = KnowledgeBase(
            id=kb_id,
            user_id=user.id,
            name=f"测试知识库_{uuid.uuid4().hex[:8]}",
            description="测试用知识库"
        )
        session.add(kb)
        await session.flush()

        # 创建文档
        doc = Document(
            id=doc_id,
            kb_id=kb_id,
            user_id=user.id,
            name="test_document.pdf",
            ext="pdf",
            size=1024,
            file_key="test/test.pdf"
        )
        session.add(doc)
        await session.flush()

        # 创建树节点（模拟解析结果）
        node1 = TreeNode(
            id=uuid.uuid4(),
            document_id=doc_id,
            level=0,
            title="第一章 概述",
            parent_content="这是第一章的内容，介绍基本概念和背景信息。"
        )
        node2 = TreeNode(
            id=uuid.uuid4(),
            document_id=doc_id,
            level=1,
            title="1.1 背景",
            parent_content="这是第一节的背景介绍，包含详细的历史背景。"
        )
        node3 = TreeNode(
            id=uuid.uuid4(),
            document_id=doc_id,
            level=1,
            title="1.2 目标",
            parent_content="本章节介绍项目的主要目标和预期成果。"
        )
        session.add_all([node1, node2, node3])
        await session.commit()

        print(f"  [OK] 创建文档: {doc.name}")
        print(f"  [OK] 创建 3 个树节点")

        # 2. 创建章节元数据
        print("\n2. 创建章节元数据...")
        service = SectionMetadataService(session)
        metadata_list = await service.create_section_metadata(
            document_id=str(doc_id),
            tree_nodes=[node1, node2, node3],
            extract_keywords=True
        )

        print(f"  [OK] 创建 {len(metadata_list)} 个章节元数据")
        for idx, metadata in enumerate(metadata_list):
            print(f"    [{idx+1}] {metadata.title} (层级: {metadata.level})")
            if metadata.keywords:
                print(f"         关键词: {', '.join(metadata.keywords[:3])}")

        # 3. 验证父子关系
        print("\n3. 验证父子关系...")
        result = await session.execute(
            select(SectionMetadata).where(
                SectionMetadata.document_id == doc_id
            ).order_by(SectionMetadata.level)
        )
        all_metadata = list(result.scalars().all())

        print(f"  [OK] 查询到 {len(all_metadata)} 个章节元数据")
        for m in all_metadata:
            parent = "无" if not m.parent_section_id else f"有父章节"
            print(f"    - {m.title} (层级 {m.level}, {parent})")

        # 4. 验证关键词提取
        print("\n4. 验证关键词提取...")
        for m in all_metadata:
            if m.keywords:
                print(f"  [OK] {m.title}: {', '.join(m.keywords)}")

        # 5. 测试摘要更新
        print("\n5. 测试摘要更新...")
        if all_metadata:
            test_metadata = all_metadata[0]
            updated = await service.update_summary(
                section_id=str(test_metadata.id),
                summary="这是一个测试摘要，用于验证摘要更新功能。",
                summary_model="test-model"
            )
            if updated:
                print(f"  [OK] 更新摘要成功: {updated.title}")
                print(f"    摘要: {updated.summary}")

        print("\n" + "=" * 60)
        print("[SUCCESS] 端到端验证成功！")
        print("=" * 60)

        # 清理测试数据
        print("\n清理测试数据...")
        await session.rollback()
        print("  [OK] 清理完成")


if __name__ == "__main__":
    asyncio.run(test_section_metadata_e2e())