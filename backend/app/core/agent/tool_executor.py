"""工具执行器：执行工具调用并返回结果。"""
import asyncio
import logging
from typing import Dict, Optional, Any

from langchain_core.tools import StructuredTool

from app.core.agent.tool_call_parser import ToolCall


logger = logging.getLogger(__name__)


class ToolExecutor:
    """工具执行器。

    负责执行工具调用并返回结果。
    """

    def __init__(self, tools: list[StructuredTool]):
        """初始化工具执行器。

        Args:
            tools: 工具列表
        """
        self.tools: Dict[str, StructuredTool] = {tool.name: tool for tool in tools}
        logger.info(f"[ToolExecutor] 已注册 {len(self.tools)} 个工具：{list(self.tools.keys())}")

    async def execute(self, tool_call: ToolCall) -> str:
        """执行工具调用并返回结果。

        Args:
            tool_call: 工具调用对象

        Returns:
            工具执行结果（字符串格式）
        """
        tool_name = tool_call.name
        arguments = tool_call.arguments

        logger.info(f"[ToolExecutor] 执行工具: {tool_name}, 参数: {arguments}")

        # 检查工具是否存在
        if tool_name not in self.tools:
            error_msg = f"错误：工具 '{tool_name}' 不存在。可用工具：{list(self.tools.keys())}"
            logger.error(error_msg)
            return error_msg

        tool = self.tools[tool_name]

        try:
            # 执行工具
            # StructuredTool 的 ainvoke 方法接受参数字典
            result = await tool.ainvoke(arguments)

            # 将结果转换为字符串
            result_str = str(result)

            logger.info(f"[ToolExecutor] 工具执行成功，结果长度: {len(result_str)} 字符")

            # 限制结果长度，避免过长
            max_length = 2000
            if len(result_str) > max_length:
                result_str = result_str[:max_length] + "\n... (结果已截断)"

            return result_str

        except asyncio.TimeoutError:
            error_msg = f"工具 '{tool_name}' 执行超时"
            logger.error(error_msg)
            return error_msg

        except Exception as e:
            error_msg = f"工具 '{tool_name}' 执行失败: {str(e)}"
            logger.error(error_msg)
            import traceback
            logger.error(traceback.format_exc())
            return error_msg

    def has_tool(self, tool_name: str) -> bool:
        """检查工具是否存在。

        Args:
            tool_name: 工具名称

        Returns:
            工具是否存在
        """
        return tool_name in self.tools

    def list_tools(self) -> list[str]:
        """列出所有可用工具。

        Returns:
            工具名称列表
        """
        return list(self.tools.keys())

    def get_tool_description(self, tool_name: str) -> Optional[str]:
        """获取工具描述。

        Args:
            tool_name: 工具名称

        Returns:
            工具描述
        """
        if tool_name in self.tools:
            return self.tools[tool_name].description
        return None


async def execute_tool_calls(
    executor: ToolExecutor,
    tool_calls: list[ToolCall]
) -> list[dict]:
    """批量执行工具调用。

    Args:
        executor: 工具执行器
        tool_calls: 工具调用列表

    Returns:
        执行结果列表，每个结果包含：
        {
            "tool": str,      # 工具名称
            "arguments": dict, # 工具参数
            "result": str,     # 执行结果
            "success": bool    # 是否成功
        }
    """
    results = []

    for tool_call in tool_calls:
        result = await executor.execute(tool_call)

        # 判断是否成功（不包含"错误"字样）
        success = "错误" not in result and "失败" not in result

        results.append({
            "tool": tool_call.name,
            "arguments": tool_call.arguments,
            "result": result,
            "success": success
        })

    return results


def format_tool_result_for_llm(tool_name: str, result: str) -> str:
    """格式化工具结果，供 LLM 使用。

    Args:
        tool_name: 工具名称
        result: 工具执行结果

    Returns:
        格式化后的结果文本
    """
    return f"[工具 {tool_name} 执行结果]\n{result}\n[/工具结果]"