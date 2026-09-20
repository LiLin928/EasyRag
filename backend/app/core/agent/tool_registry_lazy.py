"""Agent 工具聚合优化：按需加载资源，避免全量加载。

优化策略：
1. tools → 立即加载（轻量级，只是元数据）
2. docs → 按需加载（RAG 检索时才加载）
3. wfs → 立即加载（轻量级）
4. mcps → 按需发现工具（MCP 连接耗时，延迟加载）
5. skills → 立即加载（只是 prompt 增强，很轻量）

关键改进：
- MCP 工具延迟发现，避免启动时连接所有 MCP 服务
- 提供 MCP 工具的描述，让 LLM 知道有哪些工具可用
- 实际调用时才连接 MCP 服务
"""
import asyncio
import json

from sqlalchemy import select

from app.core.engine.celery_client import enqueue_workflow_task
from app.db.session import async_session
from app.models.agent import Agent
from app.models.mcp import Mcp
from app.models.skill import Skill
from app.models.tool import Tool
from app.models.workflow import Workflow
from app.services.tool_service import execute_tool


WORKFLOW_TIMEOUT_SECONDS = 60


def _sanitize_tool_name(name: str, prefix: str = "tool") -> str:
    """将工具名称转换为符合 API 要求的格式。"""
    import re
    sanitized = re.sub(r'[^a-zA-Z0-9_-]', '_', name)
    if sanitized and sanitized[0].isdigit():
        sanitized = f'{prefix}_{sanitized}'
    if not sanitized or sanitized == '_' * len(sanitized):
        sanitized = f'{prefix}_unnamed'
    return sanitized


async def build_tools(agent: Agent, lazy_mcp: bool = True) -> list:
    """聚合 agent 挂载的资源为工具列表。

    Args:
        agent: 智能体实例
        lazy_mcp: 是否延迟加载 MCP 工具（默认 True）

    Returns:
        工具列表
    """
    tools: list = []
    async with async_session() as s:
        # 1. tools → 立即加载（轻量级）
        for tid in (agent.tools or []):
            t = (await s.execute(select(Tool).where(Tool.id == tid))).scalar_one_or_none()
            if t and t.enabled:
                tools.append(_tool_to_structured(t))

        # 2. kbs → RAG 工具（立即创建，按需执行）
        # 工具创建很轻量（只是定义函数），实际检索发生在调用时
        if agent.kbs:
            tools.append(_rag_tool(agent.kbs))

        # 3. wfs → 立即加载（轻量级）
        for wid in (agent.wfs or []):
            wf = (await s.execute(select(Workflow).where(Workflow.id == wid))).scalar_one_or_none()
            if wf:
                tools.append(_workflow_tool(wf))

        # 4. mcps → 延迟加载或立即加载
        if lazy_mcp:
            # 延迟加载：在首次调用时才连接 MCP 服务
            for mid in (agent.mcps or []):
                m = (await s.execute(select(Mcp).where(Mcp.id == mid))).scalar_one_or_none()
                if m and m.status == "on":
                    # 创建延迟加载的代理工具
                    tools.append(_mcp_lazy_tool(m))
        else:
            # 立即加载：实际连接 MCP 服务发现工具
            for mid in (agent.mcps or []):
                m = (await s.execute(select(Mcp).where(Mcp.id == mid))).scalar_one_or_none()
                if m and m.status == "on":
                    try:
                        from app.core.agent.tool_adapters.mcp_tools import load_tools as _load_mcp
                        mcp_tools = await _load_mcp(m)
                        for t in mcp_tools:
                            t.name = _sanitize_tool_name(t.name)
                        tools.extend(mcp_tools)
                    except Exception:
                        pass

        # 5. skills → 立即加载（轻量级，只是 prompt）
        for sid in (agent.skills or []):
            sk = (await s.execute(select(Skill).where(Skill.id == sid))).scalar_one_or_none()
            if sk:
                tools.append(_skill_tool(sk))

    return tools


def _mcp_proxy_tool(m: Mcp):
    """创建 MCP 代理工具，动态执行实际的工具调用。

    这个工具在被调用时会：
    1. 动态连接到 MCP 服务
    2. 发现可用的工具
    3. 执行实际的工具调用
    4. 返回结果
    """
    from langchain_core.tools import StructuredTool
    from pydantic import BaseModel, Field

    tool_name = _sanitize_tool_name(m.name, prefix="mcp")

    # 动态描述，引导 LLM 正确使用
    description = (
        f"MCP 服务：{m.name}。"
        f"提供 {m.tool_count} 个工具的访问。"
        f"**调用时需要指定工具名称和参数**。"
    )

    # 定义输入参数
    class MCPToolInput(BaseModel):
        tool_name: str = Field(
            default="",
            description="要调用的 MCP 工具名称（可选，留空自动选择）。例如：search、fetch"
        )
        arguments: dict = Field(
            default_factory=dict,
            description="工具参数。例如：{\"query\": \"搜索关键词\"} 或 {\"url\": \"网址\"}"
        )

    async def _execute_mcp_tool(tool_name: str = "", arguments: dict = None, **kwargs) -> str:
        """动态连接 MCP 服务并执行工具调用。

        支持智能路由和参数兼容：
        - 如果未指定 tool_name，自动选择合适的工具
        - 如果 arguments 中包含常见的参数（如 query），自动映射
        - 支持**kwargs 接收直接传递的参数（兼容旧格式）
        """
        # 参数兼容：支持 kwargs 中直接传递参数
        if arguments is None:
            arguments = {}

        # 合并 kwargs 到 arguments
        if kwargs:
            arguments.update(kwargs)

        # 如果 tool_name 为空但有 arguments，继续处理

        try:
            # 动态加载 MCP 工具
            from app.core.agent.tool_adapters.mcp_tools import load_tools as _load_mcp

            # 连接到 MCP 服务并发现工具
            mcp_tools = await _load_mcp(m)

            if not mcp_tools:
                return f"[MCP {m.name}] 错误：未找到可用的工具"

            # 智能路由：如果未指定工具名，根据参数推断
            if not tool_name:
                # 常见参数到工具名的映射
                if "query" in arguments:
                    # 有查询参数，可能是搜索工具
                    tool_name = "search"
                elif "url" in arguments:
                    # 有 URL 参数，可能是获取工具
                    tool_name = "fetch"
                elif "code" in arguments or "script" in arguments:
                    # 有代码参数，可能是执行工具
                    tool_name = "execute"
                else:
                    # 使用第一个可用工具
                    tool_name = mcp_tools[0].name

            # 查找匹配的工具
            target_tool = None
            for t in mcp_tools:
                # 匹配工具名称（忽略前缀，支持模糊匹配）
                t_name_lower = t.name.lower().replace("-", "_")
                t_name_requested = tool_name.lower().replace("-", "_")

                if (t.name == tool_name or
                    t_name_lower == t_name_requested or
                    t_name_lower.endswith(f"_{t_name_requested}") or
                    t_name_requested in t_name_lower):
                    target_tool = t
                    break

            if not target_tool:
                # 列出可用工具及描述
                available = []
                for t in mcp_tools:
                    desc = getattr(t, 'description', '')[:50] or ''
                    available.append(f"{t.name}: {desc}")
                return (
                    f"[MCP {m.name}] 错误：未找到工具 '{tool_name}'\n"
                    f"可用工具：\n" + "\n".join(available)
                )

            # 执行工具调用
            result = await target_tool.ainvoke(arguments)

            # 返回结果
            return str(result)

        except Exception as e:
            import traceback
            return f"[MCP {m.name}] 执行失败: {str(e)}\n{traceback.format_exc()}"

    return StructuredTool.from_function(
        coroutine=_execute_mcp_tool,
        name=tool_name,
        description=description,
        args_schema=MCPToolInput,
    )


def _tool_to_structured(t: Tool):
    """将 ORM Tool 转为 LangChain StructuredTool。"""
    from langchain_core.tools import StructuredTool
    from pydantic import create_model, Field

    # 构建参数模型，包含默认值
    fields = {}
    for p in (t.params or []):
        param_name = p.get("n", "param")
        param_type = str
        default_value = p.get("d", ...)
        fields[param_name] = (
            param_type,
            Field(default=default_value, description=f"参数 {param_name}")
        )

    Args = create_model(f"{t.id}_Args", **fields) if fields else None

    async def _run(**kwargs):
        result = await execute_tool(str(t.id), kwargs)
        return result.get("data")

    tool_name = _sanitize_tool_name(t.name)
    return StructuredTool.from_function(
        coroutine=_run,
        name=tool_name,
        description=t.description or t.name,
        args_schema=Args,
    )


def _rag_tool(kb_ids: list):
    """构建 RAG 检索工具。

    Args:
        kb_ids: 知识库 ID 列表（字符串或 UUID 格式）
    """
    from langchain_core.tools import tool

    # 确保 kb_ids 是字符串列表（UUID 格式）
    kb_ids_str = [str(kb_id) for kb_id in kb_ids]

    @tool("search_documents", description="在挂载知识库中检索相关信息")
    async def _s(query: str) -> str:
        try:
            from app.core.retrieval.hybrid_retriever import HybridRetriever
            from app.core.scenes import get_scene_config
            from app.providers.trace.factory import get_tracing_callbacks
            from app.exceptions import BizException
            from app.services.retrieval_settings_service import SYSTEM_DEFAULTS

            # 获取场景配置
            scene = await get_scene_config("general")

            # 构造 settings 字典（使用系统默认值）
            # 对于智能体检索，使用统一的系统默认配置
            settings = {
                "values": {
                    key: {"value": value, "source": "system_default"}
                    for key, value in SYSTEM_DEFAULTS.items()
                },
                "resolved": dict(SYSTEM_DEFAULTS)
            }

            # 创建检索器 - 直接使用知识库ID
            retriever = HybridRetriever(
                kb_ids=kb_ids_str,  # 直接使用知识库ID
                settings=settings,
                top_k=5,
                enable_nav=False
            )

            # 注入 tracing callbacks
            callbacks = get_tracing_callbacks()
            config = {"callbacks": callbacks} if callbacks else {}
            docs = await retriever.ainvoke(query, config=config)
            return "\n\n".join(d.page_content for d in docs) or "未找到相关信息"
        except BizException as e:
            # 捕获业务异常，返回友好错误信息
            if "未配置默认 Embedding 模型" in str(e):
                error_msg = (
                    "检索失败：系统未配置默认 Embedding 模型。\n\n"
                    "解决方案：\n"
                    "1. 访问 http://localhost:3000/settings\n"
                    "2. 在'模型配置'中添加一个 Embedding 模型\n"
                    "3. 将其设置为默认模型\n"
                    "4. 保存配置后重新对话"
                )
                return error_msg
            # 其他业务异常
            return f"检索失败：{str(e)}"
        except Exception as e:
            # 其他异常
            import traceback
            return f"检索失败：{str(e)}\n\n详细错误：\n{traceback.format_exc()}"

    return _s


def _workflow_tool(wf: Workflow):
    """构建工作流触发工具。"""
    from langchain_core.tools import StructuredTool

    async def _run(**kwargs) -> str:
        exec_id = await enqueue_workflow_task(
            str(wf.id), kwargs, trigger="agent", user_id=None
        )
        for _ in range(WORKFLOW_TIMEOUT_SECONDS):
            row = await _get_execution(exec_id)
            if row and row.status in ("completed", "failed", "cancelled"):
                if row.outputs:
                    return json.dumps(row.outputs, ensure_ascii=False)
                return f"工作流{row.status}"
            await asyncio.sleep(1)
        return "工作流执行超时"

    tool_name = _sanitize_tool_name(wf.name, prefix="workflow")
    return StructuredTool.from_function(
        coroutine=_run,
        name=tool_name,
        description=wf.description or wf.name,
    )


async def _get_execution(exec_id: str):
    """查询 execution 状态。"""
    from app.models.workflow import WorkflowExecution

    async with async_session() as s:
        return (
            await s.execute(
                select(WorkflowExecution).where(WorkflowExecution.id == exec_id)
            )
        ).scalar_one_or_none()


def _skill_tool(sk: Skill):
    """构建技能激活工具（带脚本执行）。"""
    from app.core.agent.skill_tool_executor import create_skill_tool_with_scripts

    # 使用带脚本执行的技能工具
    return create_skill_tool_with_scripts(sk)