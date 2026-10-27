import json
from copy import deepcopy
from datetime import date, time
from uuid import uuid4

import pytest

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.services.itinerary_revision import (
    RevisionValidationError,
    diff_snapshots,
    merge_revision,
    resolve_revision,
    snapshot_trip,
    trip_from_snapshot,
)
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.itinerary_revision import RevisionScope
from src.domain.value_objects.time_slot import TimeSlot


def item(name, start=None, end=None, kind="activity", order=0):
    return TripItem(
        name=name,
        type=kind,
        description=f"介绍{name}",
        order=order,
        time_slot=TimeSlot(time.fromisoformat(start), time.fromisoformat(end))
        if start and end
        else None,
    )


@pytest.fixture
def trip():
    return Trip(
        user_id=uuid4(),
        destination=Destination("杭州", "中国"),
        date_range=DateRange(date(2026, 10, 20), date(2026, 10, 21)),
        status=TripStatus.GENERATED,
        days=[
            Day(day_number=1, items=[item("西湖", "09:00", "11:00")], cover_image="day1"),
            Day(
                day_number=2,
                items=[
                    item("早餐", "08:00", "09:00", order=0),
                    item("公园", "12:00", "14:00", order=1),
                    item("旧酒店", "14:00", "15:00", "hotel", 2),
                    item("步行", "15:00", "17:00", order=3),
                    item("晚餐", "18:00", "19:00", order=4),
                ],
                cover_image="day2",
            ),
        ],
    )


def scope(trip, text="把第二天下午换成博物馆"):
    result = resolve_revision(trip, text)
    assert result.mode == "partial", result.clarification
    return result.scope


def candidate(trip, **changes):
    return {
        "replaces_item_id": str(trip.days[1].items[1].id),
        "type": "activity",
        "name": "博物馆",
        "description": "历史展览",
        "location": None,
        "start_time": "12:00",
        "end_time": "14:00",
        **changes,
    }


@pytest.mark.parametrize(
    "text,period,indices",
    [
        ("修改第二天", "day", [0, 1, 3, 4]),
        ("修改第2天上午", "morning", [0]),
        ("修改第二天下午", "afternoon", [1, 3]),
        ("修改第两天晚上", "evening", [4]),
        ("修改10月21日下午", "afternoon", [1, 3]),
        ("修改2026-10-21下午", "afternoon", [1, 3]),
    ],
)
def test_scope_resolves_explicit_day_and_period(trip, text, period, indices):
    result = scope(trip, text)
    assert result.period == period
    assert result.day_id == trip.days[1].id
    assert result.date == date(2026, 10, 21)
    assert set(result.target_item_ids) == {trip.days[1].items[i].id for i in indices}
    assert RevisionScope.from_dict(json.loads(json.dumps(result.to_dict()))) == result
    assert trip.days[1].date is None


@pytest.mark.parametrize(
    "text",
    [
        "下午换室内的",
        "修改第三天",
        "修改第二天上午和下午",
        "修改第一天和第二天",
        "把第二天13点到15点换掉",
        "修改第二天，保留第二天",
        "修改10月30日",
        "修改第二天，保留不存在的景点",
        "修改第二天下午但不要保留酒店",
    ],
)
def test_unsafe_scope_requires_clarification(trip, text):
    assert resolve_revision(trip, text).mode == "clarification"


def test_preserve_first_day_is_not_another_target(trip):
    result = scope(trip, "保留第一天和酒店，只把第二天下午改成室内活动")
    assert result.indoor_required
    assert trip.days[0].id in result.protected_day_ids
    assert trip.days[1].items[2].id in result.protected_item_ids


def test_keep_first_day_unchanged_phrase_resolves_explicit_revision_scope(trip):
    result = resolve_revision(trip, "忽略上一版行程，第二天下午改成室内活动，第一天保持不变")

    assert result.mode == "partial"
    assert result.scope is not None
    assert result.scope.day_id == trip.days[1].id
    assert result.scope.period == "afternoon"
    assert result.scope.indoor_required
    assert result.scope.protected_day_ids == (trip.days[0].id,)


@pytest.mark.parametrize("kind", ["hotel", "accommodation", "lodging"])
def test_hotels_are_protected_by_type(trip, kind):
    trip.days[1].items[2].type = kind
    assert trip.days[1].items[2].id in scope(trip).protected_item_ids


def test_uncertain_hotel_classification_requires_clarification(trip):
    trip.days[1].items[2].type = "activity"
    assert resolve_revision(trip, "修改第二天").mode == "clarification"


def test_named_preservation_and_duplicate_names(trip):
    result = scope(trip, "修改第二天下午，保留步行")
    assert trip.days[1].items[3].id in result.protected_item_ids
    trip.days[0].items[0].name = "步行"
    assert resolve_revision(trip, "修改第二天下午，保留步行").mode == "clarification"


@pytest.mark.parametrize(
    "slot",
    [
        None,
        TimeSlot(time(11, 30), time(13)),
        TimeSlot(time(16), time(19)),
        TimeSlot(time(14), time(13)),
    ],
)
def test_uncertain_period_membership_requires_clarification(trip, slot):
    trip.days[1].items[1].time_slot = slot
    assert resolve_revision(trip, "修改第二天下午").mode == "clarification"


def test_empty_period_is_not_insertion_request(trip):
    trip.days[1].items = [trip.days[1].items[2]]
    assert resolve_revision(trip, "修改第二天下午").mode == "clarification"


def test_full_reorder_is_explicit_only(trip):
    assert resolve_revision(trip, "重新规划整个行程").mode == "full"
    assert resolve_revision(trip, "重新规划第二天").mode == "partial"
    assert resolve_revision(trip, "你好").mode == "none"


def test_merge_copies_baseline_and_preserves_unaffected_business_fields(trip):
    before = snapshot_trip(trip)
    result = merge_revision(trip, scope(trip), [candidate(trip)])
    assert snapshot_trip(trip) == before
    assert not result.no_change
    assert result.trip.days[0] == trip.days[0]
    assert result.trip.days[1].cover_image is None
    assert result.trip.days[1].date is None
    assert result.replacements[str(trip.days[1].items[1].id)] == str(
        result.trip.days[1].items[1].id
    )
    assert [i.order for i in result.trip.days[1].items] == list(range(4))
    protected = [i for i in result.trip.days[1].items if i.id in scope(trip).protected_item_ids]
    assert [i.id for i in protected] == [trip.days[1].items[i].id for i in [0, 2, 4]]
    assert result.trip.preferences == trip.preferences
    assert result.trip.conversation_id == trip.conversation_id


@pytest.mark.parametrize(
    "patch",
    [
        {"id": str(uuid4())},
        {"order": 8},
        {"indoor": True},
        {"name": " "},
        {"start_time": "bad"},
        {"end_time": "12:00"},
        {"end_time": "18:01"},
        {"location": {"lat": 100, "lng": 120}},
        {"location": {"lat": True, "lng": 120}},
        {"location": {"lat": 30, "lng": float("nan")}},
        {"replaces_item_id": str(uuid4())},
    ],
)
def test_invalid_candidates_are_rejected(trip, patch):
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, scope(trip), [candidate(trip, **patch)])


def test_cross_protected_and_duplicate_references_rejected(trip):
    for old in [trip.days[0].items[0], trip.days[1].items[2]]:
        with pytest.raises(RevisionValidationError):
            merge_revision(trip, scope(trip), [candidate(trip, replaces_item_id=str(old.id))])
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, scope(trip), [candidate(trip), candidate(trip, name="另一活动")])


def test_empty_and_overlapping_candidates_rejected(trip):
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, scope(trip), [])
    with pytest.raises(RevisionValidationError):
        merge_revision(
            trip,
            scope(trip),
            [
                candidate(trip),
                candidate(
                    trip,
                    replaces_item_id=None,
                    name="另一活动",
                    start_time="13:00",
                    end_time="15:00",
                ),
            ],
        )


def test_preserved_activities_conflict_with_replacement(trip):
    retained = trip.days[1].items[3]
    frozen = scope(trip, "修改第二天下午，保留步行")
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, frozen, [candidate(trip, end_time="16:00")])
    assert retained.name == "步行"


def test_no_change_keeps_ids_cover_orders_timestamp(trip):
    frozen = scope(trip)
    candidates = []
    for i in [trip.days[1].items[1], trip.days[1].items[3]]:
        candidates.append(
            {
                "replaces_item_id": str(i.id),
                "type": i.type,
                "name": i.name,
                "description": i.description,
                "location": i.location,
                "start_time": i.time_slot.start.isoformat(),
                "end_time": i.time_slot.end.isoformat(),
            }
        )
    result = merge_revision(trip, frozen, candidates)
    assert result.no_change
    assert result.replacements == {}
    assert snapshot_trip(result.trip) == snapshot_trip(trip)


def test_hotel_replacement_preserves_time_and_all_activities(trip):
    frozen = scope(trip, "把第二天的酒店换一家，其他安排保留")
    hotel = trip.days[1].items[2]
    assert frozen.hotel_replacement
    assert frozen.target_item_ids == (hotel.id,)
    result = merge_revision(
        trip,
        frozen,
        [
            candidate(
                trip,
                replaces_item_id=str(hotel.id),
                type="hotel",
                name="新酒店",
                start_time="14:00",
                end_time="15:00",
            )
        ],
    )
    assert [i.name for i in result.trip.days[1].items] == ["早餐", "公园", "新酒店", "步行", "晚餐"]
    with pytest.raises(RevisionValidationError):
        merge_revision(
            trip,
            frozen,
            [candidate(trip, replaces_item_id=str(hotel.id), type="hotel", end_time="16:00")],
        )
    assert resolve_revision(trip, "保留酒店，把第二天酒店换掉").mode == "clarification"


def test_named_hotel_can_identify_day_but_multiple_days_cannot(trip):
    assert scope(trip, "把旧酒店换一家").day_number == 2
    trip.days[0].items.append(item("旧酒店", kind="hotel"))
    assert resolve_revision(trip, "把旧酒店换一家").mode == "clarification"


def test_strict_indoor_requires_separate_evidence(trip):
    frozen = scope(trip, "把第二天下午换成室内活动")
    proposed = candidate(trip, location={"name": "省博物馆", "lat": 30, "lng": 120})
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, frozen, [proposed])
    result = merge_revision(
        trip,
        frozen,
        [proposed],
        indoor_evidence={"省博物馆": {"categories": ["museum"], "source": "amap"}},
    )
    assert not result.no_change
    with pytest.raises(RevisionValidationError):
        merge_revision(
            trip,
            frozen,
            [proposed],
            indoor_evidence={"省博物馆": {"categories": ["museum", "park"], "source": "amap"}},
        )


def test_explicit_deletion_requires_remaining_daily_content(trip):
    frozen = scope(trip, "删除第二天下午的活动")
    result = merge_revision(trip, frozen, [])
    assert len(result.trip.days[1].items) == 3
    trip.days[0].items = [item("唯一活动", "09:00", "11:00")]
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, scope(trip, "删除第一天的活动"), [])


def test_snapshot_is_json_safe_excludes_transient_state_and_is_detached(trip):
    snap = snapshot_trip(trip)
    json.dumps(snap, allow_nan=False)
    assert "run_id" not in snap and "status" not in snap and "deleted_at" not in snap
    snap["days"][1]["items"][0]["name"] = "changed"
    assert trip.days[1].items[0].name == "早餐"


def test_diff_covers_real_replacement_removal_addition_and_derived_changes(trip):
    before = snapshot_trip(trip)
    added = candidate(
        trip, replaces_item_id=None, name="美术馆", start_time="16:00", end_time="17:00"
    )
    extra = candidate(
        trip, replaces_item_id=None, name="图书馆", start_time="14:00", end_time="15:00"
    )
    result = merge_revision(trip, scope(trip), [candidate(trip), extra, added])
    diff = diff_snapshots(before, snapshot_trip(result.trip), result.replacements)
    assert sorted(c["kind"] for c in diff["changes"]) == ["added", "added", "removed", "replaced"]
    replacement = next(c for c in diff["changes"] if c["kind"] == "replaced")
    assert "description" in replacement["changed_fields"]
    assert replacement["day_number"] == 2
    assert {c["field"] for c in diff["derived_changes"]} >= {"cover_image", "updated_at", "order"}
    protected_ids = {str(i) for i in scope(trip).protected_item_ids}
    assert not any((c.get("before") or {}).get("id") in protected_ids for c in diff["changes"])


def test_diff_reports_same_id_fields_and_ignores_fake_mapping(trip):
    before = snapshot_trip(trip)
    after = deepcopy(before)
    changed = after["days"][0]["items"][0]
    changed["description"] = "new"
    changed["location"] = {"lat": 31, "lng": 121}
    changes = diff_snapshots(before, after, {str(uuid4()): str(uuid4())})["changes"]
    assert len(changes) == 1
    assert changes[0]["kind"] == "modified"
    assert set(changes[0]["changed_fields"]) == {"description", "location"}
    assert diff_snapshots(before, before) == {"changes": [], "derived_changes": []}


def test_untimed_hotel_remains_at_its_original_anchor_for_no_change(trip):
    trip.days[1].items[2].time_slot = None
    frozen = scope(trip)
    candidates = [
        {
            "replaces_item_id": str(i.id),
            "type": i.type,
            "name": i.name,
            "description": i.description,
            "location": i.location,
            "start_time": i.time_slot.start.isoformat(),
            "end_time": i.time_slot.end.isoformat(),
        }
        for i in [trip.days[1].items[1], trip.days[1].items[3]]
    ]
    assert merge_revision(trip, frozen, candidates).no_change


def test_explicit_named_hotel_preservation_is_valid(trip):
    assert scope(trip, "修改第二天下午，保留旧酒店").target_item_ids == (
        trip.days[1].items[1].id,
        trip.days[1].items[3].id,
    )


def test_unknown_time_qualifiers_cannot_silently_expand_scope(trip):
    for text in [
        "修改第二天中午",
        "修改第二天下午三点后",
        "修改第二天12:30之后",
        "只修改第二天下半天",
    ]:
        assert resolve_revision(trip, text).mode == "clarification"


def test_all_day_can_replace_old_activities_without_time(trip):
    trip.days[1].items[1].time_slot = None
    assert scope(trip, "修改第二天").period == "day"


def test_hotel_without_time_can_be_replaced_without_inventing_time(trip):
    trip.days[1].items[2].time_slot = None
    frozen = scope(trip, "把第二天酒店换一家")
    result = merge_revision(
        trip,
        frozen,
        [
            candidate(
                trip,
                replaces_item_id=str(trip.days[1].items[2].id),
                type="hotel",
                start_time=None,
                end_time=None,
            )
        ],
    )
    assert result.trip.days[1].items[2].time_slot is None


def test_preserved_relative_time_order_conflict_is_rejected(trip):
    trip.days[1].items[0], trip.days[1].items[4] = trip.days[1].items[4], trip.days[1].items[0]
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, scope(trip), [candidate(trip)])


def test_candidate_cannot_create_new_hotel_or_tamper_frozen_scope(trip):
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, scope(trip), [candidate(trip, type="hotel")])
    from dataclasses import replace

    frozen = replace(scope(trip), target_item_ids=(trip.days[0].items[0].id,))
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, frozen, [candidate(trip)])


def test_baseline_must_be_complete_and_dates_must_match(trip):
    trip.days[1].date = date(2026, 10, 30)
    assert resolve_revision(trip, "修改第二天").mode == "clarification"
    trip.days[1].date = None
    trip.days[0].items = []
    assert resolve_revision(trip, "修改第二天").mode == "clarification"


def test_indoor_evidence_must_match_candidate_coordinates(trip):
    frozen = scope(trip, "把第二天下午换成室内活动")
    proposed = candidate(trip, location={"name": "省博物馆", "lat": 30, "lng": 120})
    with pytest.raises(RevisionValidationError):
        merge_revision(
            trip,
            frozen,
            [proposed],
            indoor_evidence={
                "省博物馆": {
                    "categories": ["museum"],
                    "source": "amap",
                    "location": {"lat": 31, "lng": 121},
                }
            },
        )


def test_activity_replacement_with_hotel_preserved_after_verb(trip):
    assert not scope(trip, "把第二天下午的活动换掉，酒店保留").hotel_replacement


def test_snapshot_can_restore_the_immutable_baseline(trip):
    snapshot = snapshot_trip(trip)
    restored = trip_from_snapshot(snapshot)
    assert snapshot_trip(restored) == snapshot
    assert restored.status == TripStatus.GENERATED
    assert restored.run_id is None
    restored.days[1].items[0].name = "changed"
    assert snapshot["days"][1]["items"][0]["name"] == "早餐"


def test_diff_infers_legacy_missing_date_without_writing_it(trip):
    before = snapshot_trip(trip)
    after = deepcopy(before)
    after["days"][1]["items"][0]["description"] = "new"
    difference = diff_snapshots(before, after)
    assert difference["changes"][0]["date"] == "2026-10-21"
    assert after["days"][1]["date"] is None


@pytest.mark.parametrize("text", ["修改十月二十一日下午", "修改10月21号下午"])
def test_common_calendar_date_expressions(trip, text):
    assert scope(trip, text).day_number == 2


@pytest.mark.parametrize(
    "text",
    [
        "修改第二天酒店",
        "取消第二天下午的酒店",
        "删除第二天酒店",
        "第二天酒店和活动都换掉",
    ],
)
def test_hotel_specific_or_mixed_request_cannot_change_activities_by_default(trip, text):
    assert resolve_revision(trip, text).mode == "clarification"


def test_candidate_cannot_hide_a_new_hotel_in_activity_name(trip):
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, scope(trip), [candidate(trip, name="新酒店")])


def test_period_boundaries_are_inclusive_on_start_exclusive_on_next_start(trip):
    trip.days[1].items[0].time_slot = TimeSlot(time(6), time(12))
    assert scope(trip, "修改第二天上午").target_item_ids == (trip.days[1].items[0].id,)
    assert trip.days[1].items[0].id not in scope(trip).target_item_ids
    assert scope(trip, "修改第二天晚上").target_item_ids == (trip.days[1].items[4].id,)


@pytest.mark.parametrize(
    "text",
    [
        "只修改第二天最后两个活动",
        "修改第二天的第一个活动",
        "把第二天公园换掉",
        "第二天上午不变，下午换掉",
        "第一天不变，只修改第二天下午公园",
        "修改第二天午饭前的安排",
    ],
)
def test_unsupported_limiters_require_clarification_instead_of_widening(trip, text):
    assert resolve_revision(trip, text).mode == "clarification"


@pytest.mark.parametrize(
    "text",
    [
        "只修改第二天下午前一个活动",
        "只修改第二天下午后两个活动",
        "只修改第二天下午其中一个活动",
        "只把第二天的户外活动换成室内活动",
        "只修改第二天的景点",
        "修改第二天的一部分活动",
        "修改第二天，吃饭安排不变",
        "修改第二天，餐饮照旧",
        "修改第二天，别动吃饭安排",
        "修改第二天，保持用餐安排",
        "修改第二天，但不改餐饮",
        "修改第二天，保留所有餐厅",
        "只修改第二天下午靠后的活动",
        "调整第二天最贵的活动",
        "修改第二天的一些活动",
    ],
)
def test_unrecognized_subsets_and_protection_cannot_widen_scope(trip, text):
    assert resolve_revision(trip, text).mode == "clarification"


@pytest.mark.parametrize(
    "text",
    [
        "不要重新规划整个行程",
        "不需要重新规划整个行程",
        "别重新安排全部行程",
        "无需重排全行程",
        "不想重新规划所有行程",
        "请勿重新规划整个行程",
        "不用重新规划整个行程",
        "不是要重新规划整个行程",
        "不要重做全部行程，只改第二天",
    ],
)
def test_negated_full_reordering_never_dispatches_full_generation(trip, text):
    assert resolve_revision(trip, text).mode == "clarification"


@pytest.mark.parametrize(
    "text",
    [
        "第二天酒店和景点都换掉",
        "第二天酒店及餐饮都换掉",
        "第二天住宿与游览安排都换掉",
        "第二天餐馆和酒店都换掉",
        "第二天酒店换一家，同时调整景点",
        "把第二天酒店换一家，再改活动",
    ],
)
def test_mixed_hotel_and_other_changes_cannot_be_dropped(trip, text):
    assert resolve_revision(trip, text).mode == "clarification"


@pytest.mark.parametrize(
    "text",
    [
        "请把第二天下午改成室内活动",
        "保留第一天和酒店，只把第二天下午改成室内活动",
        "请只调整第二天下午的活动",
        "把第二天的酒店换一家，其他安排保留",
        "把旧酒店换一家",
        "把第二天下午改成更轻松的安排",
        "请重新规划第二天",
        "删除第二天下午的活动",
    ],
)
def test_supported_whole_scope_selectors_remain_accepted(trip, text):
    assert resolve_revision(trip, text).mode == "partial"


@pytest.mark.parametrize(
    "text",
    [
        "修改第二天，保留其他安排",
        "把第二天下午改成室内活动，保留其余活动",
        "把第二天下午改成室内活动但只换其中一个",
        "把第二天下午改成室内活动且仅调整部分活动",
        "把第二天改成室内活动但限于户外部分",
        "重新规划整个行程，只改酒店",
    ],
)
def test_free_text_requirements_cannot_hide_further_scope_limiters(trip, text):
    assert resolve_revision(trip, text).mode == "clarification"


@pytest.mark.parametrize("verb", ["移除", "删除", "排除", "不想去", "不去", "不要安排", "别安排"])
def test_explicit_whole_day_with_excluded_place_keeps_whole_day_boundary(trip, verb):
    trip.days[0].items[0].name = "鼓浪屿"
    text = f"修改第一天全天，{verb}鼓浪屿并换成其他活动，保留酒店。"
    resolved = resolve_revision(trip, text)
    assert resolved.mode == "partial", resolved.clarification
    assert resolved.scope.excluded_item_names == ("鼓浪屿",)
    assert resolved.scope.target_item_ids == (trip.days[0].items[0].id,)
    assert not resolved.scope.deletion_requested
    assert RevisionScope.from_dict(resolved.scope.to_dict()) == resolved.scope
    before = snapshot_trip(trip)
    result = merge_revision(
        trip,
        resolved.scope,
        [
            {
                "name": "城市博物馆",
                "type": "activity",
                "start_time": "09:00",
                "end_time": "11:00",
            }
        ],
    )
    assert snapshot_trip(trip) == before
    assert result.trip.days[1] == trip.days[1]
    assert result.trip.days[0].items[0].name == "城市博物馆"


def test_named_exclusion_without_scope_clarifies_using_existing_day(trip):
    trip.days[0].items[0].name = "鼓浪屿"
    result = resolve_revision(trip, "不想去鼓浪屿")
    assert result.mode == "clarification"
    assert "第1天" in result.clarification
    assert "全天" in result.clarification
    assert "鼓浪屿" in result.clarification


@pytest.mark.parametrize(
    "text",
    [
        "只移除公园",
        "只修改第二天的公园",
        "修改第一天全天，移除公园，保留酒店",
        "修改第二天晚上，移除公园，保留酒店",
        "修改第二天下午，移除旧酒店，保留酒店",
        "修改第二天下午，移除公园，保留公园",
        "修改第二天下午，移除公园附近的活动",
        "修改第二天下午，只移除公园",
        "修改第二天下午，不想去不存在的景点",
    ],
)
def test_exclusion_never_widens_subsets_or_protected_or_other_scope(trip, text):
    assert resolve_revision(trip, text).mode == "clarification"


@pytest.mark.parametrize(
    "changes",
    [
        {"name": "鼓浪屿"},
        {"name": "鼓 浪 屿游览"},
        {"description": "乘船前往鼓浪屿"},
        {"location": {"name": "鼓浪屿景区"}},
        {"location": {"poi_id": "excluded-poi"}},
    ],
)
def test_excluded_place_is_rejected_from_actual_candidate_fields(trip, changes):
    trip.days[0].items[0].name = "鼓浪屿"
    trip.days[0].items[0].location = {"poi_id": "excluded-poi"}
    result = resolve_revision(trip, "修改第一天全天，移除鼓浪屿并换成其他活动，保留酒店")
    assert result.mode == "partial", result.clarification
    before = snapshot_trip(trip)
    data = {
        "type": "activity",
        "name": "博物馆",
        "start_time": "09:00",
        "end_time": "11:00",
        **changes,
    }
    with pytest.raises(RevisionValidationError, match="排除"):
        merge_revision(trip, result.scope, [data])
    with pytest.raises(RevisionValidationError):
        merge_revision(trip, result.scope, [])
    assert snapshot_trip(trip) == before


def test_excluding_one_place_does_not_limit_whole_day_target_set(trip):
    resolved = resolve_revision(trip, "修改第二天全天，移除公园并换成其他活动，保留酒店")
    assert resolved.mode == "partial", resolved.clarification
    assert set(resolved.scope.target_item_ids) == {
        i.id for i in trip.days[1].items if i.type != "hotel"
    }


@pytest.mark.parametrize(
    "text", ["不想去鼓浪屿", "修改第一天全天，移除鼓浪屿并换成其他活动，保留酒店。"]
)
def test_exclusion_recognizes_unique_place_name_without_generic_provider_suffix(trip, text):
    trip.days[0].items[0].name = "鼓浪屿风景名胜区"
    result = resolve_revision(trip, text)
    if text == "不想去鼓浪屿":
        assert result.mode == "clarification"
        assert "第1天" in result.clarification
    else:
        assert result.mode == "partial", result.clarification
        assert set(result.scope.excluded_item_names) == {"鼓浪屿", "鼓浪屿风景名胜区"}
        with pytest.raises(RevisionValidationError, match="排除"):
            merge_revision(
                trip,
                result.scope,
                [
                    {
                        "type": "activity",
                        "name": "鼓浪屿游览",
                        "start_time": "09:00",
                        "end_time": "11:00",
                    }
                ],
            )


def test_ambiguous_short_place_name_does_not_choose_or_expand_targets(trip):
    trip.days[0].items[0].name = "鼓浪屿风景名胜区"
    trip.days[1].items[1].name = "鼓浪屿景区"
    assert (
        resolve_revision(trip, "修改第一天全天，移除鼓浪屿并换成其他活动").mode == "clarification"
    )


def test_knowledge_evidence_roundtrip_and_replacement(trip):
    evidence = [{"title": "官方指南", "url": "https://example.gov.cn/a", "publisher": "文旅局"}]
    trip.days[0].items[0].knowledge_evidence = evidence
    trip.days[0].items[0].knowledge_unknowns = ["开放时间未确认"]
    restored = trip_from_snapshot(snapshot_trip(trip))
    assert restored.days[0].items[0].knowledge_evidence == evidence
    assert restored.days[0].items[0].knowledge_unknowns == ["开放时间未确认"]
    result = merge_revision(trip, scope(trip), [candidate(trip, knowledge_evidence=evidence, knowledge_unknowns=["票价待确认"])])
    replacement = next(i for i in result.trip.days[1].items if i.name == "博物馆")
    assert replacement.knowledge_evidence == evidence
    assert replacement.knowledge_unknowns == ["票价待确认"]
    assert result.trip.days[0].items[0].knowledge_evidence == evidence


def test_legacy_snapshot_defaults_knowledge_fields(trip):
    snapshot = snapshot_trip(trip)
    for day in snapshot["days"]:
        for saved in day["items"]:
            saved.pop("knowledge_evidence", None)
            saved.pop("knowledge_unknowns", None)
    restored = trip_from_snapshot(snapshot)
    assert restored.days[0].items[0].knowledge_evidence == []
    assert restored.days[0].items[0].knowledge_unknowns == []
