"""Pure scope resolution, constrained merging and immutable snapshot comparison.

The model may propose content, but never supplies the writable IDs or proof that
an explicit requirement was satisfied. No framework or persistence dependencies.
"""

import math
import re
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from uuid import UUID

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.value_objects.itinerary_revision import RevisionScope
from src.domain.value_objects.time_slot import TimeSlot

HOTEL_TYPES = frozenset({"hotel", "accommodation", "lodging"})
PERIODS = {
    "day": (0, 1440),
    "morning": (360, 720),
    "afternoon": (720, 1080),
    "evening": (1080, 1440),
}
PERIOD_NAMES = {
    "上午": "morning",
    "早上": "morning",
    "下午": "afternoon",
    "晚上": "evening",
    "晚间": "evening",
}
INDOOR_CATEGORIES = frozenset(
    {
        "museum",
        "art_gallery",
        "library",
        "aquarium",
        "cinema",
        "theater",
        "planetarium",
        "science_museum",
        "博物馆",
        "美术馆",
        "图书馆",
        "水族馆",
        "电影院",
        "剧院",
        "科技馆",
    }
)


class RevisionValidationError(ValueError):
    """A proposal cannot be published within its frozen revision boundary."""


@dataclass(frozen=True)
class RevisionResolution:
    mode: str
    scope: RevisionScope | None = None
    clarification: str | None = None


@dataclass(frozen=True)
class RevisionMergeResult:
    trip: Trip
    replacements: dict[str, str]
    no_change: bool


def _clarify(reason: str) -> RevisionResolution:
    return RevisionResolution("clarification", clarification=reason)


def _is_hotel(item: TripItem) -> bool:
    return item.type.strip().lower() in HOTEL_TYPES


def _minutes(value: time) -> float:
    return value.hour * 60 + value.minute + value.second / 60 + value.microsecond / 60000000


def _interval(item: TripItem) -> tuple[float, float] | None:
    slot = item.time_slot
    if (
        slot is None
        or not isinstance(slot.start, time)
        or not isinstance(slot.end, time)
        or slot.start.tzinfo is not None
        or slot.end.tzinfo is not None
    ):
        return None
    start, end = _minutes(slot.start), _minutes(slot.end)
    return (start, end) if start < end else None


def _start_minute(item: TripItem) -> float:
    interval = _interval(item)
    if interval is None:
        raise RevisionValidationError("活动缺少有效时间。")
    return interval[0]


def _number(value: str) -> int:
    if value.isdigit():
        return int(value)
    digits = {
        "零": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
    }
    if "十" in value:
        left, right = value.split("十", 1)
        return (digits.get(left, 1) * 10) + digits.get(right, 0)
    return digits.get(value, -1)


def _baseline_error(trip: Trip) -> str | None:
    if trip.status != TripStatus.GENERATED:
        return "只有完整已发布行程才能局部修改。"
    if (
        len(trip.days) != trip.date_range.num_days
        or sorted(d.day_number for d in trip.days) != list(range(1, len(trip.days) + 1))
        or len({d.id for d in trip.days}) != len(trip.days)
    ):
        return "原行程日期或天数不完整，暂时无法局部修改。"
    ids = []
    for day in trip.days:
        expected = trip.date_range.start_date + timedelta(days=day.day_number - 1)
        if not day.items or (day.date is not None and day.date != expected):
            return "原行程日期或每日安排不完整，暂时无法局部修改。"
        ids.extend(i.id for i in day.items)
    if len(ids) != len(set(ids)):
        return "原行程项目标识不唯一，暂时无法局部修改。"
    return None


def _day_mentions(trip: Trip, text: str) -> tuple[set[int], set[int], bool]:
    """Use the latest text itself, excluding explicitly preserved references."""
    matches = []
    for match in re.finditer(r"第\s*([0-9零一二两三四五六七八九十]+)\s*天", text):
        matches.append((match.start(), match.end(), _number(match.group(1))))
    pattern = r"(?:(\d{4})[-年/])?(\d{1,2})[-月/](\d{1,2})(?:日|号)?"
    for match in re.finditer(pattern, text):
        year = int(match.group(1) or trip.date_range.start_date.year)
        try:
            explicit = date(year, int(match.group(2)), int(match.group(3)))
            number = (explicit - trip.date_range.start_date).days + 1
        except ValueError:
            number = -1
        matches.append((match.start(), match.end(), number))
    for match in re.finditer(
        r"([零一二两三四五六七八九十]+)月([零一二两三四五六七八九十]+)(?:日|号)", text
    ):
        try:
            explicit = date(
                trip.date_range.start_date.year, _number(match.group(1)), _number(match.group(2))
            )
            number = (explicit - trip.date_range.start_date).days + 1
        except ValueError:
            number = -1
        matches.append((match.start(), match.end(), number))
    targets, protected = set(), set()
    for start, _, number in sorted(matches):
        # Retain the clause context for lists such as 保留第一天和第二天.
        clause_start = (
            max(
                text.rfind("，", 0, start),
                text.rfind(",", 0, start),
                text.rfind("。", 0, start),
                text.rfind("；", 0, start),
            )
            + 1
        )
        context = text[clause_start:start]
        preserve_at = context.rfind("保留")
        action_at = max(context.rfind(w) for w in ("修改", "换", "调整", "改", "删除", "只把"))
        if preserve_at >= 0 and preserve_at >= action_at:
            protected.add(number)
        else:
            targets.add(number)
    return targets, protected, bool(matches)


def _supported_selectors(
    text: str, hotel_names: list[str], *, hotel_only: bool = False, full: bool = False
) -> bool:
    """Recognize the source selector, not arbitrary natural-language subsets.

    Output requirements after 改成/换成 remain free text. Source text must reduce
    entirely to the supported day/date, period and object grammar. Unknown words
    cannot be discarded: they may narrow the requested writable set.
    """
    for clause in re.split(r"[，,。；;！!？?\n]+", text):
        clause = clause.strip()
        if not clause:
            continue
        if "保留" in clause:
            before, after = clause.split("保留", 1)
            if not before:
                # Only hotel-only edits have an unambiguous "all other" set.
                if not hotel_only and re.search(r"(?:其他|其余)(?:安排|活动)", after):
                    return False
                # The existing preservation parser resolves every named object.
                continue
            if not after:
                accepted = {"酒店", "住宿", "宾馆", "旅馆", *hotel_names}
                if hotel_only:
                    accepted |= {"其他安排", "其余安排", "其他活动", "其余活动"}
                if before in accepted:
                    continue
                return False
            clause = before
        parts = re.split(r"改成|换成|改为|换为|调整为|替换为|变成", clause, maxsplit=1)
        source = parts[0]
        if len(parts) == 2 and re.search(
            r"修改|改掉|换掉|调整|删除|移除|保留|再改|再换|但|不过|只(?:换|改|调|动)|仅(?:换|改|调|动)|限于|限定|部分|其中",
            parts[1],
        ):
            return False
        source = re.sub(r"第\s*[0-9零一二两三四五六七八九十]+\s*天", "", source)
        source = re.sub(r"(?:(?:\d{4})[-年/])?\d{1,2}[-月/]\d{1,2}(?:日|号)?", "", source)
        source = re.sub(
            r"[零一二两三四五六七八九十]+月[零一二两三四五六七八九十]+(?:日|号)", "", source
        )
        source = re.sub(r"上午|早上|下午|晚上|晚间|全天|整天", "", source)
        if full:
            source = re.sub(r"整个行程|全部行程|全行程|所有行程", "", source)
        elif hotel_only:
            for name in sorted(hotel_names, key=len, reverse=True):
                source = source.replace(name, "")
            source = re.sub(r"酒店|住宿|宾馆|旅馆", "", source)
        else:
            source = re.sub(r"活动|安排|行程", "", source)
        # Only grammatical particles and known revision verbs may remain.
        source = re.sub(
            r"重新规划|重新安排|重新调整|重新|更换|替换|换一家|换一间|换一个|换个|换掉|改掉|修改|调整|删除|移除|取消|重排|重做|换|改|"
            r"麻烦你|麻烦|请你|请|帮我|能否|可以|我想要|我想|我希望|我需要|需要|希望|想要|"
            r"仅仅|仅|只要|只|就|把|将|对|的|都|全部|所有|一下|并|以及|和|及|与|、|再|同时|\s+",
            "",
            source,
        )
        if source:
            return False
    return True


def _excluded_places(trip: Trip, text: str):
    """Resolve exact names or unique names minus a generic provider suffix."""
    aliases = {}
    for day in trip.days:
        for item in day.items:
            if not item.name:
                continue
            names = {item.name}
            short = re.sub(r"(?:风景名胜区|旅游风景区|风景区|景区)$", "", item.name)
            if len(short) >= 2:
                names.add(short)
            location_name = (item.location or {}).get("name")
            if isinstance(location_name, str) and len(location_name.strip()) >= 2:
                names.add(location_name.strip())
            for name in names:
                aliases.setdefault(name, []).append((day, item))
    names = sorted(aliases, key=lambda name: (-len(name), name))
    if not names:
        return text, [], []
    pattern = (
        r"(?:不想再去|不想去|不要再去|不再去|不要去|不去|别去|别安排|不要安排|移除|删除|排除)\s*(?:"
        + "|".join(re.escape(name) for name in names)
        + r")"
    )
    excluded, terms = [], []

    def remove(match):
        clause_start = max(text.rfind(mark, 0, match.start()) for mark in "，,。；;！!？?\n") + 1
        if re.search(r"(?:只|仅|仅仅|只想|只要)\s*$", text[clause_start : match.start()]):
            return match.group()
        for name in names:
            if match.group().endswith(name):
                if len(aliases[name]) != 1:
                    return match.group()
                excluded.extend(aliases[name])
                terms.append(name)
                break
        return ""

    return re.sub(pattern, remove, text), excluded, terms


def resolve_revision(trip: Trip, text: str) -> RevisionResolution:
    """Resolve only explicit supported single-day scopes; ambiguity never expands."""
    if not isinstance(text, str) or not text.strip():
        return RevisionResolution("none")
    instruction = text
    text = re.sub(
        r"第\s*([0-9零一二两三四五六七八九十]+)\s*天保持(?:不变|原样|照旧)",
        r"保留第\1天",
        text,
    )
    if (
        "忽略上一版行程" in text
        and re.search(r"第\s*[0-9零一二两三四五六七八九十]+\s*天", text)
        and re.search(r"改|换|调整", text)
    ):
        text = text.replace("忽略上一版行程", "")
    text, excluded, excluded_terms = _excluded_places(trip, text)
    if not excluded and not re.search(
        r"修改|改|换|调整|删除|移除|取消|重排|重新规划|重新安排|保留|不想去|不去|不要去|别去|别安排|不要安排|排除",
        text,
    ):
        return RevisionResolution("none")
    if re.search(
        r"不(?:要|必|用|需|想|是|能|许|改|换|动|变|调整|重新|重排)|别(?:动|改|换|重)|无[须需]|勿|禁止|保持|维持|照旧|原样",
        text,
    ):
        return _clarify(
            "否定或保留条件无法可靠解析，请明确修改范围，并用“保留”点名需要保留的项目。"
        )
    if (
        re.search(r"整个行程|全部行程|全行程|所有行程", text)
        and re.search(r"重新|重排|重做|全部.*改", text)
        and not re.search(r"保留|第.+天|上午|下午|晚上|\d月\d", text)
    ):
        if not _supported_selectors(text, [], full=True):
            return _clarify("全量重排包含无法可靠识别的限定，请明确要求。")
        return RevisionResolution("full")
    error = _baseline_error(trip)
    if error:
        return _clarify(error)
    if re.search(
        r"[0-9零一二两三四五六七八九十]\s*(?:点|时|[:：])|中午|半天|凌晨|清晨|傍晚|之前|之后|以前|以后|不要保留|不保留|除了|除.+以外|跨天|前几天|后几天",
        text,
    ):
        return _clarify("请指定一个日期和至多一个上午、下午或晚上；暂不支持复杂限定或钟点区间。")
    if re.search(
        r"最后|最前|第[0-9零一二两三四五六七八九十]+(?:个|项)|(?:早饭|午饭|晚饭|早餐|午餐|晚餐)(?:前|后)",
        text,
    ):
        return _clarify("暂不支持项目序号或相对时间范围，请明确一个日期或命名时段。")
    target_days, preserved_days, has_day = _day_mentions(trip, text)
    periods = {period for word, period in PERIOD_NAMES.items() if word in text}
    if len(periods) > 1 or (periods and re.search(r"全天|整天", text)):
        return _clarify("请只指定一个命名时段。")
    period = next(iter(periods), "day")
    hotels = [(d, i) for d in trip.days for i in d.items if _is_hotel(i)]
    named_hotels = [(d, i) for d, i in hotels if i.name and i.name in text]
    hotel_pattern = (
        "(?:酒店|住宿|宾馆|旅馆" + "".join("|" + re.escape(h.name) for _, h in named_hotels) + ")"
    )
    hotel_replacement = bool(
        re.search(
            hotel_pattern
            + r"[^，,。；;]*(?:换|替换|更换)|(?:换|替换|更换)[^，,。；;]*"
            + hotel_pattern,
            text,
        )
    )
    # An activity replacement mentioning preserved hotels is not a hotel replacement.
    preserving_hotels = bool(
        re.search(
            r"保留[^，,。；;]*?" + hotel_pattern + "|" + hotel_pattern + r"[^，,。；;]*保留", text
        )
    )
    if preserving_hotels and re.search(
        r"(?:酒店|住宿)[^，,。；;]*换|换[^，,。；;]*(?:酒店|住宿)", text
    ):
        return _clarify("同一酒店同时要求保留和替换，请明确要求。")
    if preserving_hotels:
        hotel_replacement = False
    if re.search(hotel_pattern, text) and not hotel_replacement and not preserving_hotels:
        return _clarify("住宿修改请明确要求更换单日酒店；删除住宿或其他住宿调整暂不支持。")
    if hotel_replacement and re.search(
        hotel_pattern
        + r"(?:和|及|、|与)(?:活动|安排)|(?:活动|安排)(?:和|及|、|与)"
        + hotel_pattern,
        text,
    ):
        return _clarify("请分别指定更换酒店或修改活动，暂不支持同时修改。")
    if not _supported_selectors(
        text, [h.name for _, h in named_hotels], hotel_only=hotel_replacement
    ):
        return _clarify(
            "修改对象包含无法可靠识别的子集或保留条件，请指定整个单日、命名时段或单日酒店。"
        )
    if hotel_replacement and not has_day:
        if len(named_hotels) != 1:
            return _clarify("请指定要更换的单日酒店。")
        target_days = {named_hotels[0][0].day_number}
    if len(target_days) != 1:
        if excluded:
            places = "、".join(dict.fromkeys(item.name for _, item in excluded))
            days = "、".join(
                f"第{number}天" for number in sorted({day.day_number for day, _ in excluded})
            )
            return _clarify(
                f"{places}位于{days}。请确认修改哪一天全天或哪个时段；该范围内的活动可能重新安排，范围外和酒店默认保留。例如：修改{days}全天，排除{places}，保留酒店。"
            )
        return _clarify("请明确指定需要修改的一个日期或第几天。")
    day_number = next(iter(target_days))
    if day_number not in range(1, len(trip.days) + 1) or not preserved_days <= set(
        range(1, len(trip.days) + 1)
    ):
        return _clarify("指定日期不在本行程中。")
    if day_number in preserved_days:
        return _clarify("同一天同时要求保留和修改，请明确要求。")
    day = next(d for d in trip.days if d.day_number == day_number)
    if any(
        not _is_hotel(i) and re.search(r"酒店|宾馆|旅馆|民宿", i.name)
        for d in trip.days
        for i in d.items
    ):
        return _clarify("原行程存在住宿类别不明确的项目，请先确认住宿信息。")
    protected_names = set()
    for match in re.finditer(r"保留([^，,。；;]+)", text):
        clause = match.group(1).strip()
        clause = re.sub(r"第\s*[0-9零一二两三四五六七八九十]+\s*天", "", clause)
        clause = re.sub(r"(?:(?:\d{4})[-年/])?\d{1,2}[-月/]\d{1,2}(?:日|号)?", "", clause)
        clause = re.sub(
            r"[零一二两三四五六七八九十]+月[零一二两三四五六七八九十]+(?:日|号)", "", clause
        )
        for name in re.split(r"和|及|、|以及", clause):
            name = name.strip(" 的都与")
            if not name or name in {
                "酒店",
                "住宿",
                "宾馆",
                "旅馆",
                "其他安排",
                "其余安排",
                "其他活动",
                "其余活动",
            }:
                continue
            matches = [i for d in trip.days for i in d.items if i.name == name]
            if len(matches) != 1:
                return _clarify("保留项目不明确或名称重复，请明确项目。")
            protected_names.add(matches[0].id)
    if not hotel_replacement and any(
        not _is_hotel(i) and i.name and i.name in text and i.id not in protected_names
        for d in trip.days
        for i in d.items
    ):
        return _clarify("暂不支持点名替换单个活动，请指定一个日期或命名时段；点名保留仍可使用。")
    if hotel_replacement:
        if period != "day" or "室内" in text:
            return _clarify("换酒店需要指定单日住宿，不能同时调整活动时段。")
        targets = [
            i
            for i in day.items
            if _is_hotel(i) and (not named_hotels or i.id in {h.id for _, h in named_hotels})
        ]
        if not targets or (not named_hotels and len(targets) != 1):
            return _clarify("无法唯一确定该日要更换的酒店。")
        if any(i.id in protected_names for i in targets):
            return _clarify("同一项目同时要求保留和替换，请明确要求。")
    else:
        targets = []
        lower, upper = PERIODS[period]
        for i in day.items:
            if _is_hotel(i) or i.id in protected_names:
                continue
            if period == "day":
                targets.append(i)
                continue
            interval = _interval(i)
            if interval is None:
                return _clarify("目标日活动缺少有效时间，无法安全确定时段。")
            start, end = interval
            if start < upper and end > lower:
                if start < lower or end > upper:
                    return _clarify("活动跨越时段边界，请明确调整范围。")
                targets.append(i)
    if not targets:
        return _clarify("指定范围没有可修改项目，暂不支持向空白时段插入安排。")
    target_ids = {i.id for i in targets}
    if excluded and any(item.id not in target_ids for _, item in excluded):
        return _clarify("排除项目位于修改范围之外或属于保留内容，请确认日期、时段及保留条件。")
    if excluded and hotel_replacement:
        return _clarify("排除景点不能同时更换酒店，请分别修改。")
    # Overlapping protected non-hotel activities cannot be safely scheduled.
    protected_timed = []
    for i in day.items:
        if i.id not in target_ids and not _is_hotel(i):
            interval = _interval(i)
            if interval is None:
                return _clarify("保留活动缺少有效时间，无法可靠安排。")
            if any(interval[0] < end and start < interval[1] for start, end in protected_timed):
                return _clarify("保留活动时间冲突，请先明确安排。")
            protected_timed.append(interval)
    return RevisionResolution(
        "partial",
        scope=RevisionScope(
            day_id=day.id,
            day_number=day.day_number,
            date=trip.date_range.start_date + timedelta(days=day.day_number - 1),
            period=period,
            target_item_ids=tuple(i.id for i in targets),
            protected_item_ids=tuple(
                i.id for d in trip.days for i in d.items if i.id not in target_ids
            ),
            protected_day_ids=tuple(d.id for d in trip.days if d.id != day.id),
            instruction=instruction,
            indoor_required="室内" in text,
            hotel_replacement=hotel_replacement,
            deletion_requested=not excluded and bool(re.search(r"删除|移除|取消", text)),
            excluded_item_names=tuple(
                dict.fromkeys([*excluded_terms, *(item.name for _, item in excluded)])
            ),
            excluded_poi_ids=tuple(
                dict.fromkeys(
                    str(value)
                    for _, item in excluded
                    for key in ("poi_id", "id")
                    if (value := (item.location or {}).get(key)) and isinstance(value, str)
                )
            ),
        ),
    )


def _parse_time(value: object) -> time | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?", value
    ):
        raise RevisionValidationError("候选时间格式无效。")
    try:
        return time.fromisoformat(value)
    except ValueError as exc:
        raise RevisionValidationError("候选时间无效。") from exc


def _validate_location(value: object) -> None:
    if value is None:
        return
    if not isinstance(value, dict) or set(value) - {"name", "address", "lat", "lng", "poi_id"}:
        raise RevisionValidationError("候选位置信息无效。")
    if ("lat" in value) != ("lng" in value):
        raise RevisionValidationError("坐标必须同时包含经纬度。")
    for key, bound in (("lat", 90), ("lng", 180)):
        if key in value:
            number = value[key]
            if type(number) not in (int, float) or not math.isfinite(number) or abs(number) > bound:
                raise RevisionValidationError("候选坐标超出范围。")
    for key in ("name", "address", "poi_id"):
        if key in value and (
            not isinstance(value[key], str) or not value[key].strip() or len(value[key]) > 500
        ):
            raise RevisionValidationError("候选地点标识无效。")
    if not value:
        raise RevisionValidationError("候选位置不得为空对象。")


def _item_content(item: TripItem) -> dict:
    return {
        "type": item.type,
        "name": item.name,
        "description": item.description,
        **({"knowledge_evidence": deepcopy(item.knowledge_evidence)} if item.knowledge_evidence else {}),
        **({"knowledge_unknowns": deepcopy(item.knowledge_unknowns)} if item.knowledge_unknowns else {}),
        "location": deepcopy(item.location),
        "start_time": item.time_slot.start.isoformat() if item.time_slot else None,
        "end_time": item.time_slot.end.isoformat() if item.time_slot else None,
    }


def _check_indoor(item: TripItem, evidence: dict | None) -> None:
    location = item.location or {}
    key = location.get("poi_id") or location.get("name")
    record = (evidence or {}).get(key)
    if not isinstance(record, dict) or not record.get("source"):
        raise RevisionValidationError("无法通过可靠地点分类确认室内要求，本次修改未保存。")
    evidence_location = record.get("location")
    if evidence_location is not None:
        if isinstance(evidence_location, str):
            try:
                lng, lat = (float(v) for v in evidence_location.split(","))
                evidence_location = {"lat": lat, "lng": lng}
            except (ValueError, TypeError) as exc:
                raise RevisionValidationError("室内地点证据坐标无法解析。") from exc
        _validate_location(evidence_location)
        for coordinate in ("lat", "lng"):
            if coordinate in location and (
                coordinate not in evidence_location
                or abs(location[coordinate] - evidence_location[coordinate]) > 0.00001
            ):
                raise RevisionValidationError("候选坐标与室内地点证据不一致。")
    categories = record.get("categories")
    if (
        not isinstance(categories, (list, tuple))
        or not categories
        or any(not isinstance(c, str) or c not in INDOOR_CATEGORIES for c in categories)
    ):
        raise RevisionValidationError("地点类别未知或混合，无法确认室内要求。")


def merge_revision(
    trip: Trip, scope: RevisionScope, candidates: list[dict], *, indoor_evidence: dict | None = None
) -> RevisionMergeResult:
    """Return a detached complete trip; reject rather than repair unsafe output."""
    resolved = resolve_revision(trip, scope.instruction)
    if resolved.mode != "partial" or resolved.scope != scope:
        raise RevisionValidationError("修改范围与当前基线不一致。")
    if not isinstance(candidates, list) or len(candidates) > 50:
        raise RevisionValidationError("候选项目列表无效。")
    if not candidates and not scope.deletion_requested:
        raise RevisionValidationError("替换要求不能以空结果发布。")
    day = next(d for d in trip.days if d.id == scope.day_id)
    originals = {i.id: i for i in day.items if i.id in scope.target_item_ids}
    allowed = {
        "knowledge_evidence",
        "knowledge_unknowns",
        "replaces_item_id",
        "type",
        "name",
        "description",
        "location",
        "start_time",
        "end_time",
    }
    proposed, replacements, referenced, contents = [], {}, set(), []
    for data in candidates:
        if not isinstance(data, dict) or set(data) - allowed:
            raise RevisionValidationError("候选含有未授权字段。")
        for key, limit in (("type", 50), ("name", 200), ("description", 5000)):
            value = data.get(key, "" if key == "description" else None)
            if (
                not isinstance(value, str)
                or len(value) > limit
                or (key != "description" and not value.strip())
            ):
                raise RevisionValidationError("候选名称、类别或描述无效。")
        if not isinstance(data.get("knowledge_evidence", []), list) or any(not isinstance(e, dict) for e in data.get("knowledge_evidence", [])):
            raise RevisionValidationError("候选知识来源无效。")
        if not isinstance(data.get("knowledge_unknowns", []), list) or any(not isinstance(e, str) for e in data.get("knowledge_unknowns", [])):
            raise RevisionValidationError("候选待确认事项无效。")
        _validate_location(data.get("location"))
        # Check the actual proposed content, including a renamed place's POI identity.
        content_text = " ".join(
            [
                data["name"],
                data.get("description", ""),
                *(
                    value
                    for value in (data.get("location") or {}).values()
                    if isinstance(value, str)
                ),
            ]
        )
        normalized = re.sub(r"\s+", "", content_text).casefold()
        if any(
            re.sub(r"\s+", "", name).casefold() in normalized for name in scope.excluded_item_names
        ):
            raise RevisionValidationError("候选仍包含明确排除的地点。")
        if any(
            value in scope.excluded_poi_ids
            for value in (data.get("location") or {}).values()
            if isinstance(value, str)
        ):
            raise RevisionValidationError("候选仍引用明确排除的地点标识。")
        reference = data.get("replaces_item_id")
        try:
            old_id = UUID(reference) if reference is not None else None
        except (ValueError, TypeError, AttributeError) as exc:
            raise RevisionValidationError("候选替换标识无效。") from exc
        if old_id is not None and (old_id not in originals or old_id in referenced):
            raise RevisionValidationError("候选引用范围外、保护或重复项目。")
        if old_id:
            referenced.add(old_id)
        start, end = _parse_time(data.get("start_time")), _parse_time(data.get("end_time"))
        if (start is None) != (end is None):
            raise RevisionValidationError("候选起止时间必须同时提供。")
        _validate_location(data.get("location"))
        new = TripItem(
            type=data["type"],
            name=data["name"],
            description=data.get("description", ""),
            knowledge_evidence=deepcopy(data.get("knowledge_evidence", [])),
            knowledge_unknowns=deepcopy(data.get("knowledge_unknowns", [])),
            location=deepcopy(data.get("location")),
            time_slot=TimeSlot(start, end) if start and end else None,
        )
        if scope.hotel_replacement:
            if old_id is None or not _is_hotel(new) or new.time_slot != originals[old_id].time_slot:
                raise RevisionValidationError("换酒店必须逐一对应原住宿并保留入住时间。")
        else:
            interval = _interval(new)
            lower, upper = PERIODS[scope.period]
            if (
                _is_hotel(new)
                or re.search(r"酒店|宾馆|旅馆|民宿", new.name)
                or interval is None
                or interval[0] < lower
                or interval[1] > upper
            ):
                raise RevisionValidationError("候选活动时间无效或超出修改范围。")
        content = _item_content(new)
        if content in contents:
            raise RevisionValidationError("候选项目重复。")
        contents.append(content)
        if scope.indoor_required:
            _check_indoor(new, indoor_evidence)
        if old_id is not None:
            if content == _item_content(originals[old_id]):
                new = deepcopy(originals[old_id])
            else:
                replacements[str(old_id)] = str(new.id)
        proposed.append(new)
    if scope.hotel_replacement and referenced != set(originals):
        raise RevisionValidationError("换酒店不得新增或删除住宿。")
    retained = [deepcopy(i) for i in day.items if i.id not in originals]
    intervals = []
    for i in retained + proposed:
        if _is_hotel(i):
            continue
        interval = _interval(i)
        if interval is None:
            raise RevisionValidationError("合并后活动缺少有效时间。")
        if any(interval[0] < end and start < interval[1] for start, end in intervals):
            raise RevisionValidationError("候选与保留活动或其他候选时间重叠。")
        intervals.append(interval)
    if scope.hotel_replacement:
        by_old = {
            old: new
            for old, new in zip((UUID(d["replaces_item_id"]) for d in candidates), proposed)
        }
        merged = [by_old.get(i.id, deepcopy(i)) for i in day.items]
    else:
        # Insert by time into the retained sequence, keeping all retained IDs in
        # their original relative order, including untimed hotel anchors.
        original_positions = {i.id: index for index, i in enumerate(day.items)}
        reference_by_new = {
            new.id: UUID(data["replaces_item_id"])
            for data, new in zip(candidates, proposed)
            if data.get("replaces_item_id")
        }

        def anchor_position(new):
            reference = reference_by_new.get(new.id)
            if reference is not None:
                return original_positions[reference]
            for old in originals.values():
                interval = _interval(old)
                if interval is not None and interval[0] >= _start_minute(new):
                    return original_positions[old.id] - 0.5
            return max(original_positions[i] for i in originals) + 0.5

        merged = retained[:]
        for new in sorted(proposed, key=_start_minute):
            position = len(merged)
            for index, existing in enumerate(merged):
                existing_interval = _interval(existing)
                if (existing_interval and existing_interval[0] > _start_minute(new)) or (
                    existing_interval is None
                    and existing.id in original_positions
                    and anchor_position(new) < original_positions[existing.id]
                ):
                    position = index
                    break
            merged.insert(position, new)
        timed = [_start_minute(i) for i in merged if not _is_hotel(i)]
        if any(a > b for a, b in pairwise(timed)):
            raise RevisionValidationError("候选时间顺序与保留活动相对顺序冲突。")
    if not merged:
        raise RevisionValidationError("合并后每日安排不得为空。")
    unchanged = len(merged) == len(day.items) and all(
        a.id == b.id and _item_content(a) == _item_content(b) for a, b in zip(merged, day.items)
    )
    result = deepcopy(trip)
    if unchanged:
        return RevisionMergeResult(result, {}, True)
    result_day = next(d for d in result.days if d.id == day.id)
    result_day.items = merged
    result_day.cover_image = None
    for order, i in enumerate(result_day.items):
        i.order = order
    result.updated_at = datetime.now(UTC).replace(tzinfo=None)
    # Check the complete aggregate again, including exact immutable business
    # fields and retained ordering. This also documents the publication boundary.
    if _baseline_error(result):
        raise RevisionValidationError("合并后行程不完整。")
    old_protected = [i.id for i in day.items if i.id in scope.protected_item_ids]
    new_protected = [i.id for i in merged if i.id in scope.protected_item_ids]
    if old_protected != new_protected:
        raise RevisionValidationError("保留项目相对顺序发生变化。")
    old_items = {i.id: i for d in trip.days for i in d.items}
    for d in result.days:
        if d.id != day.id and d != next(old for old in trip.days if old.id == d.id):
            raise RevisionValidationError("修改了范围外日期。")
        for i in d.items:
            if i.id in scope.protected_item_ids and _item_content(i) != _item_content(
                old_items[i.id]
            ):
                raise RevisionValidationError("修改了受保护项目。")
    return RevisionMergeResult(result, replacements, False)


def snapshot_trip(trip: Trip) -> dict:
    """Stable JSON-safe business content; operation state is deliberately absent."""
    return {
        "id": str(trip.id),
        "user_id": str(trip.user_id),
        "conversation_id": str(trip.conversation_id) if trip.conversation_id else None,
        "destination": asdict(trip.destination),
        "date_range": {
            "start_date": trip.date_range.start_date.isoformat(),
            "end_date": trip.date_range.end_date.isoformat(),
        },
        "preferences": deepcopy(asdict(trip.preferences)),
        "created_at": trip.created_at.isoformat(),
        "updated_at": trip.updated_at.isoformat(),
        "days": [
            {
                "id": str(d.id),
                "day_number": d.day_number,
                "date": d.date.isoformat() if d.date else None,
                "cover_image": d.cover_image,
                "items": [{"id": str(i.id), **_item_content(i), "order": i.order} for i in d.items],
            }
            for d in trip.days
        ],
    }


def trip_from_snapshot(snapshot: dict) -> Trip:
    """Reconstruct only published business content from a trusted saved snapshot."""
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.preferences import TravelPreferences

    days = []
    for saved_day in snapshot["days"]:
        items = []
        for saved in saved_day["items"]:
            start, end = _parse_time(saved.get("start_time")), _parse_time(saved.get("end_time"))
            if (start is None) != (end is None):
                raise RevisionValidationError("快照项目时间不完整。")
            items.append(
                TripItem(
                    id=UUID(saved["id"]),
                    type=saved["type"],
                    name=saved["name"],
                    description=saved["description"],
                    knowledge_evidence=deepcopy(saved.get("knowledge_evidence", [])),
                    knowledge_unknowns=deepcopy(saved.get("knowledge_unknowns", [])),
                    location=deepcopy(saved["location"]),
                    time_slot=TimeSlot(start, end) if start and end else None,
                    order=saved["order"],
                )
            )
        days.append(
            Day(
                id=UUID(saved_day["id"]),
                day_number=saved_day["day_number"],
                date=date.fromisoformat(saved_day["date"]) if saved_day.get("date") else None,
                cover_image=saved_day.get("cover_image"),
                items=items,
            )
        )
    return Trip(
        id=UUID(snapshot["id"]),
        user_id=UUID(snapshot["user_id"]),
        conversation_id=UUID(snapshot["conversation_id"])
        if snapshot.get("conversation_id")
        else None,
        destination=Destination(**snapshot["destination"]),
        date_range=DateRange(
            **{k: date.fromisoformat(v) for k, v in snapshot["date_range"].items()}
        ),
        preferences=TravelPreferences(**deepcopy(snapshot["preferences"])),
        created_at=datetime.fromisoformat(snapshot["created_at"]),
        updated_at=datetime.fromisoformat(snapshot["updated_at"]),
        days=days,
        status=TripStatus.GENERATED,
    )


def diff_snapshots(before: dict, after: dict, replacements: dict | None = None) -> dict:
    """Compare saved structures; only an actual existing pair can be replaced."""
    changes, derived = [], []
    old_days = {d["id"]: d for d in before.get("days", [])}
    new_days = {d["id"]: d for d in after.get("days", [])}
    old_items = {i["id"]: (d, i) for d in old_days.values() for i in d["items"]}
    new_items = {i["id"]: (d, i) for d in new_days.values() for i in d["items"]}
    paired_old, paired_new = set(), set()

    def day_date(day, snapshot):
        if day.get("date"):
            return day["date"]
        start = snapshot.get("date_range", {}).get("start_date")
        return (
            (date.fromisoformat(start) + timedelta(days=day["day_number"] - 1)).isoformat()
            if start
            else None
        )

    def emit(kind, old, new, old_day, new_day):
        day = new_day or old_day
        fields = [
            k
            for k in dict.fromkeys([*(old or {}), *(new or {})])
            if k not in {"id", "order"} and (old or {}).get(k) != (new or {}).get(k)
        ]
        if old_day and new_day and old_day["id"] != new_day["id"]:
            fields.append("day_id")
        changes.append(
            {
                "kind": kind,
                "day_id": day["id"],
                "day_number": day["day_number"],
                "date": day_date(day, after if new_day else before),
                "period": None,
                "before": deepcopy(old),
                "after": deepcopy(new),
                "changed_fields": fields,
            }
        )

    for old_id, new_id in (replacements or {}).items():
        if (
            old_id == new_id
            or old_id not in old_items
            or new_id not in new_items
            or old_id in new_items
            or new_id in old_items
            or new_id in paired_new
        ):
            continue
        old_day, old = old_items[old_id]
        new_day, new = new_items[new_id]
        if {k: v for k, v in old.items() if k not in {"id", "order"}} == {
            k: v for k, v in new.items() if k not in {"id", "order"}
        }:
            continue
        emit("replaced", old, new, old_day, new_day)
        paired_old.add(old_id)
        paired_new.add(new_id)
    for old_id, (old_day, old) in old_items.items():
        if old_id in paired_old:
            continue
        if old_id not in new_items:
            emit("removed", old, None, old_day, None)
            continue
        new_day, new = new_items[old_id]
        business = set(old) | set(new)
        if (
            any(old.get(k) != new.get(k) for k in business - {"id", "order"})
            or old_day["id"] != new_day["id"]
        ):
            emit("modified", old, new, old_day, new_day)
        if old.get("order") != new.get("order"):
            derived.append(
                {
                    "field": "order",
                    "day_id": new_day["id"],
                    "item_id": old_id,
                    "before": old.get("order"),
                    "after": new.get("order"),
                }
            )
    for new_id, (new_day, new) in new_items.items():
        if new_id not in old_items and new_id not in paired_new:
            emit("added", None, new, None, new_day)
    for day_id in dict.fromkeys([*old_days, *new_days]):
        old, new = old_days.get(day_id), new_days.get(day_id)
        day = new or old
        if day is None:
            continue
        for field in ("cover_image", "date", "day_number"):
            if (old or {}).get(field) != (new or {}).get(field):
                entry = {
                    "field": field,
                    "day_id": day_id,
                    "before": (old or {}).get(field),
                    "after": (new or {}).get(field),
                }
                if field == "cover_image":
                    derived.append(entry)
                else:
                    changes.append(
                        {
                            "kind": "day_modified",
                            "day_id": day_id,
                            "day_number": day["day_number"],
                            "date": day_date(day, after if new else before),
                            "period": None,
                            "before": deepcopy(old),
                            "after": deepcopy(new),
                            "changed_fields": [field],
                        }
                    )
    for field in dict.fromkeys([*before, *after]):
        if field != "days" and before.get(field) != after.get(field):
            entry = {
                "field": field,
                "before": deepcopy(before.get(field)),
                "after": deepcopy(after.get(field)),
            }
            if field == "updated_at":
                derived.append(entry)
            else:
                changes.append(
                    {
                        "kind": "trip_modified",
                        "day_id": None,
                        "day_number": None,
                        "date": None,
                        "period": None,
                        "before": entry["before"],
                        "after": entry["after"],
                        "changed_fields": [field],
                    }
                )
    return {"changes": changes, "derived_changes": derived}
