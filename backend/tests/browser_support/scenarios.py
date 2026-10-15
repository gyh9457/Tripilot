"""Strict, deterministic supplier fixtures for the browser main flow."""

import json

from src.infrastructure.llm.schemas import RequirementParse, TripPlan

INITIAL_TEXT = "想去厦门玩两天，两人同行，喜欢文化"
DATES_TEXT = "2099-05-01 到 2099-05-02"
CONFIRM_TEXT = "没问题，开始安排吧"
TOOL_CALL_ID = "call_e2e_maps"
DIRECT_GENERATION_TEXT = (
    "目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天\n"
    "兴趣偏好：文化\n预算水平：medium\n旅行节奏：moderate"
)
POI_RESULT = {"pois": [
    {"id": "E2E_GULANGYU", "name": "鼓浪屿", "location": "118.064,24.445", "photos": []},
    {"id": "E2E_NANPUTUO", "name": "南普陀寺", "location": "118.101,24.439", "photos": []},
]}
TRIP_PLAN = TripPlan.model_validate({"days": [
    {"day_number": 1, "date": "2099-05-01", "cover_image": None, "items": [
        {"type": "attraction", "name": "鼓浪屿", "description": "乘轮渡登岛，游览历史街巷", "location": {"lat": 24.445, "lng": 118.064}, "start_time": "09:00", "end_time": "12:00"},
    ]},
    {"day_number": 2, "date": "2099-05-02", "cover_image": None, "items": [
        {"type": "attraction", "name": "南普陀寺", "description": "游览寺院，步行欣赏厦门风景", "location": {"lat": 24.439, "lng": 118.101}, "start_time": "09:00", "end_time": "11:00"},
    ]},
]})


def classify_request(payload: dict, *, allow_failure_fallback: bool = False) -> str:
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages or payload.get("stream"):
        raise ValueError("expected non-streaming chat messages")
    if not all(isinstance(message, dict) for message in messages):
        raise ValueError("invalid chat messages")
    prompt = messages[0].get("content", "")
    users = [message.get("content", "") for message in messages if message.get("role") == "user"]
    if messages[0].get("role") != "system" or not isinstance(prompt, str) or not users:
        raise ValueError("missing system contract or current user turn")
    latest = users[-1]
    if not isinstance(latest, str):
        raise TypeError("expected text user turn")
    if '"title": "RequirementParse"' in prompt and "旅行需求解析助手" in prompt:
        prefix = "请从以下需求中抽取行程参数:\n"
        if latest.startswith(prefix):
            latest = latest.removeprefix(prefix)
        if latest == INITIAL_TEXT:
            return "requirement_incomplete"
        if latest == DATES_TEXT:
            return "requirement_dates"
        if latest == CONFIRM_TEXT:
            return "requirement_confirm"
        raise ValueError("unknown requirement user turn")
    if '"title": "TripPlan"' not in prompt or "专业的旅行规划师" not in prompt:
        raise ValueError("unknown system contract")
    parameters = "\n".join(message.get("content", "") for message in messages
                            if message.get("role") == "system" and isinstance(message.get("content"), str))
    contextual = all(value in parameters for value in ("厦门", "2099-05-01", "2099-05-02")) and latest == CONFIRM_TEXT
    if not contextual and latest != DIRECT_GENERATION_TEXT:
        raise ValueError("unexpected generation parameters")
    tools = payload.get("tools", [])
    if allow_failure_fallback and tools == [] and not any(
        message.get("role") == "tool" or message.get("tool_calls") for message in messages
    ):
        return "generation_fallback"
    if not isinstance(tools, list) or not any(
        isinstance(tool, dict) and isinstance(tool.get("function"), dict)
        and tool["function"].get("name") == "maps_text_search" for tool in tools
    ):
        raise ValueError("generation requires the real maps tool schema")
    tool_results = [message for message in messages if message.get("role") == "tool"]
    if not tool_results:
        if any(message.get("tool_calls") for message in messages):
            raise ValueError("missing maps tool result")
        return "generation_tools"
    if len(tool_results) != 1 or tool_results[0].get("tool_call_id") != TOOL_CALL_ID:
        raise ValueError("unexpected maps tool result correlation")
    try:
        result = json.loads(tool_results[0].get("content", ""))
    except (ValueError, TypeError):
        raise ValueError("missing or invalid maps tool result") from None
    if result != POI_RESULT:
        raise ValueError("maps tool result differs from the scenario")
    return "generation_plan"


def response_message(payload: dict, *, allow_failure_fallback: bool = False) -> dict:
    stage = classify_request(payload, allow_failure_fallback=allow_failure_fallback)
    if stage.startswith("requirement_"):
        requirement = RequirementParse.model_validate({
            "destination": {"city": "厦门", "country": "中国", "region": "福建"},
            "date_range": None if stage == "requirement_incomplete" else {
                "start_date": "2099-05-01", "end_date": "2099-05-02",
            },
            "travelers": ["两人"],
            "preferences": {"interests": ["文化"]},
            "intent": "planning",
            "action": "confirm" if stage == "requirement_confirm" else "supplement",
        })
        return {"role": "assistant", "content": requirement.model_dump_json()}
    if stage == "generation_tools":
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": TOOL_CALL_ID, "type": "function", "function": {
                "name": "maps_text_search", "arguments": json.dumps({"keywords": "鼓浪屿", "city": "厦门"}, ensure_ascii=False),
            },
        }]}
    return {"role": "assistant", "content": TRIP_PLAN.model_dump_json()}
