from datetime import date, time

from src.application.planning_activity import phase
from src.domain.entities.trip import Day, Trip, TripItem
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.generation_progress import ProgressCallback
from src.domain.value_objects.planning_context import PlanningContext
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.llm.cover_image import CoverImageResolver
from src.infrastructure.llm.graph import plan_itinerary
from src.infrastructure.llm.schemas import DayPlan, ItemPlan
from src.infrastructure.llm.tool_data_authorization import build_tool_data_authorization


def _parse_time(raw: str | None) -> time | None:
    if not raw:
        return None
    try:
        return time.fromisoformat(raw)
    except ValueError:
        return None


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _to_item(raw: ItemPlan, order: int) -> TripItem:
    start, end = _parse_time(raw.start_time), _parse_time(raw.end_time)
    return TripItem(
        type=raw.type,
        name=raw.name,
        description=raw.description,
        location=raw.location,
        time_slot=TimeSlot(start=start, end=end) if start and end else None,
        order=order,
        knowledge_evidence=raw.knowledge_evidence,
        knowledge_unknowns=raw.knowledge_unknowns,
    )


def _to_day(raw: DayPlan, day_number: int) -> Day:
    return Day(
        day_number=day_number,
        date=_parse_date(raw.date),
        items=[_to_item(item, idx) for idx, item in enumerate(raw.items, 1)],
        cover_image=raw.cover_image,
    )


class LiteLLMItineraryPlanner(ItineraryPlanner):
    async def generate(
        self, trip: Trip, context: PlanningContext | None = None,
        *, progress: ProgressCallback | None = None,
    ) -> Trip:
        # planner 仅负责按 LLM 输出填充 days；status 翻转由 use case 控制
        # （trip-generation spec，失败不回翻为终态，由 complete_generation 负责）。
        try:
            plan, messages = await plan_itinerary(trip, context, progress=progress)
        except Exception:
            # 不再本地设 FAILED（已废弃枚举）；失败翻转移交给 use case 写消息。
            raise

        # LLM 产出后、持久化前解析封面图（trip-cover-image D2）：
        # 复用生成过程中已采集的工具结果，必要时按日 ≤1 次定向补取。
        await phase('enriching')
        plan = await CoverImageResolver.from_settings().resolve(
            plan,
            messages,
            progress=progress,
            authorization=build_tool_data_authorization(context, trip),
        )

        trip.days = [_to_day(day, idx) for idx, day in enumerate(plan.days, 1)]
        return trip
