"""行程生成的 LangGraph 编排。

图结构:

    START → generate → validate ─┬─(校验通过)────────────→ END
                                 ├─(未通过 且 尚有次数)──→ generate
                                 └─(未通过 且 次数用尽)──→ END

图只负责「产出一个通过校验的 TripPlan」,不碰 Trip 实体的状态迁移 —— 那是 planner 的事。
没有使用 checkpointer,因此状态里可以直接放不可序列化的 Trip 实体。
"""

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import ValidationError

from src.domain.entities.trip import Trip
from src.infrastructure.llm import client
from src.infrastructure.llm.prompts import SYSTEM_PROMPT, build_user_prompt
from src.infrastructure.llm.schemas import TripPlan

MAX_ATTEMPTS = 2

# 单次回传的错误条数上限,避免异常输出把 prompt 撑爆。
_MAX_ERRORS_IN_FEEDBACK = 10

_FEEDBACK_HEADER = "\n\n上一次的输出未通过校验,请修正以下问题后重新输出完整的 JSON:\n"


class PlanState(TypedDict):
    trip: Trip
    user_prompt: str
    plan: TripPlan | None
    errors: list[str]
    attempts: int


class ItineraryPlanError(Exception):
    """生成结果在达到重试上限后仍未通过校验。"""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors) or "行程生成结果未通过校验")
        self.errors = errors


def _validation_messages(exc: ValidationError) -> list[str]:
    messages = []
    for err in exc.errors():
        field = ".".join(str(part) for part in err["loc"])
        messages.append(f"{field}: {err['msg']}" if field else err["msg"])
    return messages[:_MAX_ERRORS_IN_FEEDBACK]


def _format_errors(errors: list[str]) -> str:
    return "\n".join(f"{idx}. {msg}" for idx, msg in enumerate(errors[:_MAX_ERRORS_IN_FEEDBACK], 1))


async def _generate(state: PlanState) -> dict[str, Any]:
    prompt = state["user_prompt"]
    if state["errors"]:
        prompt += _FEEDBACK_HEADER + _format_errors(state["errors"])

    raw = await client.llm_complete(SYSTEM_PROMPT, prompt)

    plan: TripPlan | None = None
    errors: list[str] = []
    try:
        plan = TripPlan.model_validate_json(raw)
    except ValidationError as exc:
        errors = [f"输出不符合约定格式:{msg}" for msg in _validation_messages(exc)]

    return {"plan": plan, "errors": errors, "attempts": state["attempts"] + 1}


async def _validate(state: PlanState) -> dict[str, Any]:
    plan = state["plan"]
    if plan is None:
        return {}  # 解析已失败,保留 _generate 收集的错误

    trip = state["trip"]
    errors: list[str] = []
    if not plan.days:
        errors.append("行程至少要有 1 天")
    elif len(plan.days) != trip.date_range.num_days:
        errors.append(f"行程应为 {trip.date_range.num_days} 天,实际输出了 {len(plan.days)} 天")
    for idx, day in enumerate(plan.days, 1):
        if not day.items:
            errors.append(f"第 {idx} 天没有任何安排,请至少安排 1 个地点")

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


async def plan_itinerary(trip: Trip) -> TripPlan:
    """运行生成图,返回通过校验的 TripPlan;重试用尽仍不通过则抛 ItineraryPlanError。"""
    state = await _GRAPH.ainvoke(
        {
            "trip": trip,
            "user_prompt": build_user_prompt(trip),
            "plan": None,
            "errors": [],
            "attempts": 0,
        }
    )
    if state["plan"] is None or state["errors"]:
        raise ItineraryPlanError(state["errors"])
    return state["plan"]
