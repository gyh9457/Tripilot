"""Keep bulky map evidence local while sending the model the planning facts."""

import json
import re

_POI_TOOLS = {"maps_text_search", "maps_around_search", "maps_search_detail"}
_ROUTE_TOOLS = {"maps_direction_driving", "maps_direction_walking", "maps_bicycling"}


def _omit_photos(name: str, data: dict) -> bool:
    pois = data.get("pois")
    if name == "maps_search_detail" and "pois" not in data:
        pois = [data]
    if not isinstance(pois, list) or not pois:
        return False
    if not all(
        isinstance(poi, dict) and isinstance(poi.get("name"), str) and poi["name"].strip()
        for poi in pois
    ):
        return False
    for poi in pois:
        if isinstance(poi.get("photos"), list):
            poi.pop("photos")
    return True


def _has_route_totals(path: object) -> bool:
    if not isinstance(path, dict):
        return False
    cost = path.get("cost")
    duration = path.get("duration", cost.get("duration") if isinstance(cost, dict) else None)
    return all(
        re.fullmatch(r"\d+(?:\.\d+)?", str(value)) is not None
        for value in (path.get("distance"), duration)
    )


def _omit_route_geometry(name: str, data: dict) -> bool:
    route = data.get("route", data)
    if not isinstance(route, dict):
        return False
    paths = route.get("paths", [route] if name == "maps_bicycling" else None)
    if not isinstance(paths, list) or not paths or not all(map(_has_route_totals, paths)):
        return False
    for path in paths:
        steps = path.get("steps")
        for part in [path, *(steps if isinstance(steps, list) else [])]:
            if isinstance(part, dict) and isinstance(part.get("polyline"), str):
                part.pop("polyline")
    return True


def compact_map_context(name: str, original: str, evidence: str) -> str:
    if name not in _POI_TOOLS | _ROUTE_TOOLS:
        return original
    try:
        payload = json.loads(evidence)
    except (ValueError, RecursionError):
        return original
    if not isinstance(payload, dict) or payload.get("status") in (0, "0"):
        return original
    data = payload.get("data", payload)
    if not isinstance(data, dict) or data.get("status") in (0, "0"):
        return original
    recognized = _omit_photos(name, data) if name in _POI_TOOLS else _omit_route_geometry(name, data)
    if not recognized:
        return original
    try:
        compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (ValueError, RecursionError):
        return original
    # Compare to the complete response so a valid result can replace a truncated JSON prefix.
    return compact if len(compact) < len(evidence) else original
