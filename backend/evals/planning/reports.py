"""Reviewable, redacted reports; baseline freezing and condition-aware comparisons."""

import json
import re
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.planning.scoring import summarize
from evals.prompt_tracking import compare_tracking, markdown_tracking
from src.domain.services.text_redaction import redact_sensitive


def _summary(report):
    report["summary"] = summarize([s for c in report["cases"] for s in c["scores"]])
    return report


def apply_reviews(report: dict, reviews: list[dict]) -> dict:
    result = deepcopy(report)
    seen = set()
    for review in reviews:
        key = (review["case_id"], review["check_id"])
        if key in seen or review["status"] not in {"pass", "fail"} or not review["reason"].strip():
            raise ValueError("invalid or duplicate review")
        seen.add(key)
        case = next((c for c in result["cases"] if c["id"] == key[0]), None)
        score = next((s for s in case["scores"] if s["id"] == key[1]), None) if case else None
        if not score or score["status"] != "needs_review":
            raise ValueError("review target must be a pending manual check")
        score["status"] = review["status"]
        score["review"] = {"reason": review["reason"], "reviewed_at": datetime.now(UTC).isoformat()}
    return _summary(result)


def freeze_baseline(report: dict) -> dict:
    if report["metadata"]["mode"] != "model":
        raise ValueError("baseline requires model mode")
    if not report["metadata"].get("completed_at") or report["metadata"].get("case_ids") != [
        c["id"] for c in report["cases"]
    ]:
        raise ValueError("baseline requires a complete run")
    statuses = {s["status"] for c in report["cases"] for s in c["scores"]}
    if statuses & {"needs_review", "execution_error", "not_exercised"}:
        raise ValueError("baseline requires completed execution and review of all checks")
    if not report["cases"]:
        raise ValueError("empty baseline")
    result = _summary(deepcopy(report))
    result["baseline_frozen_at"] = datetime.now(UTC).isoformat()
    return result


def compare(current: dict, baseline: dict) -> dict:
    fields = ("case_version", "scoring_version", "case_digest", "case_ids", "mode", "model", "mcp")
    differences = {
        f: {"current": current["metadata"].get(f), "baseline": baseline["metadata"].get(f)}
        for f in fields
        if current["metadata"].get(f) != baseline["metadata"].get(f)
    }
    checks = lambda r: sorted((c["id"], s["id"]) for c in r["cases"] for s in c["scores"])
    current_checks, baseline_checks = checks(current), checks(baseline)
    if current_checks != baseline_checks:
        differences["result_checks"] = {"current": current_checks, "baseline": baseline_checks}
    complete = lambda r: (
        bool(r["metadata"].get("completed_at"))
        and (r["metadata"].get("case_ids") == [c["id"] for c in r["cases"]])
    )
    if not complete(current) or not complete(baseline):
        differences["execution_complete"] = {
            "current": complete(current),
            "baseline": complete(baseline),
        }
    old = {(c["id"], s["id"]): s["status"] for c in baseline["cases"] for s in c["scores"]}
    changes = [
        {
            "case_id": c["id"],
            "check_id": s["id"],
            "baseline": old[(c["id"], s["id"])],
            "current": s["status"],
        }
        for c in current["cases"]
        for s in c["scores"]
        if (c["id"], s["id"]) in old and old[(c["id"], s["id"])] != s["status"]
    ]
    return {
        "comparable": not differences,
        "prompt_difference": compare_tracking(current, baseline),
        "condition_differences": differences,
        "changes": changes,
        "current_summary": _summary(deepcopy(current))["summary"],
        "baseline_summary": _summary(deepcopy(baseline))["summary"],
    }


_SECRET_KEYS = {
    "apikey",
    "password",
    "token",
    "accesstoken",
    "refreshtoken",
    "secret",
    "authorization",
    "cookie",
}
_ASSIGNMENTS = re.compile(
    r"""(?i)\b(?:api[_-]?key|password|access[_-]?token|refresh[_-]?token|secret)\s*[:=]\s*["']?[^\s,;"']+"""
)
_API_KEYS = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")


def redact_values(value: Any) -> Any:
    if isinstance(value, str):
        return _API_KEYS.sub(
            "[REDACTED]", _ASSIGNMENTS.sub("[REDACTED]", redact_sensitive(value)[0])
        )
    if isinstance(value, list):
        return [redact_values(item) for item in value]
    if isinstance(value, dict):
        return {
            key: "[REDACTED]"
            if re.sub(r"[_-]", "", key.lower()) in _SECRET_KEYS
            else redact_values(item)
            for key, item in value.items()
        }
    return value


def write_report(report: dict, path: Path) -> None:
    safe = redact_values(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(safe, ensure_ascii=False, indent=2) + "\n")
    lines = [
        "# Planning Eval v1" if safe["metadata"].get("case_version", "planning-v1") == "planning-v1"
        else f"# Planning Eval — {safe['metadata']['case_version']}",
        "",
        f"Mode: {safe['metadata']['mode']}",
        "",
        "| Dimension | Pass | Fail | Review | Error | Not exercised | Pass rate | Coverage |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for dim, counts in safe["summary"].items():
        rate = counts["pass_rate"]
        lines.append(
            f"| {dim} | {counts['pass']} | {counts['fail']} | {counts['needs_review']} | "
            f"{counts['execution_error']} | {counts['not_exercised']} | "
            f"{rate if rate is not None else 'N/A'} | {counts['coverage']} |"
        )
    lines.extend(markdown_tracking(safe))
    for case in safe["cases"]:
        lines.extend(["", f"## {case['id']}", ""])
        lines.extend(f"- User: {turn['text']}" for turn in case["input"]["turns"])
        if case["input"].get("baseline"):
            lines.extend(
                [
                    "",
                    "Original plan:",
                    "```json",
                    json.dumps(case["input"]["baseline"], ensure_ascii=False, indent=2),
                    "```",
                ]
            )
        lines.extend(
            [
                "",
                "Actual output:",
                "```json",
                json.dumps(
                    {
                        **({key: case["output"].get(key) for key in (
                            "outcome", "scope", "after", "diff", "replacements", "indoor_evidence",
                            "generation_requests", "mcp_calls", "error",
                        )} if case["input"].get("case_type") == "partial" else {
                            "turns": case["output"].get("turns"),
                            "plan": case["output"].get("plan"),
                            "error": case["output"].get("error"),
                            "quality_error": case["output"].get("quality_error"),
                        }),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                "```",
                "",
            ]
        )
        for score in case["scores"]:
            lines.append(
                f"- {score['id']}: **{score['status']}** — "
                + json.dumps(score.get("review", score["reason"]), ensure_ascii=False)
            )
    path.with_suffix(".md").write_text("\n".join(lines) + "\n")
    reviews = [
        {"case_id": case["id"], "check_id": score["id"], "status": None, "reason": ""}
        for case in safe["cases"]
        for score in case["scores"]
        if score["status"] == "needs_review"
    ]
    review_path = path.with_suffix(".reviews.json")
    if reviews:
        review_path.write_text(json.dumps(reviews, ensure_ascii=False, indent=2) + "\n")
    else:
        review_path.unlink(missing_ok=True)
