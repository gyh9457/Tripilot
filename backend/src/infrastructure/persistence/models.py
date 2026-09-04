import uuid
from datetime import date as date_type, datetime, time, timezone

from sqlalchemy import JSON, Column, Text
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
    status: str = "generating"
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)
    conversation_id: uuid.UUID | None = Field(
        default=None, foreign_key="conversations.id", unique=True
    )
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


class MessageModel(SQLModel, table=True):
    __tablename__ = "messages"  # type: ignore[assignment]
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    conversation_id: uuid.UUID = Field(foreign_key="conversations.id", index=True)
    role: str = Field(max_length=16)
    content: str = Field(sa_column=Column(Text))
    created_at: datetime = Field(default_factory=_utc_now)
