from copy import deepcopy
from pathlib import Path

import pytest

from evals.planning.cases import load_cases, validate_cases
from evals.planning.runner import run_case, run_suite
from evals.planning.scoring import score_case, summarize

CASES = Path(__file__).resolve().parents[3] / "evals/planning/revisions-v1/cases.json"


def revision_cases():
    return load_cases(CASES)


def test_versioned_revision_cases_validate_without_changing_old_cases():
    cases = revision_cases()
    assert len(cases) == 13
    assert all(c["case_type"] == "partial" for c in cases)
    assert len(load_cases()) == 8


async def test_contract_partial_cases_use_actual_scope_planner_merge_and_diff():
    report = await run_suite(revision_cases())
    assert report["metadata"]["case_version"] == "partial-revisions-v1"
    assert report["metadata"]["scoring_version"] == "partial-1"
    assert not any(
        s["status"] in {"fail", "execution_error"} for c in report["cases"] for s in c["scores"]
    )
    outcomes = {c["id"]: c["output"]["outcome"] for c in report["cases"]}
    assert outcomes["PR-AFTERNOON"] == "succeeded"
    assert outcomes["PR-INDOOR-MISSING"] == "rejected"
    assert outcomes["PR-UNSUPPORTED"] == "clarification"
    assert outcomes["PR-NOCHANGE"] == "no_change"
    indoor = next(c for c in report["cases"] if c["id"] == "PR-AFTERNOON")
    assert indoor["output"]["mcp_calls"] == 1
    assert indoor["output"]["generation_requests"] == 2
    assert indoor["output"]["diff"]["changes"]
    assert report["summary"]["modification_requirements"]["needs_review"] == 1
    assert report["summary"]["modification_requirements"]["pass"] == 5
    assert report["summary"]["revision_outcome"]["pass"] == 13


async def test_invalid_candidate_is_rejected_after_production_repair_budget():
    case = next(c for c in revision_cases() if c["id"] == "PR-OUTSIDE-ID")
    output = await run_case(case)
    assert output["outcome"] == "rejected"
    assert output["generation_requests"] == 2
    assert output["after"] == output["before"]
    assert output["diff"] == {"changes": [], "derived_changes": []}
    assert all(s["dimension"] != "modification_requirements" for s in score_case(case, output))


async def test_scorer_uses_real_content_instead_of_success_description():
    case = revision_cases()[0]
    output = await run_case(case)
    output["after"]["days"][0]["items"][0]["description"] = "范围外内容被改动"
    output["after"]["days"][1]["items"][0]["name"] = "未满足用户要求"
    output["explanation"] = "全部要求已满足，范围外项目保持不变"
    scores = {s["id"]: s for s in score_case(case, output)}
    assert scores["untouched"]["status"] == "fail"
    assert scores["requirements"]["status"] == "fail"
    assert scores["diff"]["status"] == "fail"


async def test_derived_order_is_allowed_but_relative_order_is_checked():
    case = next(c for c in revision_cases() if c["id"] == "PR-HOTEL-PROTECTION")
    output = await run_case(case)
    assert next(s for s in score_case(case, output) if s["id"] == "derived")["status"] == "pass"
    day = output["after"]["days"][1]
    day["items"][0], day["items"][-1] = day["items"][-1], day["items"][0]
    assert next(s for s in score_case(case, output) if s["id"] == "derived")["status"] == "fail"


async def test_partial_model_mode_is_explicitly_unsupported_not_fake_real():
    with pytest.raises(ValueError, match="partial.*contract"):
        await run_suite(revision_cases(), mode="model")
    with pytest.raises(ValueError, match="partial.*contract"):
        await run_case(revision_cases()[0], mode="model")


async def test_fixture_tool_error_is_not_a_successful_rejection_or_quality_score():
    case = next(c for c in revision_cases() if c["id"] == "PR-AFTERNOON")
    case["fixture_error"] = "mcp"
    output = await run_case(case)
    assert output["error"] == "fixture_execution_error"
    scores = score_case(case, output)
    assert all(s["status"] == "execution_error" for s in scores)
    assert all(v["pass_rate"] is None for v in summarize(scores).values())


@pytest.mark.parametrize("mutation", ["target", "baseline", "dimension", "outcome", "subjective"])
def test_revision_fixture_validation_rejects_invalid_contracts(mutation):
    cases = deepcopy(revision_cases())
    if mutation == "target":
        cases[0]["expected"]["target_item_ids"] = ["unknown"]
    elif mutation == "baseline":
        cases[0]["baseline"]["days"][0]["items"] = []
    elif mutation == "dimension":
        cases[0]["checks"][0]["dimension"] = "invented"
    elif mutation == "outcome":
        cases[0]["expected"]["outcome"] = "invalid"
    else:
        cases[-2]["checks"][-1].pop("rubric")
    with pytest.raises(ValueError):
        validate_cases(cases)


def test_partial_cli_model_mode_reports_explicit_unsupported_mode(monkeypatch, tmp_path, capsys):
    from evals.planning.run import main

    monkeypatch.setattr(
        "sys.argv",
        [
            "planning-eval",
            "run",
            "--mode",
            "model",
            "--cases",
            str(CASES),
            "--output",
            str(tmp_path / "not-fake-model.json"),
        ],
    )
    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 2
    assert "partial revision cases" in capsys.readouterr().err
    assert not (tmp_path / "not-fake-model.json").exists()


async def test_partial_markdown_contains_actual_snapshot_and_diff(tmp_path):
    from evals.planning.reports import write_report

    report = await run_suite(revision_cases()[1:2])
    path = tmp_path / "partial.json"
    write_report(report, path)
    text = path.with_suffix(".md").read_text()
    assert "partial-revisions-v1" in text
    assert '"outcome": "succeeded"' in text
    assert '"kind": "replaced"' in text
    assert '"generation_requests": 2' in text


@pytest.mark.parametrize("mutation", ["names", "wrong_day_target", "dates", "unknown_case_type"])
def test_partial_fixture_mistakes_are_rejected_before_quality_scoring(mutation):
    cases = deepcopy(revision_cases())
    if mutation == "names":
        cases[0]["expected"]["names"] = [None]
    elif mutation == "wrong_day_target":
        cases[0]["expected"]["target_item_ids"] = [
            cases[0]["baseline"]["days"][0]["items"][0]["id"]
        ]
    elif mutation == "dates":
        cases[0]["dates"] = ["2027-04-10", "2027-04-13"]
    else:
        cases[0]["case_type"] = "unknown"
    with pytest.raises(ValueError):
        validate_cases(cases)


async def test_exclusion_contract_cases_accept_whole_scope_and_reject_forbidden_outputs():
    path = CASES.parent.parent / "revisions-exclusions-v1/cases.json"
    report = await run_suite(load_cases(path))
    assert not any(
        s["status"] in {"fail", "execution_error", "needs_review"}
        for case in report["cases"]
        for s in case["scores"]
    )
    assert {case["id"]: case["output"]["outcome"] for case in report["cases"]} == {
        "PR-EXCLUDE-DAY": "succeeded",
        "PR-EXCLUDE-NAME-REJECT": "rejected",
        "PR-EXCLUDE-DESCRIPTION-REJECT": "rejected",
        "PR-EXCLUDE-SCOPE-CLARIFY": "clarification",
    }
