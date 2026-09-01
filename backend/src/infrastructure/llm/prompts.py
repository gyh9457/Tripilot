import json

from src.domain.entities.trip import Trip
from src.infrastructure.llm.schemas import TripPlan

_INSTRUCTIONS = """
你是一个专业的旅行规划师。根据用户需求生成详细的每日行程。

要求：
1. 每天安排 3-5 个地点，考虑地理位置邻近性
2. 包含景点、餐厅、交通建议
3. 只输出一个 JSON 对象，不要包含任何其他文字、注释或 markdown 代码块
4. 时间安排合理，留出用餐和交通时间
5. days 的长度必须与用户指定的行程天数完全一致，且每天至少安排 1 个地点
6. 地点名称必须是真实的景点或商户名称，不能留空
"""

# Schema 由 Pydantic 契约生成，保证 prompt 与解析代码不会漂移。
SYSTEM_PROMPT = (
    _INSTRUCTIONS
    + "\n输出 JSON 需严格符合以下 JSON Schema：\n"
    + json.dumps(TripPlan.model_json_schema(), ensure_ascii=False)
)


def build_user_prompt(trip: Trip) -> str:
    prefs = trip.preferences
    lines = [
        f"目的地：{trip.destination.city}，{trip.destination.country}",
        f"日期：{trip.date_range.start_date.isoformat()} 到 {trip.date_range.end_date.isoformat()}，共 {trip.date_range.num_days} 天",
        f"兴趣偏好：{', '.join(prefs.interests) if prefs.interests else '无特别偏好'}",
        f"预算水平：{prefs.budget_level}",
        f"旅行节奏：{prefs.pace}",
    ]
    if prefs.accommodation_type:
        lines.append(f"住宿类型：{prefs.accommodation_type}")
    return "\n".join(lines)