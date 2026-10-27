"""Source-aware guard for data copied from prior conversation turns into map calls."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{7,}|[\u3400-\u9fff]{5,}")


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [str(value)]
    if isinstance(value, dict):
        return [text for part in value.values() for text in _strings(part)]
    if isinstance(value, (list, tuple)):
        return [item for part in value for item in _strings(part)]
    return []


def _field_strings(value: Any, names: tuple[str, ...]) -> list[str]:
    if value is None:
        return []
    return [text for name in names for text in _strings(getattr(value, name, None))]


@dataclass(frozen=True)
class ToolDataAuthorization:
    """Terms in old free-form messages that are not present in authorized facts."""

    untrusted_terms: frozenset[str]

    def permits(self, arguments: dict[str, str]) -> bool:
        return not any(
            term.casefold() in self.untrusted_terms
            for value in arguments.values()
            for term in _TOKEN.findall(value)
        )


_AUTHORIZATION: ContextVar[ToolDataAuthorization | None] = ContextVar(
    "tool_data_authorization", default=None
)


def build_tool_data_authorization(
    context: Any = None,
    trip: Any = None,
    *,
    additional_authorized_values: tuple[str, ...] = (),
) -> ToolDataAuthorization:
    """Permit current/structured travel facts while tracking prior free-form text.

    The current user message authorizes its own query. Historical structured travel
    facts (destination, preferences, named places and must-visit entries) remain usable;
    arbitrary prose from history does not become an outbound authorization.
    """
    authorized = list(additional_authorized_values)
    history: list[str] = []
    if context is not None:
        authorized.extend(_strings(getattr(context, "latest_user_text", None)))
        history.extend(
            text
            for message in getattr(context, "history", ())
            for text in _strings(getattr(message, "content", None))
        )
        requirement = getattr(context, "requirement", None)
        if requirement is not None:
            authorized.extend(_field_strings(getattr(requirement, "destination", None), ("city", "country", "region")))
            authorized.extend(_field_strings(getattr(requirement, "preferences", None), (
                "interests", "budget_level", "pace", "accommodation_type"
            )))
            authorized.extend(_field_strings(requirement, ("travelers", "must_visit")))
    if trip is not None:
        authorized.extend(_field_strings(getattr(trip, "destination", None), ("city", "country", "region")))
        authorized.extend(_field_strings(getattr(trip, "preferences", None), (
            "interests", "budget_level", "pace", "accommodation_type"
        )))
        for day in getattr(trip, "days", ()):
            for item in getattr(day, "items", ()):
                authorized.extend(_field_strings(item, ("name",)))
                authorized.extend(_strings(getattr(item, "location", None)))
    allowed_terms = {term.casefold() for value in authorized for term in _TOKEN.findall(value)}
    historical_terms = {
        term.casefold() for text in history for term in _TOKEN.findall(text)
    }
    return ToolDataAuthorization(frozenset(historical_terms - allowed_terms))


@contextmanager
def tool_data_authorization_scope(authorization: ToolDataAuthorization) -> Iterator[None]:
    token = _AUTHORIZATION.set(authorization)
    try:
        yield
    finally:
        _AUTHORIZATION.reset(token)


def current_tool_data_authorization() -> ToolDataAuthorization | None:
    return _AUTHORIZATION.get()


def authorized_tool_arguments(arguments: dict[str, str]) -> bool:
    authorization = current_tool_data_authorization()
    return authorization is None or authorization.permits(arguments)
