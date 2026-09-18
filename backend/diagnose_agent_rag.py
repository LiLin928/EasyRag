"""
智能体知识库检索问题诊断脚本
================================

诊断步骤：
1. 检查智能体是否挂载了文档（docs 字段）
2. 检查文档是否已经解析完成（status = 'parsed'）
3. 检查文档是否有 chunks（chunk_count > 0）
4. 检查默认 embedding 模型是否配置
5. 测试检索功能是否正常
"""
import asyncio
import sys
from pathlib import Path

# 添加项目根目录到 Python 路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import select
from app.db.session import async_session
from app.models.agent import Agent
from app.models.document import Document
from app.models.knowledge_base import KnowledgeBase


async def diagnose():
    """诊断智能体知识库检索问题"""
    print("=" * 80)
    print("智能体知识库检索问题诊断")
    print("=" * 80)
    print()

    async with async_session() as session:
        # 1. 检查智能体
        print("【1】检查智能体配置")
        print("-" * 80)
        agents = (await session.execute(select(Agent).order_by(Agent.created_at.desc()))).scalars().all()

        if not agents:
            print("[ERROR] 没有找到任何智能体")
            print("   解决方案：请在 http://localhost:3000/agents 创建智能体")
            return

        for agent in agents:
            print(f"\n智能体: {agent.name} (ID: {agent.id})")
            print(f"  - 模型: {agent.model}")
            print(f"  - 启用状态: {agent.enabled}")
            print(f"  - 挂载文档: {agent.docs if agent.docs else '无'}")
            print(f"  - 挂载工具: {len(agent.tools or [])} 个")
            print(f"  - 挂载 MCP: {len(agent.mcps or [])} 个")
            print(f"  - 挂载技能: {len(agent.skills or [])} 个")

            if not agent.docs:
                print("  [WARNING]  问题：智能体未挂载任何文档")
                print("     解决方案：在智能体配置中的'文档' Tab 选择要挂载的文档")
            else:
                print(f"  [OK] 已挂载 {len(agent.docs)} 个文档")

        print()
        print("=" * 80)

        # 2. 检查知识库和文档
        print("\n【2】检查知识库和文档")
        print("-" * 80)
        kbs = (await session.execute(select(KnowledgeBase).order_by(KnowledgeBase.created_at.desc()))).scalars().all()

        if not kbs:
            print("[ERROR] 没有找到任何知识库")
            print("   解决方案：请在 http://localhost:3000/knowledge 创建知识库")
            return

        for kb in kbs:
            print(f"\n知识库: {kb.name} (ID: {kb.id})")
            print(f"  - 场景: {kb.scene}")

            # 查询该知识库的文档
            docs = (await session.execute(
                select(Document).where(Document.kb_id == kb.id).order_by(Document.created_at.desc())
            )).scalars().all()

            if not docs:
                print("  [WARNING]  该知识库没有文档")
                continue

            for doc in docs:
                print(f"\n  文档: {doc.name} (ID: {doc.id})")
                print(f"    - 状态: {doc.status}")
                print(f"    - 分块数: {doc.chunk_count}")
                print(f"    - 大小: {doc.size} bytes")

                if doc.status != "parsed":
                    print(f"    [WARNING]  问题：文档未解析完成（状态: {doc.status}）")
                    print(f"       解决方案：等待文档解析完成，或重新触发解析")
                elif doc.chunk_count == 0:
                    print(f"    [WARNING]  问题：文档已解析但没有分块")
                    print(f"       解决方案：检查解析日志，可能文档内容为空或解析失败")
                else:
                    print(f"    [OK] 文档已解析完成，有 {doc.chunk_count} 个分块")

        print()
        print("=" * 80)

        # 3. 检查智能体挂载的文档是否有效
        print("\n【3】检查智能体挂载的文档是否有效")
        print("-" * 80)

        for agent in agents:
            if not agent.docs:
                continue

            print(f"\n智能体: {agent.name}")
            for doc_id in agent.docs:
                doc = (await session.execute(
                    select(Document).where(Document.id == doc_id)
                )).scalar_one_or_none()

                if not doc:
                    print(f"  [ERROR] 文档 ID {doc_id} 不存在")
                    continue

                print(f"  文档: {doc.name}")
                print(f"    - 状态: {doc.status}")
                print(f"    - 分块数: {doc.chunk_count}")

                if doc.status != "parsed":
                    print(f"    [ERROR] 问题：文档未解析完成")
                elif doc.chunk_count == 0:
                    print(f"    [ERROR] 问题：文档没有分块")
                else:
                    print(f"    [OK] 文档有效")

        print()
        print("=" * 80)

        # 4. 检查默认 embedding 模型配置
        print("\n【4】检查默认 embedding 模型配置")
        print("-" * 80)

        from app.core.scenes import get_scene_config
        try:
            scene = await get_scene_config("general")
            print(f"场景配置: general")
            print(f"  - Embedding 模型: {scene.embedding_model if hasattr(scene, 'embedding_model') else '未配置'}")

            if not hasattr(scene, 'embedding_model') or not scene.embedding_model:
                print("  [WARNING]  问题：未配置默认 embedding 模型")
                print("     解决方案：在 http://localhost:3000/settings 的模型配置中设置默认 embedding 模型")
            else:
                print(f"  [OK] 已配置 embedding 模型: {scene.embedding_model}")
        except Exception as e:
            print(f"  [ERROR] 获取场景配置失败: {e}")

        print()
        print("=" * 80)

        # 5. 总结和建议
        print("\n【5】问题诊断总结")
        print("-" * 80)

        issues = []

        for agent in agents:
            if not agent.docs:
                issues.append(f"智能体 '{agent.name}' 未挂载文档")

        for kb in kbs:
            docs = (await session.execute(
                select(Document).where(Document.kb_id == kb.id)
            )).scalars().all()

            for doc in docs:
                if doc.status != "parsed":
                    issues.append(f"文档 '{doc.name}' 未解析完成")
                elif doc.chunk_count == 0:
                    issues.append(f"文档 '{doc.name}' 没有分块")

        if issues:
            print("\n发现以下问题：")
            for i, issue in enumerate(issues, 1):
                print(f"  {i}. {issue}")

            print("\n解决方案：")
            print("  1. 确保智能体在创建/编辑时选择了要挂载的文档")
            print("  2. 确保文档已解析完成（状态为 'parsed'）")
            print("  3. 确保文档有分块（chunk_count > 0）")
            print("  4. 确保在系统设置中配置了默认 embedding 模型")
        else:
            print("[OK] 未发现明显问题")
            print("\n如果智能体仍然没有进行知识库检索，请检查：")
            print("  1. 智能体的系统提示词是否明确要求使用文档")
            print("  2. 用户提问是否与文档内容相关")
            print("  3. 查看后端日志，确认智能体是否调用了 search_documents 工具")


if __name__ == "__main__":
    asyncio.run(diagnose())