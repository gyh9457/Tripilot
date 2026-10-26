from datetime import date
from uuid import uuid4

from src.domain.entities.trip import Day, Trip, TripItem
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.infrastructure.persistence.trip_repository import _trip_to_model, _model_to_trip
from src.presentation.schemas.trips import TripOut


def test_item_knowledge_survives_repository_and_api_projection():
    evidence = [{"title": "官方指南", "url": "https://example.gov.cn"}]
    trip = Trip(user_id=uuid4(), destination=Destination("厦门", "中国"),
                date_range=DateRange(date(2026, 10, 20), date(2026, 10, 20)),
                days=[Day(items=[TripItem(knowledge_evidence=evidence, knowledge_unknowns=["票价待确认"])])])
    restored = _model_to_trip(_trip_to_model(trip))
    output = TripOut.from_domain(restored).days[0].items[0]
    assert output.knowledge_evidence == evidence
    assert output.knowledge_unknowns == ["票价待确认"]


def test_manual_edit_retains_evidence_from_older_client_payload():
    from src.presentation.routes.trips import _day_from_out
    from src.presentation.schemas.trips import DayIn
    evidence = [{"title": "官方指南"}]
    item = TripItem(knowledge_evidence=evidence, knowledge_unknowns=["票价待确认"])
    day = Day(items=[item])
    trip = Trip(user_id=uuid4(), destination=Destination("厦门", "中国"),
                date_range=DateRange(date(2026, 10, 20), date(2026, 10, 20)), days=[day])
    payload = DayIn(id=str(day.id), day_number=1, items=[{"id": str(item.id), "type": "activity", "name": ""}])
    updated = _day_from_out(payload, trip).items[0]
    assert updated.knowledge_evidence == evidence
    assert updated.knowledge_unknowns == ["票价待确认"]


def test_manual_edit_ignores_forged_evidence_and_clears_changed_item():
    from src.presentation.routes.trips import _day_from_out
    from src.presentation.schemas.trips import DayIn
    item = TripItem(knowledge_evidence=[{"title": "旧指南"}])
    day = Day(items=[item])
    trip = Trip(user_id=uuid4(), destination=Destination("厦门", "中国"),
                date_range=DateRange(date(2026, 10, 20), date(2026, 10, 20)), days=[day])
    payload = DayIn(id=str(day.id), day_number=1, items=[{"id": str(item.id), "type": "activity", "name": "鼓浪屿", "knowledge_evidence": [{"title": "新指南"}], "knowledge_unknowns": ["票价待确认"]}])
    updated = _day_from_out(payload, trip).items[0]
    assert updated.knowledge_evidence == []
    assert updated.knowledge_unknowns == []


def test_manual_edit_ignores_forged_evidence_for_unchanged_item():
    from src.presentation.routes.trips import _day_from_out
    from src.presentation.schemas.trips import DayIn
    evidence = [{"title": "官方原件"}]
    item = TripItem(name="鼓浪屿", knowledge_evidence=evidence)
    day = Day(items=[item])
    trip = Trip(user_id=uuid4(), destination=Destination("厦门", "中国"),
                date_range=DateRange(date(2026, 10, 20), date(2026, 10, 20)), days=[day])
    payload = DayIn(id=str(day.id), day_number=1, items=[{"id": str(item.id), "type": "activity", "name": item.name, "knowledge_evidence": [{"title": "伪造来源"}], "knowledge_unknowns": ["伪造事项"]}])
    updated = _day_from_out(payload, trip).items[0]
    assert updated.knowledge_evidence == evidence
    assert updated.knowledge_unknowns == []
