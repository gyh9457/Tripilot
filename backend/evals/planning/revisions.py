"""Restricted revision contract cases using production planning and domain rules."""

import json
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import time
from unittest.mock import patch
from uuid import UUID

from litellm import ModelResponse

from src.domain.services.itinerary_revision import (
    RevisionValidationError,
    diff_snapshots,
    merge_revision,
    resolve_revision,
    snapshot_trip,
    trip_from_snapshot,
)
from src.infrastructure.llm import revision_planner

VERSION = "partial-revisions-v1"
DIMENSIONS = {
    "revision_outcome",
    "untouched_preservation",
    "revision_derived",
    "diff_consistency",
    "modification_requirements",
}
CHECK_DIMENSIONS = {
    "revision_outcome": "revision_outcome",
    "revision_preservation": "untouched_preservation",
    "revision_derived": "revision_derived",
    "revision_diff": "diff_consistency",
    "revision_requirements": "modification_requirements",
    "manual": "modification_requirements",
}


def validate_revision_case(case):
    if case.get("version") != VERSION or case.get("category") != "relative":
        raise ValueError("unknown partial revision case version/category")
    if case.get("mcp") not in {"unavailable", "structured", "empty"}:
        raise ValueError("invalid partial MCP condition")
    if (
        not isinstance(case.get("turns"), list)
        or len(case["turns"]) != 1
        or not isinstance(case["turns"][0].get("text"), str)
        or not 0 < len(case["turns"][0]["text"].strip()) <= 4000
    ):
        raise ValueError("partial case needs one bounded instruction")
    trip = trip_from_snapshot(case["baseline"])
    baseline = snapshot_trip(trip)
    if (
        baseline != case["baseline"]
        or len(trip.days) != trip.date_range.num_days
        or sorted(d.day_number for d in trip.days) != list(range(1, len(trip.days) + 1))
        or any(not d.items for d in trip.days)
    ):
        raise ValueError("partial baseline must be a complete fixed business snapshot")
    day_ids = {str(d.id) for d in trip.days}
    items = {str(i.id) for d in trip.days for i in d.items}
    if len(day_ids) != len(trip.days) or len(items) != sum(len(d.items) for d in trip.days):
        raise ValueError("partial baseline IDs must be unique")
    for day in trip.days:
        for item in day.items:
            if item.type not in {"hotel", "accommodation", "lodging"} and (
                not item.time_slot or item.time_slot.start >= item.time_slot.end
            ):
                raise ValueError("partial fixtures require valid existing activity times")
    if case.get("dates") != [
        trip.date_range.start_date.isoformat(),
        trip.date_range.end_date.isoformat(),
    ]:
        raise ValueError("partial case dates must match the frozen baseline")
    expected = case["expected"]
    if expected.get("outcome") not in {"succeeded", "rejected", "clarification", "no_change"}:
        raise ValueError("invalid partial expected outcome")
    if expected.get("day_id") not in day_ids or not isinstance(
        expected.get("target_item_ids"), list
    ):
        raise ValueError("invalid partial expected day or target")
    if len(set(expected["target_item_ids"])) != len(expected["target_item_ids"]):
        raise ValueError("duplicate partial expected target")
    if not set(expected["target_item_ids"]) <= items:
        raise ValueError("unknown partial expected target")
    for item_id in expected["target_item_ids"]:
        UUID(item_id)
    target_day = next(d for d in trip.days if str(d.id) == expected["day_id"])
    if not set(expected["target_item_ids"]) <= {str(i.id) for i in target_day.items}:
        raise ValueError("partial expected targets must belong to the expected day")
    if not isinstance(expected.get("names"), list) or any(
        not isinstance(name, str) or not name.strip() for name in expected["names"]
    ):
        raise ValueError("partial expected names must be nonempty strings")
    responses = case.get("candidate_responses")
    if (
        not isinstance(responses, list)
        or not 1 <= len(responses) <= 2
        or any(not isinstance(r, dict) for r in responses)
    ):
        raise ValueError("partial fixtures need one or two bounded response objects")
    if not isinstance(case.get("tool_result"), dict):
        raise TypeError("partial tool result must be structured")
    if case.get("fixture_error") not in {None, "mcp", "llm"}:
        raise ValueError("invalid fixture execution error")
    ids = set()
    for check in case.get("checks", []):
        if (
            not check.get("id")
            or check["id"] in ids
            or CHECK_DIMENSIONS.get(check.get("kind")) != check.get("dimension")
        ):
            raise ValueError("invalid partial check kind/dimension/ID")
        ids.add(check["id"])
        if check["kind"] == "manual" and not check.get("rubric"):
            raise ValueError("partial subjective check requires rubric")
        if (
            check["kind"] in {"manual", "revision_requirements"}
            and expected["outcome"] != "succeeded"
        ):
            raise ValueError("rejections must not count as successful modifications")
    if not ids:
        raise ValueError("partial checks required")


class RevisionFixtureMcp:
    def __init__(self, case, faults):
        self.case, self.faults, self.calls = case, faults, 0

    @asynccontextmanager
    async def open_session(self):
        yield None if self.case["mcp"] == "unavailable" else self

    async def list_tools(self):
        return [
            {
                "type": "function",
                "function": {
                    "name": "maps_text_search",
                    "description": "查询固定合成地点分类",
                    "parameters": {
                        "type": "object",
                        "properties": {"keywords": {"type": "string"}},
                    },
                },
            }
        ]

    async def call_tool(self, name, arguments):
        self.calls += 1
        if self.case.get("fixture_error") == "mcp":
            self.faults.append("mcp")
            raise RuntimeError("fixture execution error")
        return (
            ""
            if self.case["mcp"] == "empty"
            else json.dumps(self.case["tool_result"], ensure_ascii=False)
        )


async def run_revision_case(case, *, mode="contract"):
    if mode != "contract":
        raise ValueError("partial revision cases currently support contract mode only")
    validate_revision_case(case)
    trip = trip_from_snapshot(case["baseline"])
    before = snapshot_trip(trip)
    output = {
        "before": before,
        "after": deepcopy(before),
        "turns": case["turns"],
        "outcome": None,
        "scope": None,
        "replacements": {},
        "diff": {"changes": [], "derived_changes": []},
        "generation_requests": 0,
        "mcp_calls": 0,
        "indoor_evidence": {},
    }
    resolution = resolve_revision(trip, case["turns"][0]["text"])
    if resolution.mode != "partial":
        output.update(
            outcome=resolution.mode,
            clarification=resolution.clarification,
            source_after=snapshot_trip(trip),
        )
        return output
    scope = resolution.scope
    assert scope is not None
    output["scope"] = scope.to_dict()
    faults, response_index = [], 0
    mcp = RevisionFixtureMcp(case, faults)

    async def chat(messages, **kwargs):
        nonlocal response_index
        output["generation_requests"] += 1
        if case.get("fixture_error") == "llm":
            faults.append("llm")
            raise RuntimeError("fixture execution error")
        if kwargs.get("tools") and mcp.calls == 0:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "fixed_place_query",
                        "type": "function",
                        "function": {
                            "name": "maps_text_search",
                            "arguments": '{"keywords":"合成室内场馆"}',
                        },
                    }
                ],
            }
        else:
            responses = case["candidate_responses"]
            response = responses[min(response_index, len(responses) - 1)]
            response_index += 1
            message = {"role": "assistant", "content": json.dumps(response, ensure_ascii=False)}
        return ModelResponse(choices=[{"message": message}])

    with (
        patch.object(revision_planner.client, "llm_chat", chat),
        patch.object(revision_planner, "amap_bridge", mcp),
    ):
        try:
            planned = await revision_planner.generate_revision(trip, {"scope": scope.to_dict()})
            assert planned is not None
            # Revalidate candidates against the frozen baseline as publication does.
            merged = merge_revision(
                trip, scope, planned.candidates, indoor_evidence=planned.indoor_evidence
            )
            output.update(
                outcome="no_change" if merged.no_change else "succeeded",
                after=snapshot_trip(merged.trip),
                replacements=merged.replacements,
                indoor_evidence=planned.indoor_evidence,
            )
            output["diff"] = diff_snapshots(before, output["after"], merged.replacements)
        except RevisionValidationError:
            output["outcome"] = "rejected"
        except Exception:  # noqa: BLE001 — keep evaluator failure out of quality/rejection counts.
            output["error"] = "evaluation_error"
    if faults:
        output["error"] = "fixture_execution_error"
    output.update(mcp_calls=mcp.calls, source_after=snapshot_trip(trip))
    return output


def _items(snapshot):
    return {i["id"]: (d, i) for d in snapshot["days"] for i in d["items"]}


def _content(item, *, ignore_order=True):
    return {k: v for k, v in item.items() if not ignore_order or k != "order"}


def _preserved(case, output):
    before, after = case["baseline"], output["after"]
    if output.get("before") != before or output.get("source_after") != before:
        return False
    if {k: v for k, v in before.items() if k not in {"days", "updated_at"}} != {
        k: v for k, v in after.items() if k not in {"days", "updated_at"}
    }:
        return False
    new_days = {d["id"]: d for d in after["days"]}
    if set(new_days) != {d["id"] for d in before["days"]}:
        return False
    target_day, targets = case["expected"]["day_id"], set(case["expected"]["target_item_ids"])
    new_items = _items(after)
    for day in before["days"]:
        new_day = new_days[day["id"]]
        if day["id"] != target_day and day != new_day:
            return False
        if {k: v for k, v in day.items() if k not in {"items", "cover_image"}} != {
            k: v for k, v in new_day.items() if k not in {"items", "cover_image"}
        }:
            return False
        for item in day["items"]:
            if item["id"] in targets:
                continue
            found = new_items.get(item["id"])
            if found is None or found[0]["id"] != day["id"] or _content(item) != _content(found[1]):
                return False
    return True


def _derived_valid(case, output):
    before, after = case["baseline"], output["after"]
    if output["outcome"] != "succeeded":
        return before == after
    targets = set(case["expected"]["target_item_ids"])
    target_day = case["expected"]["day_id"]
    for old, new in zip(before["days"], after["days"]):
        if old["id"] != new["id"]:
            return False
        if old["id"] != target_day:
            if old != new:
                return False
            continue
        old_retained = [i["id"] for i in old["items"] if i["id"] not in targets]
        new_retained = [i["id"] for i in new["items"] if i["id"] in old_retained]
        if old_retained != new_retained or new["cover_image"] is not None:
            return False
        if [i["order"] for i in new["items"]] != list(range(len(new["items"]))):
            return False
    return before["updated_at"] != after["updated_at"]


def _requirements(case, output):
    if output["outcome"] != "succeeded" or not output.get("scope"):
        return False
    expected = case["expected"]
    if set(output["scope"]["target_item_ids"]) != set(expected["target_item_ids"]):
        return False
    protected = set(_items(case["baseline"])) - set(expected["target_item_ids"])
    day = next(d for d in output["after"]["days"] if d["id"] == expected["day_id"])
    changed = [i for i in day["items"] if i["id"] not in protected]
    if sorted(i["name"] for i in changed) != sorted(expected["names"]):
        return False
    # Check the observed venue categories independently of planner self-report.
    if output["scope"]["indoor_required"]:
        pois = {p["name"]: p for p in case["tool_result"].get("pois", [])}
        indoor = {"博物馆", "美术馆", "图书馆", "科技馆", "水族馆"}
        for item in changed:
            poi = pois.get((item.get("location") or {}).get("name"), {})
            categories = set(poi.get("type", "").split(";"))
            if not categories & indoor or categories - indoor - {"科教文化服务"}:
                return False
    for item in changed:
        if output["scope"]["hotel_replacement"]:
            continue
        if not item.get("start_time") or not item.get("end_time"):
            return False
        start, end = time.fromisoformat(item["start_time"]), time.fromisoformat(item["end_time"])
        if start >= end:
            return False
        if output["scope"]["period"] == "afternoon" and not time(12) <= start < end <= time(18):
            return False
    return True


def _diff_valid(output):
    before, after = output["before"], output["after"]
    old, new = _items(before), _items(after)
    removed, added = set(old) - set(new), set(new) - set(old)
    modified = {id for id in set(old) & set(new) if _content(old[id][1]) != _content(new[id][1])}
    seen_removed, seen_added, seen_modified = set(), set(), set()
    for change in output["diff"]["changes"]:
        kind, prev, following = change["kind"], change.get("before"), change.get("after")
        if kind not in {"added", "removed", "replaced", "modified"}:
            return False
        if prev is not None and (prev.get("id") not in old or prev != old[prev["id"]][1]):
            return False
        if following is not None and (
            following.get("id") not in new or following != new[following["id"]][1]
        ):
            return False
        if kind in {"removed", "replaced"}:
            if not prev or prev["id"] not in removed or prev["id"] in seen_removed:
                return False
            seen_removed.add(prev["id"])
        if kind in {"added", "replaced"}:
            if not following or following["id"] not in added or following["id"] in seen_added:
                return False
            seen_added.add(following["id"])
        if kind == "replaced" and (
            prev is None
            or following is None
            or output["replacements"].get(prev["id"]) != following["id"]
        ):
            return False
        if kind == "modified":
            if (
                not prev
                or not following
                or prev["id"] != following["id"]
                or prev["id"] not in modified
            ):
                return False
            seen_modified.add(prev["id"])
        expected_fields = {
            k
            for k in set(prev or {}) | set(following or {})
            if k not in {"id", "order"} and (prev or {}).get(k) != (following or {}).get(k)
        }
        if set(change["changed_fields"]) != expected_fields:
            return False
    if (removed, added, modified) != (seen_removed, seen_added, seen_modified):
        return False
    derived = []
    if before["updated_at"] != after["updated_at"]:
        derived.append(
            {"field": "updated_at", "before": before["updated_at"], "after": after["updated_at"]}
        )
    for old_day, new_day in zip(before["days"], after["days"]):
        if old_day["cover_image"] != new_day["cover_image"]:
            derived.append(
                {
                    "field": "cover_image",
                    "day_id": old_day["id"],
                    "before": old_day["cover_image"],
                    "after": new_day["cover_image"],
                }
            )
    for id in set(old) & set(new):
        if old[id][1]["order"] != new[id][1]["order"]:
            derived.append(
                {
                    "field": "order",
                    "day_id": new[id][0]["id"],
                    "item_id": id,
                    "before": old[id][1]["order"],
                    "after": new[id][1]["order"],
                }
            )
    def canonical(values):
        return sorted(json.dumps(v, sort_keys=True) for v in values)

    return canonical(derived) == canonical(output["diff"]["derived_changes"])


def score_revision_case(case, output):
    scores = []
    predicates = {
        "revision_outcome": lambda: output.get("outcome") == case["expected"]["outcome"],
        "revision_preservation": lambda: _preserved(case, output),
        "revision_derived": lambda: _derived_valid(case, output),
        "revision_requirements": lambda: _requirements(case, output),
        "revision_diff": lambda: _diff_valid(output),
    }
    for check in case["checks"]:
        score = {"id": check["id"], "dimension": check["dimension"]}
        if output.get("error"):
            status, reason = "execution_error", output["error"]
        elif check["kind"] == "manual":
            status, reason = "needs_review", check["rubric"]
        else:
            try:
                passed = predicates[check["kind"]]()
            except KeyError, TypeError, ValueError, StopIteration:
                passed = False
            status = "pass" if passed else "fail"
            reason = {
                "observed_outcome": output.get("outcome"),
                "expected_outcome": case["expected"]["outcome"],
                "predicate": check["kind"],
            }
        scores.append({**score, "status": status, "reason": reason})
    return scores
