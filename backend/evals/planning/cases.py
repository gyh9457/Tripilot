"""Versioned synthetic inputs; validate every case before any model call."""

import json
import re
from datetime import date
from pathlib import Path

from src.infrastructure.llm.schemas import RequirementParse, TripPlan

CASE_FILE = Path(__file__).parent / "v1" / "cases.json"
CATEGORIES = {"multi_turn", "constraints", "relative", "mcp"}
KINDS = {
    "turn_field",
    "reply_contains",
    "generation_count",
    "plan_valid",
    "names_include",
    "names_exclude",
    "manual",
    "mcp_called",
    "context_field",
}
REQUIREMENT_PATH = (
    r"(?:intent|action|missing_required|travelers|constraints|must_visit|"
    r"destination\.(?:city|country|region)|date_range\.(?:start_date|end_date)|"
    r"preferences\.(?:interests|budget_level|pace|accommodation_type))"
)


def _validate_cases(cases: list[dict]) -> None:
    seen = set()
    if not cases:
        raise ValueError("empty case set")
    for case in cases:
        if case["id"] in seen:
            raise ValueError("duplicate case ID")
        seen.add(case["id"])
        if not isinstance(case["id"], str) or not case["id"].strip():
            raise ValueError("case ID required")
        if case.get("case_type") not in {None, "partial"}:
            raise ValueError("unknown evaluation case type")
        if case.get("case_type") == "partial":
            from evals.planning.revisions import validate_revision_case
            validate_revision_case(case)
            continue
        if case["category"] not in CATEGORIES or case["mcp"] not in {"unavailable", "empty"}:
            raise ValueError("unknown category or MCP condition")
        if not case.get("turns") or not case.get("checks"):
            raise ValueError("turns and checks are required")
        ids = set()
        for check in case["checks"]:
            if check["id"] in ids or check["kind"] not in KINDS:
                raise ValueError("invalid check ID or kind")
            ids.add(check["id"])
            if check["kind"] in {"turn_field", "reply_contains"} and (
                type(check.get("turn")) is not int or not 0 <= check["turn"] < len(case["turns"])
            ):
                raise ValueError("invalid turn target")
            if check.get("dimension") not in CATEGORIES | {"structure"}:
                raise ValueError("unknown check dimension")
            if check["kind"] == "manual" and not check.get("rubric"):
                raise ValueError("manual rubric required")
            if check["kind"] in {"turn_field", "context_field"} and not check.get("path"):
                raise ValueError("field path required")
            if check["kind"] == "turn_field" and not re.fullmatch(
                rf"(?:generated|parsed\.{REQUIREMENT_PATH})", check["path"]
            ):
                raise ValueError("unknown turn field path")
            if check["kind"] == "context_field" and not re.fullmatch(
                rf"(?:requirement\.{REQUIREMENT_PATH}|trip_summary\.days\.\d+\.items\.\d+\.(?:name|type|start_time|end_time))",
                check["path"],
            ):
                raise ValueError("unknown context field path")
            if check["kind"] == "context_field" and check["path"].startswith("trip_summary."):
                parts = check["path"].split(".")
                try:
                    case["baseline"]["days"][int(parts[2])]["items"][int(parts[4])]
                except (KeyError, IndexError) as exc:
                    raise ValueError("baseline path does not exist") from exc
            if (
                check["kind"]
                in {
                    "turn_field",
                    "context_field",
                    "reply_contains",
                    "generation_count",
                    "names_include",
                    "names_exclude",
                }
                and "value" not in check
            ):
                raise ValueError("check value required")
            if check["kind"] in {"names_include", "names_exclude", "reply_contains"} and (
                not isinstance(check["value"], list)
                or not check["value"]
                or any(not isinstance(v, str) or not v.strip() for v in check["value"])
            ):
                raise ValueError("nonempty list required")
            if "day" in check and (
                type(check["day"]) is not int or not 1 <= check["day"] <= len(case["plan"]["days"])
            ):
                raise ValueError("invalid day filter")
            if "type" in check and (
                not isinstance(check["type"], str) or not check["type"].strip()
            ):
                raise ValueError("invalid type filter")
            if check["kind"] == "generation_count" and (
                type(check["value"]) is not int or check["value"] < 0
            ):
                raise ValueError("invalid generation count")
            if (
                check["kind"] == "turn_field"
                and check["path"] == "generated"
                and type(check["value"]) is not bool
            ):
                raise ValueError("generated expectation must be boolean")
        for turn in case["turns"]:
            if (
                not isinstance(turn.get("text"), str)
                or not turn["text"].strip()
                or len(turn["text"]) > 4000
                or not isinstance(turn.get("response"), dict)
            ):
                raise ValueError("turn text and contract response required")
            RequirementParse.model_validate(turn["response"])
            dates = turn["response"].get("date_range")
            if dates:
                start = date.fromisoformat(dates["start_date"])
                end = date.fromisoformat(dates["end_date"])
                if end < start:
                    raise ValueError("reversed date range")
        if not case.get("plan") or not case.get("dates"):
            raise ValueError("fixed plan and dates required")
        TripPlan.model_validate(case["plan"])
        if case["category"] == "relative" and not case.get("baseline"):
            raise ValueError("relative case requires a baseline")
        if case.get("baseline"):
            TripPlan.model_validate(case["baseline"])
        start, end = map(date.fromisoformat, case["dates"])
        if end < start:
            raise ValueError("reversed case dates")


def validate_cases(cases: list[dict]) -> None:
    try:
        _validate_cases(cases)
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("malformed case data") from exc


def load_cases(path: Path = CASE_FILE) -> list[dict]:
    cases = json.loads(path.read_text())
    validate_cases(cases)
    return cases
