"""Extract complete planning candidates from model text for the live preview."""

import json
import re
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from contextvars import ContextVar

from opentelemetry import trace
from pydantic import ValidationError

from src.domain.services.itinerary_revision import HOTEL_TYPES, PERIODS
from src.domain.services.text_redaction import redact_sensitive
from src.infrastructure.llm.schemas import DayPlan

PreviewPublisher = Callable[[list[dict]], Awaitable[None]]
preview_config: ContextVar[tuple[PreviewPublisher, dict | None] | None] = ContextVar(
    "plan_preview", default=None
)


@contextmanager
def plan_preview(publish: PreviewPublisher, revision_scope: dict | None = None):
    token = preview_config.set((publish, revision_scope))
    try:
        yield
    finally:
        preview_config.reset(token)


def _preview_item(item) -> dict[str, str]:
    result = {"name": redact_sensitive(item.name)[0][:160]}
    for field in ("start_time", "end_time"):
        value = getattr(item, field)
        if value and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
            result[field] = value
    return result


def _scoped_item(candidate: dict, scope: dict) -> dict[str, str] | None:
    from src.infrastructure.llm.revision_planner import RevisionItem

    item = RevisionItem.model_validate(candidate)
    targets = scope["target_item_ids"]
    if item.replaces_item_id is not None and item.replaces_item_id not in targets:
        return None
    is_hotel = item.type.strip().lower() in HOTEL_TYPES
    preview = _preview_item(item)
    if scope.get("hotel_replacement"):
        return preview if is_hotel and item.replaces_item_id in targets else None
    if is_hotel or re.search(r"酒店|宾馆|旅馆|民宿", item.name):
        return None
    if "start_time" not in preview or "end_time" not in preview:
        return None
    start, end = (int(value[:2]) * 60 + int(value[3:]) for value in (
        preview["start_time"], preview["end_time"],
    ))
    lower, upper = PERIODS[scope["period"]]
    return preview if lower <= start < end <= upper else None


class PlanPreview:
    def __init__(self, publish: PreviewPublisher, revision_scope: dict | None):
        self.publish = publish
        self.revision_scope = revision_scope
        field = "items" if revision_scope is not None else "days"
        self.prefix = re.compile(r'\s*\{\s*"' + field + r'"\s*:\s*\[')
        self.buffer = ""
        self.started = False
        self.closed = False
        self.days: dict[int, list[dict]] = {}
        self.decoder = json.JSONDecoder()

    async def suppress(self) -> None:
        self.closed = True
        if self.days:
            self.days.clear()
            await self.publish([])

    async def feed(self, content: str) -> None:
        if self.closed:
            return
        self.buffer += content
        if len(self.buffer) > 512_000:
            self.closed = True
            return
        if not self.started:
            match = self.prefix.match(self.buffer)
            if match is None:
                return
            self.buffer = self.buffer[match.end():]
            self.started = True
        while True:
            self.buffer = self.buffer.lstrip()
            if self.buffer.startswith(","):
                self.buffer = self.buffer[1:].lstrip()
            if self.buffer.startswith("]"):
                self.closed = True
                return
            # A closing brace is required before the decoder can accept a day or item.
            if not self.buffer.startswith("{"):
                return
            try:
                candidate, end = self.decoder.raw_decode(self.buffer)
            except json.JSONDecodeError:
                return
            except (ValueError, RecursionError):
                self.closed = True
                return
            self.buffer = self.buffer[end:]
            first_candidate = not self.days
            try:
                if self.revision_scope is None:
                    day = DayPlan.model_validate(candidate)
                    if 1 <= day.day_number <= 60 and day.items:
                        self.days[day.day_number] = [_preview_item(item) for item in day.items[:50]]
                    else:
                        continue
                else:
                    preview = _scoped_item(candidate, self.revision_scope)
                    if preview is None:
                        continue
                    items = self.days.setdefault(self.revision_scope["day_number"], [])
                    if len(items) >= 50:
                        return
                    items.append(preview)
            except ValidationError:
                continue
            if first_candidate:
                trace.get_current_span().add_event("planning.stream.first_candidate_ready", {
                    "kind": "revision_item" if self.revision_scope is not None else "day",
                })
            await self.publish([
                {"day_number": number, "items": list(items)}
                for number, items in sorted(self.days.items())
            ])
