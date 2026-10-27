import json

import pytest


@pytest.mark.parametrize("day,period,start", [(2, "afternoon", "14:00"), (1, "day", "09:00")])
@pytest.mark.parametrize("labelled", [False, True])
def test_browser_supplier_proposes_only_target_afternoon_after_place_evidence(day, period, start, labelled):
    from src.infrastructure.llm.revision_planner import RevisionPlan
    from tests.browser_support.scenarios import classify_request, response_message

    payload = {
        "model": "scripted",
        "messages": [
            {
                "role": "system",
                "content": "你是旅行局部修改助手。"
                + json.dumps(RevisionPlan.model_json_schema(), ensure_ascii=False),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "scope": {
                            "day_number": day,
                            "date": "2099-05-02",
                            "period": period,
                            "excluded_item_names": ["鼓浪屿"] if day == 1 else [],
                            "target_item_ids": ["old-afternoon"],
                        },
                        "target_day": {"items": [{"id": "old-afternoon", "name": "海边散步"}]},
                    },
                    ensure_ascii=False,
                ),
            },
        ],
        "tools": [{"type": "function", "function": {"name": "maps_text_search"}}],
    }
    if labelled:
        from src.infrastructure.llm.prompts import build_data_message

        payload["messages"][1] = build_data_message(
            "本轮局部修改意图、接纳范围及目标日基线", payload["messages"][1]["content"]
        )
    assert classify_request(payload) == "revision_tools"
    message = response_message(payload)
    assert json.loads(message["tool_calls"][0]["function"]["arguments"])["keywords"] == "厦门博物馆"
    from tests.browser_support.scenarios import REVISION_POI_RESULT

    payload["messages"].extend(
        [
            message,
            {
                "role": "tool",
                "tool_call_id": message["tool_calls"][0]["id"],
                "content": json.dumps(REVISION_POI_RESULT, ensure_ascii=False),
            },
        ]
    )
    assert classify_request(payload) == "revision_plan"
    replacement = RevisionPlan.model_validate_json(response_message(payload)["content"])
    assert len(replacement.items) == 1
    assert replacement.items[0].replaces_item_id == "old-afternoon"
    assert replacement.items[0].name == "厦门博物馆"
    assert replacement.items[0].start_time == start
