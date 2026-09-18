"""
智能体知识库检索端到端测试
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
from app.core.agent.tool_registry_lazy import _rag_tool


async def test_agent_retrieval():
    """测试智能体知识库检索功能"""
    print("=" * 80)
    print("智能体知识库检索端到端测试")
    print("=" * 80)
    print()

    async with async_session() as s:
        # 1. 获取挂载了文档的智能体
        print("【1】查找智能体")
        print("-" * 80)
        agents = (await s.execute(
            select(Agent).where(Agent.docs != None, Agent.enabled == True).order_by(Agent.created_at.desc()).limit(1)
        )).scalars().all()

        if not agents:
            print("未找到挂载文档的智能体")
            return

        agent = agents[0]

        print(f"找到智能体: {agent.name}")
        print(f"  - ID: {agent.id}")
        print(f"  - 模型: {agent.model}")
        print(f"  - 挂载文档: {agent.docs}")
        print()

        # 2. 检查文档状态
        print("【2】检查挂载的文档")
        print("-" * 80)
        if agent.docs:
            doc_id = agent.docs[0]
            doc = (await s.execute(
                select(Document).where(Document.id == doc_id)
            )).scalar_one_or_none()

            if doc:
                print(f"文档名称: {doc.name}")
                print(f"  - 状态: {doc.status}")
                print(f"  - 分块数: {doc.chunk_count}")
                print()

                if doc.status != "done":
                    print(f"警告：文档未解析完成（状态: {doc.status}）")
                    return

                if doc.chunk_count == 0:
                    print("警告：文档没有分块")
                    return
            else:
                print(f"错误：文档 {doc_id} 不存在")
                return

        # 3. 测试检索工具
        print("【3】测试检索工具")
        print("-" * 80)

        if agent.docs:
            rag_tool = _rag_tool(agent.docs)
            print(f"工具名称: {rag_tool.name}")
            print(f"工具描述: {rag_tool.description}")
            print()

            # 测试检索
            test_query = "这个文档讲了什么？"
            print(f"测试查询: {test_query}")
            print("正在检索...")
            print()

            try:
                result = await rag_tool.ainvoke({"query": test_query})

                print("检索结果:")
                print("-" * 80)
                if "未配置默认 Embedding 模型" in result:
                    print("错误：检索失败")
                    print(result)
                elif "未找到相关信息" in result:
                    print("未找到相关信息")
                    print("可能原因：")
                    print("  1. 文档内容与查询不相关")
                    print("  2. 文档分块没有向量索引")
                else:
                    print("检索成功！")
                    print(f"返回内容长度: {len(result)} 字符")
                    print()
                    print("内容预览（前 200 字符）:")
                    print(result[:200] + "..." if len(result) > 200 else result)

                print()
                print("=" * 80)
                print("测试完成！")
                print()
                if "检索成功" in result or len(result) > 50:
                    print("✓ 智能体知识库检索功能正常工作！")
                else:
                    print("⚠ 检索功能可能存在问题，请检查：")
                    print("  1. 文档内容是否正确解析")
                    print("  2. 文档分块是否有向量索引")
                    print("  3. 查询是否与文档内容相关")

            except Exception as e:
                print(f"检索异常: {e}")
                import traceback
                traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_agent_retrieval())