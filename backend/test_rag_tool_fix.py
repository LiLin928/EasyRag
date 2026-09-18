"""测试增强的 RAG 工具异常处理"""
import asyncio
import sys
from pathlib import Path

# 添加项目根目录到 Python 路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from app.core.agent.tool_registry_lazy import _rag_tool


async def test_rag_tool_error_handling():
    """测试 RAG 工具的异常处理"""
    print("测试 RAG 工具异常处理")
    print("=" * 80)

    # 创建 RAG 工具
    rag_tool = _rag_tool(["test-doc-id"])

    print(f"工具名称: {rag_tool.name}")
    print(f"工具描述: {rag_tool.description}")
    print()

    # 测试无 embedding 模型时的错误处理
    print("测试场景：未配置默认 Embedding 模型")
    print("-" * 80)

    try:
        result = await rag_tool.ainvoke({"query": "测试查询"})
        print("工具返回结果：")
        print(result)

        if "未配置默认 Embedding 模型" in result:
            print("\n✓ 异常处理正确：返回了友好的错误信息")
        else:
            print("\n⚠ 结果不符合预期")

    except Exception as e:
        print(f"工具抛出异常：{type(e).__name__}: {e}")
        print("⚠ 异常应该被捕获并返回友好信息，而不是直接抛出")


if __name__ == "__main__":
    asyncio.run(test_rag_tool_error_handling())