"""Observable predicates, explicit manual review, and honest denominators."""

from collections import Counter
from datetime import date, timedelta

STATUSES = ("pass", "fail", "needs_review", "execution_error", "not_exercised")


def field(value, path):
    for key in path.split("."):
        if isinstance(value, list):
            value = value[int(key)]
        else:
            value = value.get(key) if isinstance(value, dict) else None
    return value


def score_case(case: dict, output: dict) -> list[dict]:
    if case.get("case_type") == "partial":
        from evals.planning.revisions import score_revision_case
        return score_revision_case(case, output)
    scores = []
    for check in case["checks"]:
        kind = check["kind"]
        result = {"id": check["id"], "dimension": check["dimension"]}
        available = (
            (
                kind in {"turn_field", "reply_contains"}
                and check["turn"] < len(output.get("turns", []))
            )
            or (kind == "context_field" and bool(output.get("context")))
            or (
                kind == "generation_count"
                and len(output.get("turns", [])) == len(case.get("turns", []))
            )
            or (kind == "mcp_called" and output.get("mcp_calls", 0) > 0)
        )
        if output.get("error") and not available:
            status, reason = "execution_error", output["error"]
        elif kind == "mcp_called" and not output.get("mcp_calls", 0):
            status, reason = "not_exercised", "actual MCP calls: 0"
        elif output.get("quality_error") and not available:
            status, reason = "fail", output["quality_error"]
        elif kind == "manual":
            status, reason = "needs_review", check["rubric"]
        elif kind == "mcp_called":
            status = "pass" if output.get("mcp_calls", 0) else "not_exercised"
            reason = f"actual MCP calls: {output.get('mcp_calls', 0)}"
        else:
            if kind == "turn_field":
                actual = field(output["turns"][check["turn"]], check["path"])
                passed = actual == check["value"]
            elif kind == "context_field":
                actual = field(output.get("context", {}), check["path"])
                passed = actual == check["value"]
            elif kind == "reply_contains":
                actual = output["turns"][check["turn"]]["reply"]
                passed = all(part in actual for part in check["value"])
            elif kind == "generation_count":
                actual = output["generation_count"]
                passed = actual == check["value"]
            elif kind == "plan_valid":
                plan = output.get("plan") or {}
                days = plan.get("days", [])
                actual = {"days": len(days)}
                expected = (
                    date.fromisoformat(case["dates"][1]) - date.fromisoformat(case["dates"][0])
                ).days + 1
                start = date.fromisoformat(case["dates"][0])
                passed = len(days) == expected and all(
                    d.get("items")
                    and all(i.get("name", "").strip() for i in d["items"])
                    and d.get("day_number") == n + 1
                    and d.get("date") == (start + timedelta(days=n)).isoformat()
                    for n, d in enumerate(days)
                )
            else:
                days = (output.get("plan") or {}).get("days", [])
                items = [
                    item
                    for day in days
                    for item in day["items"]
                    if ("day" not in check or day["day_number"] == check["day"])
                    and ("type" not in check or item["type"] == check["type"])
                ]
                actual = [i["name"] for i in items]
                found = [any(name in item for item in actual) for name in check["value"]]
                passed = all(found) if kind == "names_include" else not any(found)
            status = "pass" if passed else "fail"
            reason = {"actual": actual, "expected": check.get("value", "valid plan")}
        scores.append({**result, "status": status, "reason": reason})
    return scores


def summarize(scores: list[dict]) -> dict:
    dimensions = sorted({s["dimension"] for s in scores})
    result = {}
    for dimension in dimensions:
        counts = Counter(s["status"] for s in scores if s["dimension"] == dimension)
        judged = counts["pass"] + counts["fail"]
        total = sum(counts.values())
        result[dimension] = {
            **{s: counts[s] for s in STATUSES},
            "pass_rate": counts["pass"] / judged if judged else None,
            "coverage": judged / total if total else 0,
        }
    return result
