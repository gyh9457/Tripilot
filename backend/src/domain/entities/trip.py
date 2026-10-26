from dataclasses import dataclass, field
from datetime import date as date_type, datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot


def _utc_now() -> datetime:
    # datetime.utcnow() 已弃用；保持 naive（与 DB 列一致），仅替换实现
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TripStatus(Enum):
    # 行程状态收敛为两态，见 openspec/specs/trip-generation。
    # PLANNING：方案未就绪（含后台生成中、生成失败回退态）；
    # GENERATED：方案已落地，可编辑、可基于此重新规划。
    # 删除走 deleted_at 软删列；失败信息走 conversation 消息流（type=GENERATION_FAILED）；
    # 不存在已废弃的 draft/confirmed/archived/deleted/failed 终态。
    # 值为大写字面量，与 API/DB 线上的 status 一致（前端类型与 trip-generation spec 均用大写）。
    PLANNING = "PLANNING"
    GENERATED = "GENERATED"


@dataclass
class TripItem:
    id: UUID = field(default_factory=uuid4)
    type: str = "activity"
    name: str = ""
    description: str = ""
    location: dict | None = None
    time_slot: TimeSlot | None = None
    order: int = 0
    knowledge_evidence: list[dict] = field(default_factory=list)
    knowledge_unknowns: list[str] = field(default_factory=list)


@dataclass
class Day:
    id: UUID = field(default_factory=uuid4)
    day_number: int = 1
    date: date_type | None = None
    items: list[TripItem] = field(default_factory=list)
    # 日级封面图（trip-cover-image）：地图服务 POI 图片地址，可空（无图/取图失败）。
    cover_image: str | None = None


@dataclass
class Trip:
    user_id: UUID
    destination: Destination
    date_range: DateRange
    preferences: TravelPreferences = field(default_factory=TravelPreferences)
    # 见 openspec/trip-generation：行程创建即 PLANNING，生成成功翻 GENERATED，失败不翻终态。
    status: TripStatus = TripStatus.PLANNING
    days: list[Day] = field(default_factory=list)
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)
    # 1:1 绑定唯一会话，行程不能脱离会话独立存在（见 trip-generation "行程必须归属会话"）。
    conversation_id: UUID | None = None  # 基线兼容：history 历史行程允许为空，新建路径由 use case 必填拦截
    # 软删时间戳。读取层 WHERE deleted_at IS NULL 过滤。
    # 删除走显式软删而非 TripStatus.DELETED，废弃枚举已砍。
    deleted_at: datetime | None = None

    # Response projection of the durable current operation; Trip.status stays two-state.
    operation_id: UUID | None = None
    run_id: UUID | None = None
    current_version_id: UUID | None = None
    published_run_id: UUID | None = None
    revision: dict | None = None
