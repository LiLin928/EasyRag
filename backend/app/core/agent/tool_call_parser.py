"""工具调用解析器：解析文本格式的工具调用。

支持多种格式：
1. XML 格式（DeepSeek 等模型）：
   <tool_calls>
   <invoke name="search_documents">
   <parameter name="query">文档内容</parameter>
   </invoke>
   </tool_calls>

2. 函数调用格式（OpenAI 风格）：
   {"name": "search_documents", "arguments": {"query": "文档内容"}}
"""
import re
import json
import xml.etree.ElementTree as ET
from typing import List, Optional
from dataclasses import dataclass


@dataclass
class ToolCall:
    """工具调用数据结构。"""
    name: str
    arguments: dict
    raw_text: str


class ToolCallParser:
    """解析文本格式的工具调用。"""

    # XML 格式的正则表达式
    XML_TOOL_CALL_PATTERN = re.compile(
        r'<tool_calls>.*?<invoke\s+name=["\']([^"\']+)["\'].*?>(.*?)</invoke>.*?</tool_calls>',
        re.DOTALL
    )

    XML_INVOKE_PATTERN = re.compile(
        r'<invoke\s+name=["\']([^"\']+)["\'].*?>(.*?)</invoke>',
        re.DOTALL
    )

    XML_PARAMETER_PATTERN = re.compile(
        r'<parameter\s+name=["\']([^"\']+)["\']>(.*?)</parameter>',
        re.DOTALL
    )

    # JSON 格式的正则表达式
    JSON_TOOL_CALL_PATTERN = re.compile(
        r'\{[^{}]*"name"\s*:\s*"([^"]+)"[^{}]*"arguments"\s*:\s*(\{[^}]*\})[^{}]*\}',
        re.DOTALL
    )

    @staticmethod
    def parse(text: str) -> List[ToolCall]:
        """解析文本中的所有工具调用。

        Args:
            text: 包含工具调用的文本

        Returns:
            工具调用列表
        """
        tool_calls = []

        # 尝试解析 XML 格式
        xml_calls = ToolCallParser.parse_xml(text)
        tool_calls.extend(xml_calls)

        # 尝试解析 JSON 格式
        json_calls = ToolCallParser.parse_json(text)
        tool_calls.extend(json_calls)

        return tool_calls

    @staticmethod
    def parse_xml(text: str) -> List[ToolCall]:
        """解析 XML 格式的工具调用。

        支持两种格式：
        1. 带包装：<tool_calls><invoke>...</invoke></tool_calls>
        2. 不带包装：<invoke>...</invoke>

        Args:
            text: 包含 XML 工具调用的文本

        Returns:
            工具调用列表
        """
        tool_calls = []

        # 方法一：使用正则表达式（更宽松）
        try:
            # 查找所有 <invoke> 标签
            for match in ToolCallParser.XML_INVOKE_PATTERN.finditer(text):
                tool_name = match.group(1)
                invoke_content = match.group(2)

                # 解析参数
                arguments = {}
                for param_match in ToolCallParser.XML_PARAMETER_PATTERN.finditer(invoke_content):
                    param_name = param_match.group(1)
                    param_value = param_match.group(2).strip()
                    arguments[param_name] = param_value

                tool_call = ToolCall(
                    name=tool_name,
                    arguments=arguments,
                    raw_text=match.group(0)
                )
                tool_calls.append(tool_call)

        except Exception as e:
            # 正则表达式解析失败，尝试 XML 解析器
            try:
                # 包装文本，确保是有效的 XML
                wrapped_text = f"<root>{text}</root>"
                root = ET.fromstring(wrapped_text)

                # 查找所有 invoke 元素
                for invoke in root.findall('.//invoke'):
                    tool_name = invoke.get('name')
                    if not tool_name:
                        continue

                    arguments = {}
                    for param in invoke.findall('parameter'):
                        param_name = param.get('name')
                        param_value = param.text or ''
                        if param_name:
                            arguments[param_name] = param_value

                    tool_call = ToolCall(
                        name=tool_name,
                        arguments=arguments,
                        raw_text=ET.tostring(invoke, encoding='unicode')
                    )
                    tool_calls.append(tool_call)

            except ET.ParseError:
                pass  # XML 解析也失败，返回空列表

        return tool_calls

    @staticmethod
    def parse_json(text: str) -> List[ToolCall]:
        """解析 JSON 格式的工具调用。

        支持格式：
        {"name": "search_documents", "arguments": {"query": "文档内容"}}

        Args:
            text: 包含 JSON 工具调用的文本

        Returns:
            工具调用列表
        """
        tool_calls = []

        try:
            # 使用正则表达式查找 JSON 工具调用
            for match in ToolCallParser.JSON_TOOL_CALL_PATTERN.finditer(text):
                tool_name = match.group(1)
                arguments_str = match.group(2)

                try:
                    arguments = json.loads(arguments_str)
                except json.JSONDecodeError:
                    arguments = {}

                tool_call = ToolCall(
                    name=tool_name,
                    arguments=arguments,
                    raw_text=match.group(0)
                )
                tool_calls.append(tool_call)

        except Exception:
            pass

        return tool_calls

    @staticmethod
    def detect_tool_call(text: str) -> bool:
        """检测文本中是否包含工具调用。

        Args:
            text: 待检测的文本

        Returns:
            是否包含工具调用
        """
        # 检测 XML 格式标记
        if '<invoke name=' in text or '<tool_calls>' in text:
            return True

        # 检测 JSON 格式标记
        if '"name"' in text and '"arguments"' in text:
            return True

        return False

    @staticmethod
    def is_complete_tool_call(text: str) -> bool:
        """检查工具调用是否完整。

        Args:
            text: 待检查的文本

        Returns:
            工具调用是否完整（是否可以解析）
        """
        # XML 格式：检查是否有完整的 invoke 标签
        if '<invoke name=' in text and '</invoke>' in text:
            return True

        # JSON 格式：检查是否有完整的 JSON 对象
        try:
            if '"name"' in text and '"arguments"' in text:
                # 尝试解析
                tool_calls = ToolCallParser.parse_json(text)
                return len(tool_calls) > 0
        except:
            pass

        return False


def extract_tool_call_text(buffer: str, new_token: str) -> tuple[str, str, bool]:
    """从缓冲区中提取工具调用文本。

    Args:
        buffer: 当前的文本缓冲区
        new_token: 新接收的 token

    Returns:
        (工具调用文本, 剩余文本, 是否检测到完整工具调用)
    """
    full_text = buffer + new_token

    # 检测是否开始工具调用
    if not ToolCallParser.detect_tool_call(full_text):
        return "", full_text, False

    # 检测是否有完整的工具调用
    if ToolCallParser.is_complete_tool_call(full_text):
        # 提取工具调用文本
        # 找到第一个完整的工具调用
        tool_calls = ToolCallParser.parse(full_text)
        if tool_calls:
            tool_call_text = tool_calls[0].raw_text
            remaining_text = full_text.replace(tool_call_text, "", 1)
            return tool_call_text, remaining_text, True

    # 工具调用未完成，继续累积
    return "", full_text, False