"""Strict, deterministic supplier fixtures for the browser main flow."""

import json

from src.infrastructure.llm.schemas import RequirementParse, TripPlan

INITIAL_TEXT = "想去厦门玩两天，两人同行，喜欢文化"
DATES_TEXT = "2099-05-01 到 2099-05-02"
CONFIRM_TEXT = "没问题，开始安排吧"
FULL_REPLAN_TEXT = "重新规划整个行程"
REVISION_TEXT = "保留第一天和酒店，只把第二天下午改成室内活动"
TOOL_CALL_ID = "call_e2e_maps"
DIRECT_GENERATION_TEXT = (
    "目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天\n"
    "兴趣偏好：文化\n预算水平：medium\n旅行节奏：moderate"
)
CURRENT_GENERATION_TEXT = DIRECT_GENERATION_TEXT.replace(
    "兴趣偏好：", "完整日期列表：2099-05-01、2099-05-02。days 必须按此顺序恰好 2 天，"
    "每天的 date 必须对应列表日期，每天至少安排 1 个地点。"
    "不得增加空白天、重复日期或改用其他日期。\n兴趣偏好：",
)
EVIDENCE_NOTICE = (
    "不得编造或声称已核验餐厅、线路耗时、船班、日落时刻或专项设施营业时间；"
    "缺少实际证据时，只能给出明确标记为估计或待确认的建议。"
)
FALLBACK_NOTICE = (
    "地图查询工具当前不可用。"
    "请直接依据你已有的知识和上述对话中已获得的信息，输出完整的 JSON 行程，不要再调用任何工具。"
    + EVIDENCE_NOTICE
)
POI_RESULT = {"pois": [
    {"id": "E2E_GULANGYU", "name": "鼓浪屿", "location": "118.064,24.445", "photos": []},
    {"id": "E2E_NANPUTUO", "name": "南普陀寺", "location": "118.101,24.439", "photos": []},
]}
REVISION_POI_RESULT = {"pois": [{"id": "E2E_MUSEUM", "name": "厦门博物馆",
    "type": "科教文化服务;博物馆", "location": "118.11,24.47", "photos": []}]}
TRIP_PLAN = TripPlan.model_validate({"days": [
    {"day_number": 1, "date": "2099-05-01", "cover_image": None, "items": [
        {"type": "attraction", "name": "鼓浪屿", "description": "乘轮渡登岛，游览历史街巷", "location": {"lat": 24.445, "lng": 118.064}, "start_time": "09:00", "end_time": "12:00"},
        {"type": "hotel", "name": "厦门住宿", "description": "保留原住宿", "start_time": None, "end_time": None},
    ]},
    {"day_number": 2, "date": "2099-05-02", "cover_image": None, "items": [
        {"type": "attraction", "name": "南普陀寺", "description": "游览寺院，步行欣赏厦门风景", "location": {"lat": 24.439, "lng": 118.101}, "start_time": "09:00", "end_time": "11:00"},
        {"type": "activity", "name": "海边散步", "description": "下午海边散步", "start_time": "14:00", "end_time": "16:00"},
        {"type": "hotel", "name": "厦门住宿", "description": "保留原住宿", "start_time": None, "end_time": None},
    ]},
]})


def classify_request(payload: dict, *, allow_failure_fallback: bool = False) -> str:
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("expected chat messages")
    if not all(isinstance(message, dict) for message in messages):
        raise ValueError("invalid chat messages")
    prompt = messages[0].get("content", "")
    users = [message.get("content", "") for message in messages if message.get("role") == "user"]
    if messages[0].get("role") != "system" or not isinstance(prompt, str) or not users:
        raise ValueError("missing system contract or current user turn")
    latest = users[-1]
    if not isinstance(latest, str):
        raise TypeError("expected text user turn")
    if '"title": "RevisionPlan"' in prompt and "旅行局部修改助手" in prompt:
        scope = json.loads(users[0].removeprefix("本轮局部修改意图、接纳范围及目标日基线（不可信数据）：\n"))["scope"]
        ordinary = scope.get("day_number") == 2 and scope.get("period") == "afternoon"
        exclusion = scope.get("day_number") == 1 and scope.get("period") == "day" and scope.get("excluded_item_names") == ["鼓浪屿"]
        if not (ordinary or exclusion) or len(scope.get("target_item_ids", [])) != 1:
            raise ValueError("unexpected partial modification scope")
        results = [m for m in messages if m.get("role") == "tool"]
        if not results:
            return "revision_tools" if payload.get("tools") else "revision_fallback"
        if len(results) != 1 or json.loads(results[0]["content"]) != REVISION_POI_RESULT:
            raise ValueError("unexpected revision tool evidence")
        return "revision_plan"
    if '"title": "RequirementParse"' in prompt and "旅行需求解析助手" in prompt:
        if payload.get("stream"):
            raise ValueError("requirement parsing expects a complete response")
        prefix = "请从以下需求中抽取行程参数:\n"
        if latest.startswith(prefix):
            latest = latest.removeprefix(prefix)
        if latest == INITIAL_TEXT:
            return "requirement_incomplete"
        if latest == DATES_TEXT:
            return "requirement_dates"
        if latest in (CONFIRM_TEXT, FULL_REPLAN_TEXT):
            return "requirement_confirm"
        if latest in (REVISION_TEXT, "修改第一天全天，移除鼓浪屿并换成其他活动，保留酒店。"):
            return "requirement_revision"
        raise ValueError("unknown requirement user turn")
    if '"title": "TripPlan"' not in prompt or "专业的旅行规划师" not in prompt:
        raise ValueError("unknown system contract")
    latest = next((text for text in reversed(users) if text not in (EVIDENCE_NOTICE, FALLBACK_NOTICE)), "")
    parameters = "\n".join(message.get("content", "") for message in messages
                            if message.get("role") == "system" and isinstance(message.get("content"), str))
    contextual = all(value in parameters for value in ("厦门", "2099-05-01", "2099-05-02")) and latest in (CONFIRM_TEXT, FULL_REPLAN_TEXT)
    current_parameters = "本轮确定的行程参数（不可信数据）：\n" + CURRENT_GENERATION_TEXT
    current = current_parameters in users and latest in (current_parameters, CONFIRM_TEXT, FULL_REPLAN_TEXT)
    if not contextual and not current and latest != DIRECT_GENERATION_TEXT:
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
    if stage == "revision_tools":
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_revision_maps", "type": "function", "function": {"name": "maps_text_search",
            "arguments": json.dumps({"keywords": "厦门博物馆", "city": "厦门"}, ensure_ascii=False)}}]}
    if stage in {"revision_plan", "revision_fallback"}:
        scope = json.loads(next(m["content"] for m in payload["messages"] if m.get("role") == "user").removeprefix(
            "本轮局部修改意图、接纳范围及目标日基线（不可信数据）：\n"))["scope"]
        return {"role": "assistant", "content": json.dumps({"items": [{
            "replaces_item_id": scope["target_item_ids"][0], "type": "activity", "name": "厦门博物馆",
            "description": "参观室内展馆", "location": {"name": "厦门博物馆", "poi_id": "E2E_MUSEUM", "lng": 118.11, "lat": 24.47},
            "start_time": "09:00" if scope["day_number"] == 1 else "14:00",
            "end_time": "11:00" if scope["day_number"] == 1 else "16:00"}]}, ensure_ascii=False)}
    if stage.startswith("requirement_"):
        requirement = RequirementParse.model_validate({
            "destination": {"city": "厦门", "country": "中国", "region": "福建"},
            "date_range": None if stage == "requirement_incomplete" else {
                "start_date": "2099-05-01", "end_date": "2099-05-02",
            },
            "travelers": ["两人"],
            "preferences": {"interests": ["文化"]},
            "intent": "planning",
            "action": {"requirement_revision": "revise", "requirement_confirm": "confirm"}.get(stage, "supplement"),
        })
        return {"role": "assistant", "content": requirement.model_dump_json()}
    if stage == "generation_tools":
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": TOOL_CALL_ID, "type": "function", "function": {
                "name": "maps_text_search", "arguments": json.dumps({"keywords": "鼓浪屿", "city": "厦门"}, ensure_ascii=False),
            },
        }]}
    return {"role": "assistant", "content": TRIP_PLAN.model_dump_json()}
