from datetime import date
from uuid import UUID, uuid4

from src.domain.entities.conversation import Conversation, ConversationListItem
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.entities.user import User
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences


def test_user_has_generated_uuid():
    u = User(email="a@b.com", hashed_password="x")
    assert isinstance(u.id, UUID)


def test_trip_defaults_to_planning():
    trip = make_trip()
    assert trip.status == TripStatus.PLANNING
    assert trip.days == []
    assert trip.preferences.interests == []


def test_trip_status_has_two_values():
    # 行程状态收敛为 PLANNING/GENERATED，见 trip-generation spec。
    assert TripStatus.PLANNING.value == "PLANNING"
    assert TripStatus.GENERATED.value == "GENERATED"


def test_day_holds_items_in_order():
    item = TripItem(type="attraction", name="浅草寺", order=1)
    day = Day(day_number=1, date=date(2026, 9, 1), items=[item])
    assert day.items[0].name == "浅草寺"
    assert day.day_number == 1


def test_conversation_message_presence_is_independent_of_title():
    renamed_empty = ConversationListItem(
        conversation=Conversation(user_id=uuid4(), title="东京之旅"),
        first_message_content=None,
    )
    titled_new = ConversationListItem(
        conversation=Conversation(user_id=uuid4()),
        first_message_content="新对话",
    )
    assert renamed_empty.has_user_message is False
    assert titled_new.has_user_message is True


def make_trip() -> Trip:
    return Trip(
        user_id=uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
        preferences=TravelPreferences(),
    )
