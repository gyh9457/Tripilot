from uuid import uuid4

from src.application.planning_activity import ActivityRecorder, current_activity, fallback, phase
from src.domain.exceptions import ModelAdmissionError

"""行程生成的 LangGraph 编排。

图结构:

    START → generate → validate ─┬─(校验通过)────────────→ END
                                 ├─(未通过 且 尚有次数)──→ generate
                                 └─(未通过 且 次数用尽)──→ END

图只负责「产出一个通过校验的 TripPlan」,不碰 Trip 实体的状态迁移 —— 那是 planner 的事。
没有使用 checkpointer,因此状态里可以直接放不可序列化的 Trip 实体。
"""

import json
import logging
from collections.abc import Sequence
from contextlib import AsyncExitStack
from datetime import timedelta
from typing import Any, NotRequired, TypedDict, cast

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from opentelemetry import trace
from pydantic import ValidationError
from pydantic_core import ErrorDetails

from src.domain.entities.trip import Trip
from src.domain.interfaces.mcp import McpToolProvider
from src.domain.services.text_redaction import redact_sensitive
from src.domain.value_objects.generation_progress import GenerationStage, ProgressCallback
from src.domain.value_objects.planning_context import PlanningContext
from src.infrastructure.config import settings
from src.infrastructure.llm import client
from src.infrastructure.llm.knowledge import (
    KNOWLEDGE_RULES,
    KnowledgeBundle,
    KnowledgeIssue,
    gather_knowledge,
    validate_knowledge_issues,
)
from src.infrastructure.llm.map_context import compact_map_context
from src.infrastructure.llm.map_tool_policy import PolicyError, available_tools, validate_arguments
from src.infrastructure.llm.mcp_bridge import amap_bridge, reject_tool_request
from src.infrastructure.llm.prompt_tracking import PromptCall
from src.infrastructure.llm.prompt_versions import get_prompt_identity
from src.infrastructure.llm.prompts import (
    SYSTEM_PROMPT,
    build_context_messages,
    build_data_message,
    build_date_requirements,
    build_user_prompt,
)
from src.infrastructure.llm.schemas import TripPlan
from src.infrastructure.llm.tool_data_authorization import (
    build_tool_data_authorization,
    tool_data_authorization_scope,
)
from src.infrastructure.observability.generation import record_retry

MAX_ATTEMPTS = 2

# 工具调用循环步数上限（不消耗 MAX_ATTEMPTS 校验重试预算，见 design D3）。
# generation-hardening D1：8→3，把单次生成耗时压到可控区间；空转步仍由
# MAX_CONSECUTIVE_TOOL_FAILURES 熔断兜底，本项只收紧「成功多步工具调用」场景。
MAX_TOOL_STEPS = 3

# 连续「整轮工具调用全部无有效结果」的熔断阈值：达到即停掉工具循环，
# 让模型直接收尾。否则模型会拿空串反复换姿势重试，把步数跑满（实测最大的无效耗时）。
MAX_CONSECUTIVE_TOOL_FAILURES = 2

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

# 单次回传的错误条数上限,避免异常输出把 prompt 撑爆。
_MAX_ERRORS_IN_FEEDBACK = 10

_SCHEMA_ERROR_CODES = {
    "missing": "schema.missing_field",
    "list_type": "schema.expected_list",
    "model_type": "schema.expected_object",
    "dict_type": "schema.expected_object",
    "string_type": "schema.expected_string",
    "int_type": "schema.expected_integer",
    "int_parsing": "schema.expected_integer",
    "int_from_float": "schema.expected_integer",
}

_FEEDBACK_HEADER = "\n\n上一次的输出未通过校验,请修正以下问题后重新输出完整的 JSON:\n"

_MAP_EVIDENCE_NOTICE = (
    "不得编造或声称已核验餐厅、线路耗时、船班、日落时刻或专项设施营业时间；"
    "缺少实际证据时，只能给出明确标记为估计或待确认的建议。"
)

# 熔断后追加给模型的收尾指令：明确「不要再调用工具」。
_TOOL_FAILURE_NOTICE = (
    "地图查询工具当前不可用。"
    "请直接依据你已有的知识和上述对话中已获得的信息，输出完整的 JSON 行程，不要再调用任何工具。"
    + _MAP_EVIDENCE_NOTICE
)

_TOOL_FINALIZATION_NOTICE = (
    "地图查询阶段已结束。请依据已获得的信息，按系统约定输出完整的 JSON 结果。"
    "保留已获得的证据，并明确标记尚待确认的信息。"
)


class PlanState(TypedDict):
    trip: Trip
    user_prompt: str
    plan: TripPlan | None
    errors: list[str]
    attempts: int
    # generation-hardening D2：首轮工具循环结束后回写累计 messages（含工具结果），
    # 供校验失败重试时复用，避免重跑整轮工具循环。默认 None（首轮）。
    messages: list[dict] | None
    cover_evidence: NotRequired[dict[int, str]]
    context: PlanningContext | None
    progress: ProgressCallback | None
    knowledge: KnowledgeBundle
    knowledge_query: str


class ItineraryPlanError(Exception):
    """生成结果在达到重试上限后仍未通过校验。"""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors) or "行程生成结果未通过校验")
        self.errors = errors


class _McpToolError(Exception):
    """Only errors raised by a map tool can select the map fallback."""


def _validation_messages(details: list[ErrorDetails]) -> list[str]:
    messages = []
    for err in details[:_MAX_ERRORS_IN_FEEDBACK]:
        field = ".".join(str(part) for part in err["loc"])
        messages.append(f"{field}: {err['msg']}" if field else err["msg"])
    return messages


def _record_validation(attempt: int, stage: str, rule_codes: Sequence[str] | None = None) -> None:
    outcome = "skipped"
    if rule_codes is not None:
        outcome = "rejected" if rule_codes else "passed"
    trace.get_current_span().add_event("validation.result", {
        "attempt": attempt,
        "stage": stage,
        "outcome": outcome,
        "error_count": len(rule_codes or ()),
        "rule_codes": tuple(dict.fromkeys(rule_codes or ())),
    })


def _format_errors(errors: list[str]) -> str:
    return "\n".join(f"{idx}. {msg}" for idx, msg in enumerate(errors[:_MAX_ERRORS_IN_FEEDBACK], 1))


def build_validation_feedback(errors: list[str], trip: Trip, knowledge=None) -> str:
    feedback = (_FEEDBACK_HEADER + _format_errors(errors)
                + "\n" + build_date_requirements(trip)) if errors else ""
    if feedback and knowledge and knowledge.enabled:
        feedback += '\n' + knowledge.citation_guidance
    return feedback


def _replay_tool_arguments(name: str, raw: Any) -> str:
    # Invalid input is represented by a fixed invalid value only in the transcript.
    # Execution always validates the original raw payload separately.
    try:
        return json.dumps(validate_arguments(name, raw))
    except PolicyError:
        return "null"


def _assistant_toolcall_message(message: Any) -> dict:
    """把含 tool_calls 的助手消息回写为 OpenAI 格式，供工具结果消息挂靠。"""
    return {
        "role": "assistant",
        "content": redact_sensitive(message.content or "")[0],
        "tool_calls": [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": _replay_tool_arguments(tc.function.name, tc.function.arguments),
                },
            }
            for tc in message.tool_calls
        ],
    }


async def _run_tool_loop(
    messages: list[dict], tool_schemas: list[dict], mcp: McpToolProvider,
    progress: ProgressCallback | None = None,
    *, prompt_tracking: PromptCall | None = None,
    planning_attempt: int | None = None,
    cover_evidence: dict[int, str] | None = None,
) -> str:
    """驱动「模型 → 工具 → 回填」循环，返回最终模型文本。

    执行完 `MAX_TOOL_STEPS` 轮查询后，使用已有证据完成输出。
    连续 `MAX_CONSECUTIVE_TOOL_FAILURES` 轮工具全部无有效结果则熔断：
    去掉工具后再问一次模型，让它基于已有信息直接收尾。
    循环发生在单次 `_generate` 内部，不消耗 trip-generation 的校验重试预算。
    """
    tool_schemas = available_tools(tool_schemas)
    offered = {t["function"]["name"]: t["function"]["parameters"] for t in tool_schemas}
    # Ordinary MCP failures return empty text; the next model can already finalize.
    messages.append({"role": "user", "content": _MAP_EVIDENCE_NOTICE})
    resp = await client.llm_chat(messages, tools=tool_schemas, prompt_tracking=prompt_tracking)
    steps = 0
    consecutive_failures = 0
    while steps < MAX_TOOL_STEPS:
        message = resp.choices[0].message
        tool_calls: list[Any] = cast("list[Any]", message.tool_calls) or []
        if not tool_calls:
            break
        messages.append(_assistant_toolcall_message(message))
        got_result = False
        provider_failed = False
        for index, tool_call in enumerate(tool_calls):
            if progress is not None:
                await progress(GenerationStage.GATHERING_INFORMATION)
            try:
                name = tool_call.function.name
                try:
                    arguments = validate_arguments(name, tool_call.function.arguments)
                    if name not in offered:
                        raise PolicyError("contract_unavailable")
                    arguments = validate_arguments(name, arguments, offered[name])
                except PolicyError as exc:
                    execution = reject_tool_request(name, exc.reason)
                else:
                    execution = await mcp.execute_tool(name, arguments)
            except ModelAdmissionError:
                raise
            except Exception as exc:
                # A chat fallback still needs a result for every pending tool_call.
                messages.extend({
                    "role": "tool", "tool_call_id": pending.id,
                    "content": "地图查询失败或未执行，无可用结果。",
                } for pending in tool_calls[index:])
                raise _McpToolError from exc
            original = execution.text
            evidence = execution.local_evidence
            model_text = original
            if execution.status == "success" and settings.planning_map_context_mode == "compact":
                model_text = compact_map_context(name, original, evidence)
            result, _ = redact_sensitive(model_text)
            if progress is not None:
                await progress(GenerationStage.GENERATING)
            if execution.requested:
                if execution.status == "success" and result.strip():
                    got_result = True
                else:
                    provider_failed = True
            if cover_evidence is not None and execution.status == "success" and evidence != result:
                cover_evidence[len(messages)] = evidence
            messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": result})
        if got_result:
            consecutive_failures = 0
        elif provider_failed:
            consecutive_failures += 1
        steps += 1
        if consecutive_failures >= MAX_CONSECUTIVE_TOOL_FAILURES:
            trace.get_current_span().add_event(
                "circuit_breaker.open",
                {"component": "mcp", "reason": "consecutive_empty_results"},
            )
            logger.warning(
                "高德 MCP 连续 %s 轮无有效结果，熔断工具循环，改为纯模型收尾",
                consecutive_failures,
            )
            await fallback()
            messages.append({"role": "user", "content": _TOOL_FAILURE_NOTICE})
            # 不再传 tools，模型无法继续调用工具，只能直接输出
            resp = await client.llm_chat(messages, prompt_tracking=(
                PromptCall(prompt_tracking.identity, 'tool_fallback') if prompt_tracking else None))
            break
        if steps == MAX_TOOL_STEPS:
            if planning_attempt is not None:
                trace.get_current_span().add_event("tool_loop.limit_reached", {
                    "attempt": planning_attempt,
                    "steps": steps,
                    "max_steps": MAX_TOOL_STEPS,
                })
            messages.append({"role": "user", "content": _TOOL_FINALIZATION_NOTICE})
            resp = await client.llm_chat(messages, prompt_tracking=(
                PromptCall(prompt_tracking.identity, 'tool_finalization') if prompt_tracking else None))
            break
        resp = await client.llm_chat(messages, tools=tool_schemas, prompt_tracking=(
            PromptCall(prompt_tracking.identity, 'tool_continuation') if prompt_tracking else None))
    return resp.choices[0].message.content or ""


async def _pack_result(
    raw: str, attempts: int, progress: ProgressCallback | None = None
) -> dict[str, Any]:
    await phase('validating')
    if progress is not None:
        await progress(GenerationStage.VALIDATING)
    attempt = attempts + 1
    plan: TripPlan | None = None
    errors: list[str] = []
    try:
        plan = TripPlan.model_validate_json(raw)
    except ValidationError as exc:
        details = exc.errors(include_url=False, include_context=False, include_input=False)
        errors = [f"输出不符合约定格式:{msg}" for msg in _validation_messages(details)]
        if details[0]["type"] == "json_invalid":
            code = "json.invalid" if raw.strip() else "json.empty_output"
            _record_validation(attempt, "json", [code])
            _record_validation(attempt, "schema")
        else:
            schema_codes = [
                _SCHEMA_ERROR_CODES.get(detail["type"], "schema.invalid_structure")
                for detail in details
            ]
            _record_validation(attempt, "json", [])
            _record_validation(attempt, "schema", schema_codes)
    else:
        _record_validation(attempt, "json", [])
        _record_validation(attempt, "schema", [])
    return {"plan": plan, "errors": errors, "attempts": attempt}


@tracer.start_as_current_span("langgraph.generate", record_exception=False)
async def _generate(state: PlanState) -> dict[str, Any]:
    progress = state.get("progress")
    await phase('generating')
    if progress is not None:
        await progress(GenerationStage.GENERATING)
    errors = state["errors"]
    knowledge = state.get('knowledge')
    identity = get_prompt_identity('trip_plan', knowledge_enabled=bool(knowledge and knowledge.enabled))

    # generation-hardening D2：校验失败重试路径。
    # 复用上一轮已采集的上下文（state["messages"] 含工具结果），仅追加校验错误、
    # 不带 tools 直接请求模型修正——不再进入 _run_tool_loop 重跑工具循环。
    # 关键不变量：messages 必须由首轮回写，否则重试会丢失 POI 信息，比现状更差。
    prior = state["messages"]
    if prior is not None:
        repair_id = uuid4()
        recorder = cast(ActivityRecorder | None, current_activity())
        if recorder:
            await recorder.emit(repair_id, 'repair', 'validation_repair', 'running')
        record_retry()
        trace.get_current_span().add_event(
            "retry", {"component": "langgraph", "reason": "validation"}
        )
        knowledge = state.get('knowledge')
        feedback = build_validation_feedback(errors, state["trip"], knowledge)
        messages = list(prior)  # 复制，避免就地改 state
        if feedback:
            messages.append(build_data_message("本轮校验反馈（修复参考）", feedback))
        resp = await client.llm_chat(messages, prompt_tracking=PromptCall(identity, 'validation_repair'))  # 不带 tools → 模型无法再调用工具
        if recorder:
            await recorder.emit(repair_id, 'repair', 'validation_repair', 'succeeded')
        content = resp.choices[0].message.content or ""
        result = await _pack_result(content, state["attempts"], progress)
        result["messages"] = [*messages, {"role": "assistant", "content": redact_sensitive(content)[0]}]
        return result

    context = state.get("context")
    knowledge = state.get("knowledge")
    system = SYSTEM_PROMPT + ("\n" + KNOWLEDGE_RULES if knowledge and knowledge.enabled else "")
    messages = build_context_messages(system, context, trip=state["trip"])
    if errors:
        messages.append(build_data_message("本轮校验反馈（修复参考）", _format_errors(errors)))

    if knowledge and knowledge.enabled:
        messages.append(build_data_message("外部知识证据", knowledge.prompt))

    stack = AsyncExitStack()
    cover_evidence: dict[int, str] = {}
    content: str | None = None
    map_error = False
    reason = "unavailable"
    try:
        # 一次生成内复用同一条 MCP 连接：schema 拉取与所有工具调用走同一会话，
        # 避免每次 call_tool 都重新建连 + initialize（旧实现最大的无效开销）。
        try:
            mcp = await stack.enter_async_context(amap_bridge.open_session())
            tool_schemas = available_tools(await mcp.list_tools()) if mcp is not None else None
            reason = "no_tools" if mcp is not None else "unavailable"
        except ModelAdmissionError:
            raise
        except Exception:  # noqa: BLE001 — only MCP session setup/schema failures
            map_error = True
            mcp, tool_schemas = None, None
        if mcp is not None and tool_schemas:
            try:
                authorization = build_tool_data_authorization(context, state["trip"])
                with tool_data_authorization_scope(authorization):
                    content = await _run_tool_loop(
                        messages, tool_schemas, mcp, progress,
                        prompt_tracking=PromptCall(identity),
                        planning_attempt=state["attempts"] + 1,
                        cover_evidence=cover_evidence,
                    )
            except _McpToolError:
                map_error = True
    finally:
        # Close separately so a model failure never enters the map error handler.
        # A simultaneous close failure must not replace the original model error.
        try:
            await stack.aclose()
        except ModelAdmissionError:
            raise
        except Exception:  # noqa: BLE001 — only MCP session cleanup failures
            map_error = True

    if content is None or map_error:
        await fallback()
        if progress is not None and map_error:
            await progress(GenerationStage.GENERATING)
        if map_error:
            reason = "tool_loop_error"
            logger.warning("高德 MCP 工具循环异常，降级纯模型")
        trace.get_current_span().add_event(
            "degradation",
            {"from": "mcp", "to": "llm", "reason": reason},
        )
        messages.append({"role": "user", "content": _TOOL_FAILURE_NOTICE})
        content = (await client.llm_chat(messages, prompt_tracking=PromptCall(identity, 'tool_fallback'))).choices[0].message.content or ""

    result = await _pack_result(content, state["attempts"], progress)
    # 回写累计 messages（含工具结果），供校验失败重试复用，避免重跑工具循环。
    result["messages"] = [*messages, {'role': 'assistant', 'content': redact_sensitive(content)[0]}]
    result["cover_evidence"] = cover_evidence
    return result


@tracer.start_as_current_span("langgraph.validate", record_exception=False)
async def _validate(state: PlanState) -> dict[str, Any]:
    plan = state["plan"]
    attempt = state["attempts"]
    if plan is None:
        _record_validation(attempt, "itinerary")
        _record_validation(attempt, "knowledge")
        return {}  # 解析已失败,保留 _generate 收集的错误

    trip = state["trip"]
    itinerary_issues: list[tuple[str, str]] = []
    if not plan.days:
        itinerary_issues.append(("itinerary.days_empty", "行程至少要有 1 天"))
    elif len(plan.days) != trip.date_range.num_days:
        itinerary_issues.append((
            "itinerary.day_count_mismatch",
            f"行程应为 {trip.date_range.num_days} 天,实际输出了 {len(plan.days)} 天",
        ))
    for idx, day in enumerate(plan.days, 1):
        if not day.items:
            itinerary_issues.append((
                "itinerary.day_items_empty", f"第 {idx} 天没有任何安排,请至少安排 1 个地点",
            ))
    _record_validation(attempt, "itinerary", [code for code, _ in itinerary_issues])

    knowledge = state.get('knowledge')
    knowledge_enabled = knowledge is not None and knowledge.enabled
    knowledge_issues: list[KnowledgeIssue] = []
    if knowledge_enabled:
        for idx, day in enumerate(plan.days):
            expected = (trip.date_range.start_date + timedelta(days=idx)).isoformat()
            if day.date is None:
                day.date = expected
            elif day.date != expected:
                knowledge_issues.append(KnowledgeIssue(
                    'knowledge.date_mismatch', f'第{idx + 1}天日期应为{expected}，不能改变日期绕过参观条件',
                ))
    if knowledge is not None:
        knowledge_issues.extend(validate_knowledge_issues(plan, knowledge, state.get('knowledge_query', '')))
    knowledge_codes = [issue.rule_code for issue in knowledge_issues] if knowledge_enabled else None
    _record_validation(attempt, "knowledge", knowledge_codes)
    errors = [feedback for _, feedback in itinerary_issues]
    errors.extend(issue.feedback for issue in knowledge_issues)
    trace.get_current_span().set_attribute("tripilot.validation.error_count", len(errors))
    return {"errors": errors}


def _route(state: PlanState) -> str:
    if state["plan"] is not None and not state["errors"]:
        return END
    if state["attempts"] < MAX_ATTEMPTS:
        return "generate"
    return END


def build_graph() -> CompiledStateGraph[PlanState, None, PlanState, PlanState]:
    graph = StateGraph(PlanState)
    graph.add_node("generate", _generate)
    graph.add_node("validate", _validate)
    graph.add_edge(START, "generate")
    graph.add_edge("generate", "validate")
    graph.add_conditional_edges("validate", _route, {END: END, "generate": "generate"})
    return graph.compile()


_GRAPH = build_graph()


async def plan_itinerary(
    trip: Trip, context: PlanningContext | None = None,
    *, progress: ProgressCallback | None = None,
) -> tuple[TripPlan, list[dict] | None]:
    """运行生成图,返回通过校验的 TripPlan 与本轮累计 messages;
    重试用尽仍不通过则抛 ItineraryPlanError。

    messages 一并返回,供上层(planner.generate)在持久化前抽取封面图复用——
    否则含工具结果的消息会被封死在 LangGraph 内部状态里,无法在 graph 之外访问。
    """
    # Keep user requirements separate from system date/output instructions.
    knowledge_query = ''
    if context is not None:
        knowledge_query = context.latest_user_text
        if context.requirement:
            knowledge_query += '\n' + '\n'.join(context.requirement.constraints + context.requirement.travelers)
    knowledge = await gather_knowledge(trip, build_user_prompt(trip) + '\n' + knowledge_query)
    with tracer.start_as_current_span("langgraph.invoke", record_exception=False):
        state = await _GRAPH.ainvoke(
            {
                "trip": trip,
                "user_prompt": build_user_prompt(trip),
                "plan": None,
                "errors": [],
                "attempts": 0,
                "messages": None,
                "context": context,
                "progress": progress,
                "knowledge": knowledge,
                "knowledge_query": knowledge_query,
            }
        )
    if state["plan"] is None or state["errors"]:
        raise ItineraryPlanError(state["errors"])
    messages = state["messages"]
    cover_evidence = state.get("cover_evidence")
    if messages is not None and cover_evidence:
        messages = [
            {**message, "content": cover_evidence[index]} if index in cover_evidence else message
            for index, message in enumerate(messages)
        ]
    return state["plan"], messages
