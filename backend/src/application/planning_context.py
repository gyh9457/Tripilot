"""Build a bounded, role-preserving model context from an owned conversation."""

import json
from dataclasses import replace
from uuid import UUID

from src.domain.entities.conversation import Message, MessageRole
from src.domain.entities.trip import Trip
from src.domain.services.text_redaction import redact_sensitive
from src.domain.value_objects.planning_context import ContextMessage, PlanningContext
from src.domain.value_objects.requirement import ParsedRequirement

MAX_HISTORY_MESSAGES = 12
MAX_HISTORY_CHARS = 8_000
MAX_MESSAGE_CHARS = 2_000
MAX_TRIP_CHARS = 8_000

_OFF_TOPIC_REPLIES = {
    "我专注旅行规划。如果你要出行，告诉我目的地和日期，我来帮你安排。",
    "我是旅行规划助手，只处理与出行、行程相关的问题。需要我帮你规划一段行程吗？",
}


def summarize_trip(trip: Trip) -> tuple[dict, bool, int]:
    """Allowlist fields and retain every day before adding more items."""
    prefs = trip.preferences
    summary = {
        "destination": {
            "city": trip.destination.city,
            "country": trip.destination.country,
        },
        "date_range": {
            "start_date": trip.date_range.start_date.isoformat(),
            "end_date": trip.date_range.end_date.isoformat(),
        },
        "preferences": {
            "budget_level": prefs.budget_level,
            "pace": prefs.pace,
            "accommodation_type": prefs.accommodation_type,
        },
        "days": [
            {
                "day_number": day.day_number,
                "date": day.date.isoformat() if day.date else None,
                "items": [],
            }
            for day in sorted(trip.days, key=lambda day: day.day_number)
        ],
    }
    days = sorted(trip.days, key=lambda day: day.day_number)
    redactions = 0
    truncated = False
    for section in (summary["destination"], summary["preferences"]):
        for key, value in section.items():
            if isinstance(value, str):
                cleaned, count = redact_sensitive(value)
                redactions += count
                if len(cleaned) > 500:
                    cleaned = cleaned[-500:]
                    truncated = True
                section[key] = cleaned
    while summary["days"] and len(json.dumps(summary, ensure_ascii=False)) > MAX_TRIP_CHARS:
        summary["days"].pop()
        days.pop()
        truncated = True
    max_items = max((len(day.items) for day in days), default=0)
    for item_index in range(max_items):
        for day_index, day in enumerate(days):
            items = sorted(day.items, key=lambda item: item.order)
            if item_index >= len(items):
                continue
            item = items[item_index]
            name, count = redact_sensitive(item.name)
            redactions += count
            item_type, count = redact_sensitive(item.type)
            redactions += count
            value = {
                "type": item_type,
                "name": name,
                "start_time": item.time_slot.start.isoformat() if item.time_slot else None,
                "end_time": item.time_slot.end.isoformat() if item.time_slot else None,
            }
            summary["days"][day_index]["items"].append(value)
            if len(json.dumps(summary, ensure_ascii=False)) > MAX_TRIP_CHARS:
                summary["days"][day_index]["items"].pop()
                truncated = True
    return summary, truncated, redactions


def build_planning_context(
    messages: list[Message],
    conversation_id: UUID,
    current_message_id: UUID,
    current_text: str,
    *,
    trip: Trip | None = None,
    requirement: ParsedRequirement | None = None,
) -> PlanningContext:
    eligible = [
        message
        for message in sorted(messages, key=lambda m: (m.created_at, m.id))
        if message.conversation_id == conversation_id
        and message.id != current_message_id
        and message.type is None
        and message.role in (MessageRole.USER, MessageRole.ASSISTANT)
        and message.content.strip()
    ]
    # Existing off-topic replies are fixed text. Remove them and their preceding user
    # turn from planning history, while leaving the persisted conversation untouched.
    excluded: set[UUID] = set()
    for index, message in enumerate(eligible):
        if message.role == MessageRole.ASSISTANT and message.content in _OFF_TOPIC_REPLIES:
            excluded.add(message.id)
            if index and eligible[index - 1].role == MessageRole.USER:
                excluded.add(eligible[index - 1].id)
    eligible = [message for message in eligible if message.id not in excluded]

    selected: list[ContextMessage] = []
    used = 0
    redactions = 0
    truncated = False
    for message in reversed(eligible):
        content = message.content[-MAX_MESSAGE_CHARS:]
        if len(content) != len(message.content):
            truncated = True
        content, count = redact_sensitive(content)
        if len(selected) >= MAX_HISTORY_MESSAGES or used + len(content) > MAX_HISTORY_CHARS:
            truncated = True
            break
        selected.append(ContextMessage(message.role.value, content))
        used += len(content)
        redactions += count
    selected.reverse()
    latest, count = redact_sensitive(current_text)
    redactions += count
    trip_summary = None
    if trip is not None:
        trip_summary, trip_truncated, count = summarize_trip(trip)
        truncated |= trip_truncated
        redactions += count
    return PlanningContext(
        history=tuple(selected),
        latest_user_text=latest,
        trip_summary=trip_summary,
        requirement=requirement,
        truncated=truncated,
        redaction_count=redactions,
        character_count=used
        + len(latest)
        + (len(json.dumps(trip_summary, ensure_ascii=False)) if trip_summary else 0),
    )


def with_requirement(context: PlanningContext, requirement: ParsedRequirement) -> PlanningContext:
    redactions = 0

    def safe(value: str) -> str:
        nonlocal redactions
        result, count = redact_sensitive(value)
        redactions += count
        return result

    destination = requirement.destination
    if destination is not None:
        destination = replace(
            destination,
            city=safe(destination.city),
            country=safe(destination.country),
            region=safe(destination.region) if destination.region else None,
        )
    preferences = requirement.preferences
    preferences = replace(
        preferences,
        interests=[safe(item) for item in preferences.interests],
        budget_level=safe(preferences.budget_level),
        pace=safe(preferences.pace),
        accommodation_type=safe(preferences.accommodation_type)
        if preferences.accommodation_type
        else None,
    )
    sanitized = replace(
        requirement,
        destination=destination,
        preferences=preferences,
        travelers=[safe(item) for item in requirement.travelers],
        constraints=[safe(item) for item in requirement.constraints],
        must_visit=[safe(item) for item in requirement.must_visit],
    )
    return replace(
        context,
        requirement=sanitized,
        redaction_count=context.redaction_count + redactions,
    )
