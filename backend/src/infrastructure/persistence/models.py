import uuid
from datetime import date as date_type, datetime, time, timezone

from sqlalchemy import JSON, Boolean, Column, Integer, Text, UniqueConstraint, ForeignKey, ForeignKeyConstraint, Uuid
from sqlmodel import Field, Relationship, SQLModel


def _utc_now() -> datetime:
    # datetime.utcnow() 已弃用；保持 naive（与 DB 列一致），仅替换实现
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UserModel(SQLModel, table=True):
    __tablename__ = "users"  # type: ignore[assignment]
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    email: str = Field(index=True, unique=True)
    hashed_password: str
    display_name: str | None = None
    created_at: datetime = Field(default_factory=_utc_now)
    # 会话吊销计数：重置密码时自增，旧令牌因 token_version 不匹配而失效（auth-password-reset）。
    token_version: int = Field(default=0, sa_column=Column(Integer(), nullable=False, server_default="0"))
    is_active: bool = Field(default=True, sa_column=Column(Boolean(), nullable=False, server_default="true"))
    trips: list["TripModel"] = Relationship(back_populates="user")


class TripModel(SQLModel, table=True):
    __tablename__ = "trips"  # type: ignore[assignment]
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="users.id", index=True)
    city: str
    country: str
    region: str | None = None
    start_date: date_type
    end_date: date_type
    interests: list = Field(default_factory=list, sa_column=Column(JSON))
    budget_level: str = "medium"
    pace: str = "moderate"
    accommodation_type: str | None = None
    # 行程状态收敛为 PLANNING/GENERATED，见 trip-generation spec；
    # 应用层保证不出现其它值。无 DB CHECK 约束（设计决策 7）。
    status: str = "PLANNING"
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)
    # 1:1 绑定会话，行程不能脱离会话独立存在。基线兼容历史 NULL。
    conversation_id: uuid.UUID | None = Field(
        default=None, foreign_key="conversations.id", unique=True
    )
    # 软删时间戳。读取层 WHERE deleted_at IS NULL 过滤；
    # 删除不再用 TripStatus.DELETED 枚举，枚举已砍（设计决策 6）。
    current_run_id: uuid.UUID | None = Field(default=None, index=True)
    current_version_id: uuid.UUID | None = Field(default=None, sa_column=Column(Uuid, ForeignKey("itinerary_versions.id", name="fk_trip_current_version", use_alter=True), nullable=True))
    deleted_at: datetime | None = Field(default=None, index=True)
    user: UserModel | None = Relationship(back_populates="trips")
    days: list["DayModel"] = Relationship(
        back_populates="trip",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class DayModel(SQLModel, table=True):
    __tablename__ = "days"  # type: ignore[assignment]
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    trip_id: uuid.UUID = Field(foreign_key="trips.id", index=True)
    day_number: int
    date: date_type | None = None
    # 日级封面图（trip-cover-image）：地图服务 POI 图片地址，可空。
    cover_image: str | None = None
    trip: TripModel | None = Relationship(back_populates="days")
    items: list["TripItemModel"] = Relationship(
        back_populates="day",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class TripItemModel(SQLModel, table=True):
    __tablename__ = "trip_items"  # type: ignore[assignment]
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    day_id: uuid.UUID = Field(foreign_key="days.id", index=True)
    type: str
    name: str
    description: str = ""
    knowledge_evidence: list[dict] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    knowledge_unknowns: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    location: dict | None = Field(default=None, sa_column=Column(JSON))
    start_time: time | None = None
    end_time: time | None = None
    order: int = 0
    day: DayModel | None = Relationship(back_populates="items")


class ConversationModel(SQLModel, table=True):
    __tablename__ = "conversations"  # type: ignore[assignment]
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="users.id", index=True)
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)
    # 标题覆盖（conversation-item-actions）：用户显式重命名后非空，优先于首条消息派生。
    title: str | None = Field(default=None, max_length=255)
    # 软删时间戳（conversation-item-actions）：读取层 WHERE deleted_at IS NULL 过滤；
    # 与 trips.deleted_at 约定一致，删除不物理删除以保留对话历史。
    deleted_at: datetime | None = Field(default=None, index=True)


class MessageModel(SQLModel, table=True):
    __tablename__ = "messages"  # type: ignore[assignment]
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    conversation_id: uuid.UUID = Field(foreign_key="conversations.id", index=True)
    role: str = Field(max_length=16)
    content: str = Field(sa_column=Column(Text))
    # 语义类型（普通对话消息为 NULL；系统消息须显式标注，如 GENERATION_FAILED）。
    # 与 alembic 迁移 c3d4e5f6a7b8 列宽对齐。无 DB CHECK（设计决策 5）。
    type: str | None = Field(default=None, max_length=32)
    created_at: datetime = Field(default_factory=_utc_now)


class ModelQuotaModel(SQLModel, table=True):
    __tablename__ = "model_daily_quotas"  # type: ignore[assignment]
    day: date_type = Field(primary_key=True)
    scope: str = Field(primary_key=True, max_length=64)
    used: int = Field(default=0)


class PlanningCapacityGuard(SQLModel, table=True):
    __tablename__ = "planning_capacity_guard"
    id: int = Field(default=1, primary_key=True)


class PlanningOperationModel(SQLModel, table=True):
    __tablename__ = "planning_operations"
    operation_id: uuid.UUID = Field(primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="users.id", index=True)
    conversation_id: uuid.UUID | None = Field(default=None, foreign_key="conversations.id", index=True)
    kind: str = Field(max_length=32)
    fingerprint: str = Field(max_length=64)
    state: str = Field(default="reserved", index=True, max_length=32)
    trip_id: uuid.UUID | None = Field(default=None, foreign_key="trips.id", index=True)
    run_id: uuid.UUID | None = Field(default=None, index=True)
    owner_instance: str | None = Field(default=None, index=True, max_length=64)
    created_at: datetime = Field(default_factory=_utc_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    cancel_requested_at: datetime | None = None
    previous_trip: dict | None = Field(default=None, sa_column=Column(JSON))
    deadline: datetime
    response: dict | None = Field(default=None, sa_column=Column(JSON))
    response_status: int | None = None
    error: dict | None = Field(default=None, sa_column=Column(JSON))
    revision: dict | None = Field(default=None, sa_column=Column(JSON))
    result_version_id: uuid.UUID | None = Field(default=None)
    no_change: bool = Field(default=False, sa_column=Column(Boolean, nullable=False, server_default="false"))


class ItineraryVersionModel(SQLModel, table=True):
    __tablename__ = "itinerary_versions"
    __table_args__ = (
        UniqueConstraint("trip_id", "sequence"),
        UniqueConstraint("trip_id", "id"),
        ForeignKeyConstraint(["trip_id", "parent_version_id"], ["itinerary_versions.trip_id", "itinerary_versions.id"], name="fk_version_parent_same_trip"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    trip_id: uuid.UUID = Field(foreign_key="trips.id", index=True)
    parent_version_id: uuid.UUID | None = None
    sequence: int
    snapshot_schema_version: int = 1
    snapshot: dict = Field(sa_column=Column(JSON, nullable=False))
    change_kind: str = Field(max_length=16)
    scope: dict | None = Field(default=None, sa_column=Column(JSON))
    change_summary: str = ""
    operation_id: uuid.UUID | None = Field(default=None, foreign_key="planning_operations.operation_id")
    run_id: uuid.UUID | None = Field(default=None, foreign_key="planning_runs.run_id", unique=True)
    created_at: datetime = Field(default_factory=_utc_now)


class PlanningRunModel(SQLModel, table=True):
    __tablename__ = "planning_runs"
    run_id: uuid.UUID = Field(primary_key=True)
    operation_id: uuid.UUID = Field(foreign_key="planning_operations.operation_id", unique=True)
    trip_id: uuid.UUID = Field(foreign_key="trips.id", index=True)
    state: str = Field(default="dispatch_pending", index=True, max_length=32)
    owner_instance: str | None = Field(default=None, index=True, max_length=64)
    created_at: datetime = Field(default_factory=_utc_now)
    activity_version: int | None = None
    activity_history_state: str = Field(default="partial", max_length=16)
    activity_seq: int = Field(default=0)
    activity_complete: bool = Field(default=False)
    queue_cleaned: bool = Field(default=False)
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    deadline: datetime
    error: dict | None = Field(default=None, sa_column=Column(JSON))


class PlanningActivityEventModel(SQLModel, table=True):
    __tablename__ = "planning_activity_events"
    __table_args__ = (UniqueConstraint("run_id", "activity_id", "state"),)
    run_id: uuid.UUID = Field(foreign_key="planning_runs.run_id", primary_key=True, ondelete="CASCADE")
    seq: int = Field(primary_key=True)
    activity_id: uuid.UUID = Field(index=True)
    state: str = Field(max_length=16)
    payload: dict = Field(sa_column=Column(JSON, nullable=False))


class PlanningExternalPermit(SQLModel, table=True):
    __tablename__ = "planning_external_permits"
    token: uuid.UUID = Field(primary_key=True)
    kind: str = Field(index=True, max_length=16)
    operation_id: uuid.UUID | None = Field(default=None, foreign_key="planning_operations.operation_id", index=True)
    owner_instance: str = Field(index=True, max_length=64)
    created_at: datetime = Field(default_factory=_utc_now)
    deadline: datetime
