from src.domain.entities.trip import Trip

SYSTEM_PROMPT = """
你是一个专业的旅行规划师。根据用户需求生成详细的每日行程。

要求：
1. 每天安排 3-5 个地点，考虑地理位置邻近性
2. 包含景点、餐厅、交通建议
3. 只输出一个 JSON 对象，不要包含任何其他文字、注释或 markdown 代码块
4. 时间安排合理，留出用餐和交通时间

输出 JSON 格式（严格遵循）：
{
  "days": [
    {
      "day_number": 1,
      "date": "YYYY-MM-DD",
      "items": [
        {
          "type": "attraction | restaurant | hotel | transport | activity",
          "name": "地点名称",
          "description": "一句话简介",
          "location": {"lat": 0.0, "lng": 0.0},
          "start_time": "HH:MM",
          "end_time": "HH:MM"
        }
      ]
    }
  ]
}
"""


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