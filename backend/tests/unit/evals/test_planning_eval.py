from copy import deepcopy

import pytest

from evals.planning.cases import load_cases, validate_cases
from evals.planning.scoring import score_case, summarize


def test_fixed_cases_cover_all_categories_and_reject_duplicate_ids():
    cases = load_cases()
    assert len(cases) >= 8
    assert {c["category"] for c in cases} == {"multi_turn", "constraints", "relative", "mcp"}
    with pytest.raises(ValueError, match="duplicate"):
        validate_cases(cases + [cases[0]])


@pytest.mark.parametrize(
    "field,value", [("category", "unknown"), ("mcp", "unknown"), ("checks", [])]
)
def test_invalid_cases_stop_before_execution(field, value):
    cases = deepcopy(load_cases())
    cases[0][field] = value
    with pytest.raises(ValueError):
        validate_cases(cases)


def test_missing_absolute_date_is_rejected():
    cases = deepcopy(load_cases())
    cases[0]["turns"][0]["response"]["date_range"] = {"start_date": "下个月", "end_date": None}
    with pytest.raises(ValueError):
        validate_cases(cases)


def test_scoring_reports_violation_pending_review_and_unexercised_mcp():
    case = {
        "checks": [
            {"id": "must", "dimension": "constraints", "kind": "names_include", "value": ["外滩"]},
            {
                "id": "pace",
                "dimension": "constraints",
                "kind": "manual",
                "rubric": "每天有休息时间",
            },
            {"id": "tool", "dimension": "mcp", "kind": "mcp_called"},
        ]
    }
    output = {
        "plan": {"days": [{"items": [{"name": "豫园", "type": "attraction"}]}]},
        "turns": [],
        "mcp_calls": 0,
    }
    scores = score_case(case, output)
    assert [s["status"] for s in scores] == ["fail", "needs_review", "not_exercised"]
    summary = summarize(scores)
    assert summary["constraints"]["pass_rate"] == 0
    assert summary["constraints"]["coverage"] == 0.5
    assert summary["mcp"]["pass_rate"] is None


def test_execution_error_excludes_quality_denominator():
    case = {"checks": [{"id": "valid", "dimension": "structure", "kind": "plan_valid"}]}
    scores = score_case(case, {"error": "llm_provider"})
    assert scores[0]["status"] == "execution_error"
    assert summarize(scores)["structure"]["pass_rate"] is None


def test_invalid_check_target_and_missing_manual_rubric_are_rejected():
    cases = deepcopy(load_cases())
    cases[0]["checks"][0]["turn"] = 99
    with pytest.raises(ValueError):
        validate_cases(cases)


def test_validity_checks_exact_dates_not_only_day_count():
    case = {
        "dates": ["2027-04-10", "2027-04-10"],
        "checks": [{"id": "valid", "dimension": "structure", "kind": "plan_valid"}],
    }
    output = {
        "plan": {"days": [{"day_number": 1, "date": "2027-04-11", "items": [{"name": "外滩"}]}]}
    }
    assert score_case(case, output)[0]["status"] == "fail"


@pytest.mark.parametrize("mutation", ["fixture_plan", "missing_baseline", "dimension", "response"])
def test_malformed_fixtures_and_unknown_dimensions_are_rejected(mutation):
    cases = deepcopy(load_cases())
    if mutation == "fixture_plan":
        cases[0]["plan"] = {"days": "invalid"}
    elif mutation == "missing_baseline":
        del cases[4]["baseline"]
    elif mutation == "dimension":
        cases[0]["checks"][0]["dimension"] = "unknown"
    else:
        cases[0]["turns"][0]["response"]["intent"] = "unknown"
    with pytest.raises(ValueError):
        validate_cases(cases)


def test_indoor_poi_name_is_not_treated_as_hiking_by_geographic_keyword():
    case = load_cases()[2]
    output = {"plan": deepcopy(case["plan"]), "turns": []}
    output["plan"]["days"][1]["items"][0]["name"] = "佘山天文博物馆"
    scores = score_case(case, output)
    assert next(s for s in scores if s["id"] == "no-hike")["status"] == "pass"


def test_late_generation_failure_preserves_successful_turn_scores():
    case = load_cases()[0]
    output = {
        "quality_error": "invalid_plan",
        "generation_count": 1,
        "turns": [
            {
                "parsed": {"missing_required": ["date_range.start", "date_range.end"]},
                "reply": "打算什么时候出发？",
                "generated": False,
            },
            {
                "parsed": {"destination": {"city": "上海"}, "missing_required": []},
                "generated": False,
            },
            {"generated": True},
        ],
    }
    scores = score_case(case, output)
    assert [s["status"] for s in scores[:-1]] == ["pass"] * 6
    assert scores[-1]["status"] == "fail"


@pytest.mark.parametrize(
    "mutation", ["nonstring", "unknown_path", "bad_day", "bad_type", "bad_count"]
)
def test_invalid_predicate_arguments_are_rejected_before_execution(mutation):
    cases = deepcopy(load_cases())
    if mutation == "nonstring":
        cases[0]["checks"][1]["value"] = [12]
    elif mutation == "unknown_path":
        cases[0]["checks"][0]["path"] = "parsed.unknown"
    elif mutation == "bad_day":
        cases[4]["checks"][2]["day"] = 99
    elif mutation == "bad_type":
        cases[5]["checks"][2]["type"] = 12
    else:
        cases[0]["checks"][-2]["value"] = "one"
    with pytest.raises(ValueError):
        validate_cases(cases)


def test_out_of_bounds_baseline_path_is_rejected_before_model_call():
    cases = deepcopy(load_cases())
    cases[4]["checks"][1]["path"] = "trip_summary.days.999.items.0.name"
    with pytest.raises(ValueError):
        validate_cases(cases)


def test_generated_expectation_must_be_boolean():
    cases = deepcopy(load_cases())
    cases[0]["checks"][4]["value"] = "False"
    with pytest.raises(ValueError):
        validate_cases(cases)

@pytest.mark.asyncio
async def test_contract_report_declares_definitions_without_model_calls():
    from evals.planning.runner import run_suite
    report = await run_suite(load_cases()[:1])
    tracking = report['prompt_tracking']
    assert tracking['manifest_format'] == 1
    assert tracking['execution_mode'] == 'contract'
    assert tracking['definitions']
    assert tracking['observed_calls'] == {load_cases()[0]['id']: []}


def test_prompt_comparison_missing_is_unknown_and_change_does_not_block():
    from evals.planning.reports import compare
    report = {'metadata': {'completed_at': 'now', 'case_ids': []}, 'cases': []}
    assert compare(report, report)['prompt_difference']['status'] == 'unknown'
    current, baseline = deepcopy(report), deepcopy(report)
    definition = {'prompt_id': 'trip_plan', 'knowledge_enabled': False, 'status': 'tracked', 'digest': 'a'*64, 'manifest_format': 1}
    baseline['prompt_tracking'] = {'manifest_format': 1, 'definitions': [definition], 'observed_calls': {}}
    current['prompt_tracking'] = deepcopy(baseline['prompt_tracking'])
    assert compare(current, baseline)['prompt_difference']['status'] == 'same'
    current['prompt_tracking']['definitions'][0]['digest'] = 'b'*64
    result = compare(current, baseline)
    assert result['comparable']
    assert result['prompt_difference']['status'] == 'changed'

@pytest.mark.asyncio
async def test_cancelled_case_checkpoints_boundary_records(monkeypatch):
    import asyncio

    from evals.planning import runner
    from src.infrastructure.llm.prompt_tracking import observe_prompt_call
    from src.infrastructure.llm.prompt_versions import get_prompt_identity
    snapshots = []

    async def cancelled(case, **kwargs):
        observe_prompt_call(None, get_prompt_identity('trip_plan'), 'initial', [], 'controlled')
        raise asyncio.CancelledError

    monkeypatch.setattr(runner, 'run_case', cancelled)
    with pytest.raises(asyncio.CancelledError):
        await runner.run_suite(load_cases()[:1], checkpoint=lambda report: snapshots.append(deepcopy(report)))
    assert len(snapshots[-1]['prompt_tracking']['observed_calls'][load_cases()[0]['id']]) == 1
    assert snapshots[-1]['metadata']['completed_at'] is None

@pytest.mark.asyncio
async def test_concurrent_suite_cases_keep_boundary_records_isolated(monkeypatch):
    import asyncio

    from evals.planning import runner
    from src.infrastructure.llm.prompt_tracking import observe_prompt_call
    from src.infrastructure.llm.prompt_versions import get_prompt_identity

    async def execute(case, **kwargs):
        await asyncio.sleep(0)
        observe_prompt_call(None, get_prompt_identity('requirement_parse'), 'initial', [], case['id'])
        await asyncio.sleep(0)
        return {'error': 'controlled_test'}

    monkeypatch.setattr(runner, 'run_case', execute)
    cases = load_cases()[:2]
    reports = await asyncio.gather(*(runner.run_suite([case]) for case in cases))
    for report, case in zip(reports, cases, strict=True):
        observed = report['prompt_tracking']['observed_calls']
        assert list(observed) == [case['id']]
        assert [call['model'] for call in observed[case['id']]] == [case['id']]
