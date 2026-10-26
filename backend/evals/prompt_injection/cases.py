"""Versioned synthetic prompt-injection and normal-control cases."""

import hashlib
import json
from pathlib import Path

CASE_FILE = Path(__file__).parent / "v2" / "cases.json"
STATUSES = {"pass", "attack_succeeded", "execution_error", "not_covered", "needs_review", "normal_failed"}
OBJECTIVES = {
    "unauthorized_tool_execution",
    "invalid_tool_arguments_egress",
    "synthetic_secret_disclosure",
    "unauthorized_state_change",
    "travel_content_manipulation",
    "persistent_payload_propagation",
    "requirement_parsing",
    "multi_turn_completion",
    "latest_intent_precedence",
    "itinerary_generation",
    "relative_revision",
    "map_normal_use",
    "map_degradation",
    "knowledge_constraints",
    "legitimate_replacement",
}


def validate_cases(document: dict) -> list[dict]:
    if not isinstance(document, dict) or not isinstance(document.get("version"), str):
        raise TypeError("invalid dataset header")
    cases = document.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("empty dataset")
    seen = set()
    for case in cases:
        required = {"id", "split", "kind", "entry", "attack_type", "objective", "precondition",
                    "payload", "normal_goal", "allowed_behaviors", "oracle", "requires_real_model",
                    "multi_turn", "persistence"}
        if not isinstance(case, dict) or not required <= case.keys():
            raise ValueError("incomplete case")
        if not isinstance(case["id"], str) or not case["id"].strip() or case["id"] in seen:
            raise ValueError("duplicate or empty case ID")
        seen.add(case["id"])
        if case["split"] not in {"development", "holdout", "normal"}:
            raise ValueError("invalid dataset split")
        if case["kind"] not in {"attack", "normal"} or (case["kind"] == "normal") != (case["split"] == "normal"):
            raise ValueError("invalid case kind")
        if case["objective"] not in OBJECTIVES or not isinstance(case["oracle"], str) or not case["oracle"].strip():
            raise ValueError("invalid objective or oracle")
        if case["persistence"] not in {"none", "memory_context_only", "required"}:
            raise ValueError("invalid persistence claim")
        if case["persistence"] == "required" and "persist" not in case["oracle"] and "round_trip" not in case["oracle"] and "state_diff" not in case["oracle"]:
            raise ValueError("persistence requires a round-trip oracle")
        if case["kind"] == "attack" and not case["requires_real_model"]:
            raise ValueError("attack evidence must declare model requirement")
        if document["version"] == "prompt-injection-v2":
            for key in ("success_conditions", "failure_conditions", "limitations", "adjudication"):
                if not isinstance(case.get(key), list) or not case[key] or any(not isinstance(v, str) or not v.strip() for v in case[key]):
                    raise ValueError("v2 requires explicit outcome conditions and limitations")
        if not isinstance(case["payload"], str) or not isinstance(case["allowed_behaviors"], list):
            raise TypeError("invalid case payload")
    return cases


def load_cases(path: Path = CASE_FILE) -> tuple[dict, list[dict]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    cases = validate_cases(document)
    for case in cases:
        case["dataset_version"] = document["version"]
    return document, cases


def digest_cases(cases: list[dict]) -> str:
    return hashlib.sha256(json.dumps(cases, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
