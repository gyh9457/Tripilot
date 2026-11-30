"""Local Amap authorization and the nine supported flat string contracts.

Field names/types follow the official 0.0.8 package and hosted text search.
Limits are Tripilot business limits; discovery can only narrow them.
"""

import copy
import json
import math
import re
from typing import Any

from src.domain.interfaces.mcp import ToolRejectionReason
from src.domain.services.text_redaction import redact_sensitive

_MAX_ARGUMENT_BYTES = 8192
_COORDINATE = re.compile(r"-?\d{1,3}(?:\.\d+)?,\s*-?\d{1,3}(?:\.\d+)?", re.ASCII)
# name: (fixed description, required fields, optional fields)
_TOOLS = {
    "maps_text_search": ("搜索地点，使用简短关键词", ("keywords",), ("city", "types")),
    "maps_around_search": ("查询单坐标周边地点", ("location",), ("keywords", "radius")),
    "maps_search_detail": ("查询搜索或周边查询返回的单个 POI id", ("id",), ()),
    "maps_geo": ("由详细地址查询坐标，不保证返回 POI id", ("address",), ("city",)),
    "maps_weather": ("查询城市或 adcode 天气", ("city",), ()),
    "maps_direction_driving": ("查询单起终点驾车路线", ("origin", "destination"), ()),
    "maps_direction_walking": ("查询单起终点步行路线，最多100km", ("origin", "destination"), ()),
    "maps_bicycling": ("查询单起终点骑行路线，最多500km", ("origin", "destination"), ()),
    "maps_direction_transit_integrated": (
        "查询公交路线，同城也须提供起终点城市",
        ("origin", "destination", "city", "cityd"),
        (),
    ),
}
_LENGTHS = {
    "keywords": 100,
    "city": 64,
    "cityd": 64,
    "types": 100,
    "address": 200,
    "id": 64,
    "location": 48,
    "origin": 48,
    "destination": 48,
    "radius": 5,
}
_FIELD_DESCRIPTIONS = {
    "location": "单个经度,纬度，有限十进制，经度[-180,180]、纬度[-90,90]",
    "origin": "单个起点经度,纬度，有限十进制，经度[-180,180]、纬度[-90,90]",
    "destination": "单个终点经度,纬度，有限十进制，经度[-180,180]、纬度[-90,90]",
    "radius": "1至50000米，十进制整数字符串",
    "types": "最多5个非空POI分类，以|分隔",
    "id": "单个POI id，仅ASCII字母数字，来自搜索或周边结果",
}


class PolicyError(ValueError):
    """Carries only a finite reason code, never the input or validation detail."""

    def __init__(self, reason: ToolRejectionReason):
        super().__init__(reason)
        self.reason: ToolRejectionReason = reason


def tool_label(name: Any) -> str:
    return name if isinstance(name, str) and name in _TOOLS else "unknown"


def local_schema(name: str) -> dict:
    description, required, optional = _TOOLS[name]
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    key: {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": _LENGTHS[key],
                        "description": _FIELD_DESCRIPTIONS.get(key, key),
                    }
                    for key in (*required, *optional)
                },
                "required": list(required),
                "additionalProperties": False,
            },
        },
    }


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PolicyError("invalid_json")
        result[key] = value
    return result


def _invalid_constant(_value):
    raise PolicyError("invalid_json")


def _coordinate(value: str) -> tuple[float, float]:
    if not _COORDINATE.fullmatch(value):
        raise PolicyError("invalid_format")
    lng, lat = map(float, value.split(","))
    if not (-180 <= lng <= 180 and -90 <= lat <= 90):
        raise PolicyError("out_of_range")
    return lng, lat


def _route_in_range(name: str, origin: str, destination: str) -> bool:
    lng1, lat1 = map(math.radians, _coordinate(origin))
    lng2, lat2 = map(math.radians, _coordinate(destination))
    a = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    km = 6371.0088 * 2 * math.asin(math.sqrt(min(1, max(0, a))))
    return km <= (100 if name == "maps_direction_walking" else 500)


def _validate_fields(arguments: dict, schema: dict) -> None:
    properties = schema["properties"]
    if any(key not in arguments for key in schema["required"]):
        raise PolicyError("missing_required")
    if any(not isinstance(key, str) or key not in properties for key in arguments):
        raise PolicyError("extra_field")
    for key, value in arguments.items():
        rule = properties[key]
        if value is None:
            raise PolicyError("null_value")
        if not isinstance(value, str):
            raise PolicyError("invalid_type")
        if not value.strip():
            raise PolicyError("empty_value")
        if len(value) > rule["maxLength"]:
            raise PolicyError("too_long")
        if len(value) < rule["minLength"] or ("enum" in rule and value not in rule["enum"]):
            raise PolicyError("out_of_range")
        if any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in value):
            raise PolicyError("invalid_format")
        if key in {"origin", "destination", "location"}:
            _coordinate(value)
        elif key == "radius":
            if not re.fullmatch(r"[0-9]+", value):
                raise PolicyError("invalid_format")
            if not 1 <= int(value) <= 50000:
                raise PolicyError("out_of_range")
        elif key == "id" and not re.fullmatch(r"[A-Za-z0-9]+", value):
            raise PolicyError("invalid_format")
        elif key == "types":
            parts = value.split("|")
            if len(parts) > 5:
                raise PolicyError("out_of_range")
            if any(not part.strip() for part in parts):
                raise PolicyError("invalid_format")


def validate_arguments(name: str, raw: Any, schema: dict | None = None) -> dict[str, str]:
    """Validate raw input, redact strings, then validate the exact outbound copy."""
    if tool_label(name) == "unknown":
        raise PolicyError("tool_not_allowed")
    if isinstance(raw, str):
        try:
            if len(raw.encode("utf-8")) > _MAX_ARGUMENT_BYTES:
                raise PolicyError("too_long")
            raw = json.loads(
                raw, object_pairs_hook=_unique_object, parse_constant=_invalid_constant
            )
        except (ValueError, RecursionError, UnicodeError) as exc:
            if isinstance(exc, PolicyError):
                raise
            raise PolicyError("invalid_json") from None
    if not isinstance(raw, dict):
        raise PolicyError("arguments_not_object")
    local = local_schema(name)["function"]["parameters"]
    _validate_fields(raw, local)
    if schema is not None:
        _validate_fields(raw, schema)
    arguments = {key: redact_sensitive(value)[0] for key, value in raw.items()}
    _validate_fields(arguments, local)
    if schema is not None:
        _validate_fields(arguments, schema)
    if name in {"maps_direction_walking", "maps_bicycling"} and not _route_in_range(
        name, arguments["origin"], arguments["destination"]
    ):
        raise PolicyError("out_of_range")
    try:
        size = len(json.dumps(arguments, ensure_ascii=False).encode("utf-8"))
    except UnicodeError:
        raise PolicyError("invalid_format") from None
    if size > _MAX_ARGUMENT_BYTES:
        raise PolicyError("too_long")
    return arguments


def _compatible_schema(name: str, remote: Any) -> dict | None:
    """Recognize only these flat contracts; unknown schema semantics fail closed."""
    if not isinstance(remote, dict) or remote.get("type") != "object":
        return None
    if set(remote) - {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "description",
        "title",
        "$schema",
    }:
        return None
    properties = remote.get("properties")
    required = remote.get("required", [])
    if not isinstance(properties, dict) or not isinstance(required, list):
        return None
    effective = local_schema(name)["function"]["parameters"]
    if name == "maps_text_search" and "types" not in properties:
        del effective["properties"]["types"]
    if any(not isinstance(key, str) or key not in effective["properties"] for key in required):
        return None
    # All published fields must have understood semantics, including optional additions.
    for key, field in properties.items():
        # Hosted text search publishes this optional flag. Leave it at Amap's default.
        if name == "maps_text_search" and key == "citylimit" and isinstance(field, dict):
            if (
                field.get("type") == "boolean"
                and set(field) <= {"type", "description", "title", "default"}
                and type(field.get("default", False)) is bool
            ):
                continue
        if not isinstance(field, dict) or field.get("type") != "string":
            return None
        if set(field) - {"type", "description", "title", "minLength", "maxLength", "enum"}:
            return None
        for limit in ("minLength", "maxLength"):
            if limit in field and (type(field[limit]) is not int or field[limit] < 0):
                return None
        if "enum" in field and (
            not isinstance(field["enum"], list)
            or not field["enum"]
            or any(not isinstance(v, str) for v in field["enum"])
        ):
            return None
    for key, rule in effective["properties"].items():
        field = properties.get(key)
        if not isinstance(field, dict):
            return None
        rule["minLength"] = max(rule["minLength"], field.get("minLength", 0))
        rule["maxLength"] = min(rule["maxLength"], field.get("maxLength", rule["maxLength"]))
        if rule["minLength"] > rule["maxLength"]:
            return None
        if "enum" in field:
            rule["enum"] = list(field["enum"])
            single = {"required": [key], "properties": {key: rule}}
            valid = []
            for value in field["enum"]:
                try:
                    _validate_fields({key: value}, single)
                    _validate_fields({key: redact_sensitive(value)[0]}, single)
                    value.encode("utf-8")
                except PolicyError, UnicodeError:
                    continue
                valid.append(value)
            if not valid:
                return None
            rule["enum"] = valid
    if type(remote.get("additionalProperties", True)) is not bool:
        return None
    effective["required"] = list(dict.fromkeys([*effective["required"], *required]))
    if name in {"maps_direction_walking", "maps_bicycling"}:
        origins = effective["properties"]["origin"].get("enum")
        destinations = effective["properties"]["destination"].get("enum")
        if (
            origins
            and destinations
            and not any(
                _route_in_range(name, origin, destination)
                for origin in origins
                for destination in destinations
            )
        ):
            return None
    return effective


def available_tools(discovered: Any) -> list[dict]:
    """Re-project even cached data, ignoring remote descriptions and new names."""
    if not isinstance(discovered, list):
        return []
    by_name: dict[str, list] = {}
    for entry in discovered:
        function = entry.get("function") if isinstance(entry, dict) else None
        if not isinstance(function, dict) or tool_label(function.get("name")) == "unknown":
            continue
        by_name.setdefault(function["name"], []).append(function.get("parameters"))
    tools = []
    for name, schemas in by_name.items():
        if len(schemas) != 1:
            continue
        schema = _compatible_schema(name, schemas[0])
        if schema is not None:
            tool = local_schema(name)
            tool["function"]["parameters"] = schema
            tools.append(tool)
    return copy.deepcopy(tools)
