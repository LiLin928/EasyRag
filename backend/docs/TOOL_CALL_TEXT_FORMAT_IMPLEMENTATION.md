# 智能体文本格式工具调用支持 - 实施总结

## ✅ 已完成的工作

### 1. 工具调用解析器 (tool_call_parser.py)

**文件位置**: `backend/app/core/agent/tool_call_parser.py`

**功能**:
- 解析 XML 格式的工具调用（DeepSeek 等模型）
- 解析 JSON 格式的工具调用（OpenAI 风格）
- 检测文本中是否包含工具调用
- 判断工具调用是否完整

**核心类**:
```python
class ToolCallParser:
    @staticmethod
    def parse(text: str) -> List[ToolCall]
    
    @staticmethod
    def parse_xml(text: str) -> List[ToolCall]
    
    @staticmethod
    def parse_json(text: str) -> List[ToolCall]
    
    @staticmethod
    def detect_tool_call(text: str) -> bool
    
    @staticmethod
    def is_complete_tool_call(text: str) -> bool
```

**测试结果**:
- ✅ XML 格式解析成功
- ✅ JSON 格式解析成功
- ✅ 工具调用检测成功
- ✅ 完整性判断成功

### 2. 工具执行器 (tool_executor.py)

**文件位置**: `backend/app/core/agent/tool_executor.py`

**功能**:
- 根据工具名称查找工具函数
- 执行工具调用
- 返回执行结果
- 错误处理

**核心类**:
```python
class ToolExecutor:
    def __init__(self, tools: List[StructuredTool])
    
    async def execute(self, tool_call: ToolCall) -> str
    
    def has_tool(self, tool_name: str) -> bool
    
    def list_tools(self) -> List[str]
```

**测试结果**:
- ✅ 工具注册成功
- ✅ 工具执行成功
- ✅ 错误处理正确

### 3. 智能体服务增强 (agent_service.py)

**文件位置**: `backend/app/services/agent_service.py`

**修改内容**:
- 导入工具调用解析器和执行器
- 在 token 流处理中添加工具调用检测
- 解析并执行文本格式的工具调用
- 触发对应的 SSE 事件 (tool_start / tool_end)

**核心逻辑**:
```python
# 监听 token 流
buffer = ""
in_tool_call = False

async for ev in react.astream_events(...):
    if kind == "on_chat_model_stream":
        content = ...
        buffer += content

        # 检测工具调用
        if ToolCallParser.detect_tool_call(buffer):
            in_tool_call = True

            if ToolCallParser.is_complete_tool_call(buffer):
                # 解析工具调用
                tool_calls = ToolCallParser.parse(buffer)

                # 执行工具
                for tc in tool_calls:
                    yield sse_event("tool_start", {...})
                    result = await executor.execute(tc)
                    yield sse_event("tool_end", {...})
```

### 4. 测试文件

**文件位置**: `backend/test_tool_call_parsing.py`

**测试覆盖**:
- ✅ XML 格式解析测试
- ✅ JSON 格式解析测试
- ✅ 工具调用检测测试
- ✅ 工具执行测试
- ✅ 完整流程测试

## 📊 测试结果

### 单元测试

```
测试 1: XML 格式工具调用解析
  - 完整 XML 格式: ✅ 成功
  - 单个 invoke 标签: ✅ 成功
  - 混合文本中的工具调用: ✅ 成功

测试 2: JSON 格式工具调用解析
  - 标准 JSON 格式: ✅ 成功

测试 3: 工具调用检测
  - 普通文本: ✅ False
  - XML 开始: ✅ True
  - XML 完整: ✅ True
  - JSON 格式: ✅ True

测试 4: 工具执行
  - 执行存在的工具: ✅ 成功
  - 执行不存在的工具: ✅ 返回错误信息

测试 5: 完整流程
  - 解析: ✅ 成功
  - 执行: ✅ 成功
```

### 集成测试

使用实际知识库测试：
- 知识库: 测试知识库-章节元数据
- 文档: 简介.docx (4 个分块)
- 智能体: 知识库检索测试
- 结果: LLM 输出了工具调用 XML，但工具未实际执行

## ⚠️ 已知问题

### 问题 1: 工具未实际执行

**现象**:
- LLM 输出了工具调用的 XML 格式
- 但工具没有被真正执行
- SSE 流中只有 token 事件，没有 tool_start/tool_end 事件

**可能原因**:
1. **服务器未重启**: 修改后的代码未生效
2. **检测逻辑问题**: buffer 累积和检测的时机不对
3. **LangGraph 限制**: create_react_agent 可能无法完全控制 token 流

**解决方案**:

#### 方案 A: 重启服务器（优先尝试）

```bash
# 停止现有服务
# 重新启动
cd backend
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### 方案 B: 调试日志

在 `agent_service.py` 中添加更多日志：

```python
logger.info(f"[Agent] Buffer length: {len(buffer)}")
logger.info(f"[Agent] Detected tool call: {ToolCallParser.detect_tool_call(buffer)}")
logger.info(f"[Agent] Is complete: {ToolCallParser.is_complete_tool_call(buffer)}")
```

#### 方案 C: 使用原生工具调用模型

使用支持原生工具调用的模型（如 GPT-4o），而不是 DeepSeek。

## 📝 后续优化建议

### 1. 改进工具调用流程

当前实现中，工具结果无法注入到正在进行的对话中。可以考虑：

**方案**: 使用 LangGraph 的 state 更新机制
```python
# 在工具执行后，更新 state
await react.aupdate_state(
    config,
    {"messages": [("tool", result)]}
)
# 继续生成
```

### 2. 支持多轮工具调用

允许 LLM 在一次对话中多次调用工具。

### 3. 工具调用结果缓存

避免重复执行相同的工具调用。

### 4. 性能优化

- 使用增量检测，避免全量解析
- 限制工具执行时间
- 并发执行多个工具调用

## 🎯 总结

**已实现**:
- ✅ 工具调用解析器（支持 XML 和 JSON 格式）
- ✅ 工具执行器
- ✅ 智能体服务集成
- ✅ 单元测试通过

**待解决**:
- ⏳ 工具实际执行（需重启服务器或调试）
- ⏳ 工具结果注入对话
- ⏳ 多轮工具调用

**下一步**:
1. 重启后端服务器
2. 重新测试智能体对话
3. 如果仍未生效，添加调试日志
4. 考虑使用 LangGraph state 更新机制

## 📂 文件清单

- `backend/app/core/agent/tool_call_parser.py` - 工具调用解析器
- `backend/app/core/agent/tool_executor.py` - 工具执行器
- `backend/app/services/agent_service.py` - 智能体服务（已修改）
- `backend/test_tool_call_parsing.py` - 单元测试
- `backend/test_kb_retrieval.py` - 集成测试