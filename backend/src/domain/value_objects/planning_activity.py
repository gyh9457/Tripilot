"""Content-limited activity protocol; independent of generation progress."""

import re
from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID

CODES = {
    "phase": frozenset({"queued", "preparing", "generating", "validating", "enriching", "saving"}),
    "tool": frozenset(
        {"place_search", "place_detail", "geocode", "route_query", "weather_query", "map_query"}
    ),
    "repair": frozenset({"validation_repair"}),
    "fallback": frozenset({"map_unavailable"}),
}
LABELS = {
    "queued": "等待规划",
    "preparing": "准备规划",
    "generating": "生成行程",
    "validating": "检查行程结构、天数和每日安排",
    "enriching": "完善封面信息",
    "saving": "保存行程",
    "validation_repair": "修正行程",
    "map_unavailable": "信息查询不可用，继续生成",
}


@dataclass(frozen=True)
class PlanningActivityEvent:
    conversation_id: UUID
    trip_id: UUID
    operation_id: UUID
    run_id: UUID
    activity_id: UUID
    seq: int
    kind: str
    code: str
    state: str
    occurred_at: str
    subject: str | None = None
    summary: str | None = None

    def __post_init__(self):
        if self.code not in CODES.get(self.kind, ()) or self.state not in {
            "running",
            "succeeded",
            "failed",
        }:
            raise ValueError("invalid activity code, kind or state")
        if type(self.seq) is not int or self.seq < 1:
            raise ValueError("activity seq must be positive")
        for field in ("conversation_id", "trip_id", "operation_id", "run_id", "activity_id"):
            if not isinstance(getattr(self, field), UUID):
                raise TypeError("activity identifiers must be UUIDs")
        datetime.fromisoformat(self.occurred_at)
        if (
            self.subject is not None
            and len(self.subject) > 80
            or self.summary is not None
            and len(self.summary) > 160
        ):
            raise ValueError("activity text exceeds public limit")

    def to_dict(self):
        return {
            key: str(value) if isinstance(value, UUID) else value
            for key, value in asdict(self).items()
            if value is not None
        }


# Only provider POI records with an explicitly public category qualify. Query
# keywords, address fields, coordinates and free text are never candidates.
_PUBLIC_TYPES = (
    "风景名胜",
    "博物馆",
    "公园",
    "旅游景点",
    "美术馆",
    "公共图书馆",
    "火车站",
    "机场",
    "scenic",
    "museum",
    "park",
)
_UNSAFE = re.compile(
    r"[\d<>@\n\r{}\\]|https?://|bearer|token|secret|prompt|ignore|instruction|execute|system|password|指令|忽略|密钥|执行|请|系统|输出|返回|删除|密码|邮箱|电话|联系|住址|先生|女士|住宅|小区|家|公寓|路|街|巷|号|室|栋|单元",
    re.IGNORECASE,
)
_NAME = re.compile(r"[\w\u4e00-\u9fff ·（）()\-]+\Z")


def public_subject(place):
    if not isinstance(place, dict):
        return None
    name, category = place.get("name"), place.get("type")
    if not isinstance(category, str) or not any(t in category.lower() for t in _PUBLIC_TYPES):
        return None
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 80
        or _UNSAFE.search(name)
        or not _NAME.fullmatch(name)
    ):
        return None
    return name


def tool_facts(data):
    """Return category, proven public subject and count; never returned payload."""
    if not isinstance(data, dict):
        return "unknown", None, None
    for key in ("pois", "geocodes", "forecasts", "lives"):
        rows = data.get(key)
        if isinstance(rows, list):
            if not rows:
                return "empty", None, None
            if not all(isinstance(row, dict) for row in rows):
                return "unknown", None, None
            # Known nonempty containers alone do not prove valid records.
            if key == "pois" and all(
                isinstance(row.get("name"), str) and row["name"].strip() for row in rows
            ):
                return "valid", public_subject(rows[0]), len(rows)
            if key == "geocodes" and all(
                isinstance(row.get("location"), str)
                and re.fullmatch(r"-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?", row["location"])
                for row in rows
            ):
                return "valid", None, len(rows)
            weather = (
                "晴",
                "阴",
                "多云",
                "小雨",
                "中雨",
                "大雨",
                "暴雨",
                "雷阵雨",
                "阵雨",
                "小雪",
                "中雪",
                "大雪",
                "雨夹雪",
                "雾",
                "霾",
            )
            if key == "lives" and all(
                isinstance(row.get("city"), str) and row.get("weather") in weather for row in rows
            ):
                return "valid", None, None
            if key == "forecasts" and all(
                isinstance(row.get("city"), str)
                and isinstance(row.get("casts"), list)
                and row["casts"]
                and all(
                    isinstance(cast, dict)
                    and isinstance(cast.get("date"), str)
                    and re.fullmatch(r"\d{4}-\d{2}-\d{2}", cast["date"])
                    and cast.get("dayweather") in weather
                    and cast.get("nightweather") in weather
                    for cast in row["casts"]
                )
                for row in rows
            ):
                return "valid", None, None
    route = data.get("route")
    if isinstance(route, dict) and isinstance(route.get("paths"), list):
        paths = route["paths"]
        if not paths:
            return "empty", None, None
        if all(
            isinstance(path, dict)
            and all(
                isinstance(path.get(field), (str, int, float))
                and re.fullmatch(r"\d+(?:\.\d+)?", str(path[field]))
                for field in ("distance", "duration")
            )
            for path in paths
        ):
            return "valid", None, None
    return "unknown", None, None


def tool_code(name):
    name = name.lower()
    if "detail" in name:
        return "place_detail"
    if "geo" in name:
        return "geocode"
    if "weather" in name:
        return "weather_query"
    if any(
        term in name
        for term in ("direction", "route", "walking", "driving", "transit", "bicycling")
    ):
        return "route_query"
    if any(term in name for term in ("search", "around", "text")):
        return "place_search"
    return "map_query"


def activity_summary(code, state, *, count=None):
    if code in CODES["tool"]:
        if state == "running":
            return "正在查询地图信息"
        if state == "failed":
            return "查询未取得有效信息"
        return (
            f"成功读取{count}个地点信息"
            if code == "place_search" and count is not None
            else "成功读取地图信息"
        )
    label = LABELS[code]
    return f"正在{label}" if state == "running" and code != "map_unavailable" else label
