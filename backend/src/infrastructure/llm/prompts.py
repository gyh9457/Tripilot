import json

from src.domain.entities.trip import Trip
from src.infrastructure.llm.schemas import RequirementParse, TripPlan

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


_REQUIREMENT_INSTRUCTIONS = """
你是一个旅行需求解析助手。把用户用自然语言描述的差旅需求,抽取为结构化的行程参数。

要求:
1. 只输出一个 JSON 对象,不要包含任何其他文字、注释或 markdown 代码块。
2. 目的地(destination)与国家(country)需一并给出;日期区间(date_range)需给出起止日期(YYYY-MM-DD)。
3. 行程类型/主题(如 亲子/商务/放松/蜜月)请并入 interests 列表,不要单独成字段。
4. intent 字段表示本次输入的意图类别,必须输出以下三值之一:
   - "planning": 用户希望规划/生成一段行程(只要意图是排行程,即便目的地、日期等信息不全也算 planning)。
   - "inquiry": 用户仅咨询旅行相关信息(如"上海有什么好玩的""东京几月去合适"),并未要求生成行程。
   - "off_topic": 与旅行规划无关的请求(如写代码、闲聊、"今天天气怎么样"这类与出行无关的提问)。
   优先依据用户是否希望"生成/规划行程"来区分 planning 与其余两类。
5. 尽量抽取以下高频信号:同行构成(travelers)、约束(constraints)、必去点(must_visit)。
6. 若某项必填信息(目的地、日期区间)用户未提供,对应字段输出 null,不得猜测填充默认值。
"""

REQUIREMENT_SYSTEM_PROMPT = (
    _REQUIREMENT_INSTRUCTIONS
    + "\n输出 JSON 需严格符合以下 JSON Schema：\n"
    + json.dumps(RequirementParse.model_json_schema(), ensure_ascii=False)
)


def build_requirement_user_prompt(text: str) -> str:
    return f"请从以下需求中抽取行程参数:\n{text}"