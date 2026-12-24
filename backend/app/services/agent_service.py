"""Agent 服务：create_react_agent + astream_events SSE 流式。

SSE 事件对齐前端 types/agent.ts：
phase / tool_start / tool_end / token / done / error。
"""
import asyncio
from typing import AsyncIterator

from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import select

from app.db.session import async_session
from app.exceptions import BizException, ErrorCode
from app.models.agent import Agent
from app.providers.langchain_factory import build_chat_model_by_name
from app.providers.trace.span_manager import traced_span
from app.sse.emitter import sse_event


async def _repair_dangling_tool_calls(react, config, state) -> int:
    """修复 checkpoint 历史中「带 tool_calls 但缺少对应 ToolMessage」的孤儿调用。

    LangGraph 调用 LLM 前会校验每条 AIMessage 的 tool_call 必须有对应 ToolMessage，
    否则抛 INVALID_CHAT_HISTORY。上次执行若在工具节点写入结果前被中断（客户端 abort、
    服务关闭、工具异常），就会留下这种脏状态。这里为每个缺失的 tool_call_id 补一条
    占位 ToolMessage，使历史重新合法。

    Args:
        react: create_react_agent 构建的图
        config: 带 thread_id 的运行配置
        state: react.aget_state(config) 返回的 StateSnapshot（可为 None）

    Returns:
        本次补齐的 ToolMessage 数量
    """
    messages = (getattr(state, "values", None) or {}).get("messages") or []
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    repairs: list[ToolMessage] = []
    for m in messages:
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                tc_id = tc.get("id")
                if tc_id and tc_id not in answered:
                    answered.add(tc_id)
                    repairs.append(ToolMessage(
                        content="[工具调用被中断，未返回结果]",
                        tool_call_id=tc_id,
                        name=tc.get("name") or "",
                    ))
    if repairs:
        await react.aupdate_state(config, {"messages": repairs})
    return len(repairs)


class AgentService:
    """智能体对话服务。"""

    async def chat(self, agent_id: str, question: str, user_id) -> AsyncIterator[str]:
        """流式执行 agent 对话，yield SSE 事件。

        Args:
            agent_id: Agent ID
            question: 用户问题
            user_id: 用户 ID

        Yields:
            SSE 事件字符串
        """
        import logging
        logger = logging.getLogger(__name__)

        with traced_span(
            "agent.chat",
            attributes={"agent_id": agent_id, "user_id": user_id}
        ):
            # 加载 Agent 配置
            with traced_span("agent.load_config"):
                async with async_session() as s:
                    agent = (await s.execute(select(Agent).where(Agent.id == agent_id))).scalar_one_or_none()
                if not agent or not agent.enabled:
                    yield sse_event("error", {"code": 40300, "message": "智能体不存在或未启用"})
                    return

            logger.info(f"[Agent] Starting chat for agent {agent.name}, prompt: {agent.prompt[:50] if agent.prompt else 'None'}...")

            try:
                from langgraph.prebuilt import create_react_agent

                from app.core.agent.memory import get_checkpointer
                from app.core.agent.tool_registry_lazy import build_tools

                # 构建 React Agent
                with traced_span("agent.build_react", attributes={"model": agent.model}):
                    # 使用 Agent 配置的模型，而非全局默认模型
                    llm = await build_chat_model_by_name(
                        model_name=agent.model,
                        temperature=agent.temp,
                        max_tokens=int(agent.maxtok) if agent.maxtok else None
                    )
                    # 启用延迟加载 MCP，提升启动速度
                    tools = await build_tools(agent, lazy_mcp=True)
                    logger.info(f"[Agent] Agent {agent.name} initialized with {len(tools)} tools (lazy MCP loading enabled)")

                    # 构造系统提示词
                    from langchain_core.messages import SystemMessage
                    system_prompt = None
                    if agent.prompt:
                        system_prompt = SystemMessage(content=agent.prompt)
                        logger.info(f"[Agent] System prompt set: {agent.prompt[:100]}...")

                    react = create_react_agent(
                        model=llm,
                        tools=tools,
                        prompt=system_prompt,  # 传递 SystemMessage 对象
                        checkpointer=await get_checkpointer(),
                    )
                    logger.info(f"[Agent] React agent created successfully")
            except Exception as e:
                yield sse_event("error", {"code": 50001, "message": f"智能体初始化失败: {e}"})
                return

            config = {"configurable": {"thread_id": f"agent:{agent_id}:{user_id}"}}
            yield sse_event("phase", {"phase": "generate", "message": f"智能体 {agent.name} 思考中..."})

            # 检查是否有历史状态
            with traced_span("agent.load_history"):
                current_state = await react.aget_state(config)
                if current_state and current_state.values.get("messages"):
                    history_count = len(current_state.values["messages"])
                    logger.info(f"[Agent] Loaded {history_count} messages from checkpointer history")
                else:
                    logger.info("[Agent] No history found, starting fresh conversation")

            # 修复历史中残留的孤儿 tool_call（如上次工具执行中被中断），避免 INVALID_CHAT_HISTORY
            with traced_span("agent.repair_history"):
                try:
                    repaired = await _repair_dangling_tool_calls(react, config, current_state)
                    if repaired:
                        logger.warning(f"[Agent] Repaired {repaired} dangling tool_call(s) in history")
                except Exception as e:
                    logger.error(f"[Agent] Failed to repair history: {e}", exc_info=True)

            # 构造消息列表（不需要包含系统提示词，已通过 prompt 参数设置）
            messages = [{"role": "user", "content": question}]
            logger.info(f"[Agent] User question: {question}")

            try:
                # 执行对话（增强：支持文本格式工具调用）
                with traced_span("agent.execute", attributes={"question_length": len(question)}):
                    # 初始化工具执行器和解析器
                    from app.core.agent.tool_call_parser import ToolCallParser, extract_tool_call_text
                    from app.core.agent.tool_executor import ToolExecutor
                    from langchain_core.messages import AIMessage, ToolMessage

                    tool_executor = ToolExecutor(tools)

                    # 缓冲区：用于累积 token 并检测工具调用
                    buffer = ""
                    in_tool_call = False
                    tool_messages_to_add = []  # 需要添加到消息历史的工具消息

                    async for ev in react.astream_events(
                        {"messages": messages}, config=config, version="v2"
                    ):
                        kind = ev["event"]
                        name = ev.get("name", "")

                        if kind == "on_tool_start":
                            # 原生工具调用：直接触发事件
                            with traced_span(f"tool.{name}.start", attributes={"input": str(ev["data"].get("input", ""))[:200]}):
                                yield sse_event("tool_start", {"tool": name, "input": str(ev["data"].get("input", ""))[:200]})

                        elif kind == "on_tool_end":
                            # 原生工具调用：直接触发事件
                            with traced_span(f"tool.{name}.end", attributes={"output": str(ev["data"].get("output", ""))[:500]}):
                                yield sse_event("tool_end", {"tool": name, "output": str(ev["data"].get("output", ""))[:500]})

                        elif kind == "on_chat_model_stream":
                            # Token 流：检测并处理文本格式的工具调用
                            token = ev["data"].get("chunk")
                            content = getattr(token, "content", "") if token else ""

                            if content:
                                # 添加到缓冲区
                                buffer += content

                                # 检测工具调用
                                if not in_tool_call and ToolCallParser.detect_tool_call(buffer):
                                    logger.info("[Agent] 检测到文本格式工具调用，开始累积...")
                                    in_tool_call = True

                                if in_tool_call:
                                    # 检查工具调用是否完整
                                    if ToolCallParser.is_complete_tool_call(buffer):
                                        logger.info(f"[Agent] 工具调用完整，开始解析: {buffer[:200]}...")

                                        # 解析工具调用
                                        tool_calls = ToolCallParser.parse(buffer)

                                        if tool_calls:
                                            logger.info(f"[Agent] 解析到 {len(tool_calls)} 个工具调用")

                                            # 创建一个临时 AIMessage 用于记录工具调用
                                            # 这是 LangGraph 要求的格式
                                            from langchain_core.messages import AIMessage
                                            import uuid

                                            # 生成工具调用 ID
                                            tool_call_id = f"call_{uuid.uuid4().hex[:24]}"

                                            # 构造标准格式的工具调用
                                            standard_tool_calls = [
                                                {
                                                    "name": tc.name,
                                                    "args": tc.arguments,
                                                    "id": f"{tool_call_id}_{i}",
                                                    "type": "tool_call"
                                                }
                                                for i, tc in enumerate(tool_calls)
                                            ]

                                            # 创建包含工具调用的 AIMessage
                                            ai_message = AIMessage(
                                                content="",
                                                tool_calls=standard_tool_calls
                                            )

                                            # 逐个执行工具调用
                                            for i, tc in enumerate(tool_calls):
                                                current_tool_call_id = f"{tool_call_id}_{i}"

                                                # 触发 tool_start 事件
                                                yield sse_event("tool_start", {
                                                    "tool": tc.name,
                                                    "input": str(tc.arguments)[:200]
                                                })

                                                # 执行工具
                                                result = await tool_executor.execute(tc)

                                                # 触发 tool_end 事件
                                                yield sse_event("tool_end", {
                                                    "tool": tc.name,
                                                    "output": result[:500]
                                                })

                                                # 创建 ToolMessage
                                                tool_message = ToolMessage(
                                                    content=result,
                                                    tool_call_id=current_tool_call_id
                                                )
                                                tool_messages_to_add.append(tool_message)

                                                logger.info(f"[Agent] 工具执行完成: {tc.name}")

                                            # 将工具调用和结果添加到对话状态
                                            if tool_messages_to_add:
                                                try:
                                                    # 更新状态：添加 AI 消息和工具消息
                                                    await react.aupdate_state(
                                                        config,
                                                        {"messages": [ai_message] + tool_messages_to_add}
                                                    )
                                                    logger.info(f"[Agent] 已将 {len(tool_messages_to_add)} 个工具消息添加到状态")
                                                    tool_messages_to_add = []  # 清空
                                                except Exception as e:
                                                    logger.error(f"[Agent] 更新状态失败: {e}")

                                            # 清空缓冲区
                                            buffer = ""
                                            in_tool_call = False

                                            # 继续生成（让 LLM 基于工具结果生成回答）
                                            # 注意：这里需要重新调用 astream_events，但为了简化，
                                            # 我们让 LLM 在下一轮对话中使用工具结果

                                        else:
                                            # 解析失败，可能不是真正的工具调用
                                            # 正常输出 buffer
                                            yield sse_event("token", {"token": buffer})
                                            buffer = ""
                                            in_tool_call = False

                                    else:
                                        # 工具调用未完成，继续累积
                                        pass

                                else:
                                    # 正常 token，直接输出
                                    yield sse_event("token", {"token": content})
                                    buffer = ""  # 清空缓冲区

            except (asyncio.CancelledError, GeneratorExit):
                # 客户端中断 / 服务关闭：astream_events 可能停在「AI 已产出 tool_calls、
                # 工具结果尚未写入」的中间态，这里补一次修复，避免脏状态污染后续对话
                logger.warning("[Agent] Stream cancelled, repairing dangling tool calls")
                try:
                    state_after = await react.aget_state(config)
                    await _repair_dangling_tool_calls(react, config, state_after)
                except Exception as repair_err:
                    logger.error(f"[Agent] Repair after cancel failed: {repair_err}")
                raise
            except Exception as e:
                yield sse_event("error", {"code": 50001, "message": str(e)})
                return

            # 更新 last_active
            with traced_span("agent.update_last_active"):
                from datetime import datetime
                async with async_session() as s:
                    a = (await s.execute(select(Agent).where(Agent.id == agent_id))).scalar_one_or_none()
                    if a:
                        a.last_active = datetime.now()
                        await s.commit()

            yield sse_event("done", {"agentId": agent_id})
 
