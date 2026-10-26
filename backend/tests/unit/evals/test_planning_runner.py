from copy import deepcopy

import pytest

from evals.planning.cases import load_cases
from evals.planning.reports import apply_reviews, compare, freeze_baseline, write_report
from evals.planning.runner import run_case, run_suite


async def test_contract_suite_executes_real_turns_and_tool_breaker():
    report = await run_suite(load_cases(), mode="contract")
    assert len(report["cases"]) == 8
    assert all(c["output"].get("plan") for c in report["cases"])
    multi = report["cases"][0]["output"]
    assert [t["generated"] for t in multi["turns"]] == [False, False, True]
    assert multi["generation_count"] == 1
    relative = report["cases"][4]["output"]
    assert relative["context"]["trip_summary"]["days"][1]["items"][0]["name"] == "佘山登山"
    assert report["cases"][-1]["output"]["mcp_calls"] == 2
    assert sum(d["fail"] for d in report["summary"].values()) == 0
    assert report["metadata"]["mode"] == "contract"


async def test_model_mode_preserves_actual_output_and_marks_tool_not_exercised(monkeypatch):
    from litellm import ModelResponse

    from src.infrastructure.llm import client

    calls = []
    case = load_cases()[-1]

    async def fake_chat(messages, **kwargs):
        calls.append(messages)
        if "旅行需求解析助手" in messages[0]["content"]:
            import json

            action = "confirm" if messages[-1]["content"] == "生成吧" else "supplement"
            response = deepcopy(case["turns"][0]["response"])
            response["action"] = action
            content = json.dumps(response, ensure_ascii=False)
        else:
            content = '{"days":[{"day_number":1,"date":"2027-04-10","items":[{"name":"豫园"}]}]}'
        return ModelResponse(choices=[{"message": {"role": "assistant", "content": content}}])

    monkeypatch.setattr(client, "llm_chat", fake_chat)
    output = await run_case(case, mode="model")
    assert output["quality_error"] == "invalid_plan"
    assert output["mcp_calls"] == 0
    assert len(calls) == 4  # 2 parsing + initial generation + validation retry
    assert "上海博物馆" in str(calls[2])


async def test_provider_failure_is_not_a_quality_failure(monkeypatch):
    from src.infrastructure.llm import client

    async def fail(*args, **kwargs):
        raise RuntimeError("Bearer secret-do-not-persist")

    monkeypatch.setattr(client, "llm_chat", fail)
    from uuid import uuid4

    from src.application.model_actor import model_actor
    with model_actor(uuid4()):
        report = await run_suite(load_cases()[:1], mode="model")
    assert report["cases"][0]["output"]["error"] == "llm_provider"
    assert all(s["status"] == "execution_error" for s in report["cases"][0]["scores"])
    assert "secret-do-not-persist" not in str(report)


async def test_reports_redact_outputs_and_keep_review_audit(tmp_path):
    report = await run_suite(load_cases(), mode="contract")
    report["cases"][0]["output"]["sensitive"] = "Bearer aaa.bbb.ccc a@example.com"
    path = tmp_path / "run.json"
    write_report(report, path)
    assert "aaa.bbb.ccc" not in path.read_text()
    assert "a@example.com" not in path.read_text()
    check = report["cases"][2]["scores"][-1]
    reviewed = apply_reviews(
        report,
        [
            {
                "case_id": "CS-01",
                "check_id": check["id"],
                "status": "fail",
                "reason": "每日没有休息时间",
            }
        ],
    )
    assert reviewed["cases"][2]["scores"][-1]["status"] == "fail"
    assert reviewed["cases"][2]["scores"][-1]["review"]["reason"] == "每日没有休息时间"
    with pytest.raises(ValueError):
        apply_reviews(
            report, [{"case_id": "missing", "check_id": "x", "status": "pass", "reason": "x"}]
        )
    with pytest.raises(ValueError, match="model"):
        freeze_baseline(reviewed)


async def test_baseline_requires_all_cases_reviewed_and_reports_config_differences():
    report = await run_suite(load_cases(), mode="contract")
    report["metadata"]["mode"] = "model"
    with pytest.raises(ValueError, match="review"):
        freeze_baseline(report)
    reviews = [
        {"case_id": c["id"], "check_id": s["id"], "status": "pass", "reason": "符合案例锚点"}
        for c in report["cases"]
        for s in c["scores"]
        if s["status"] == "needs_review"
    ]
    ready = apply_reviews(report, reviews)
    baseline = freeze_baseline(ready)
    current = deepcopy(ready)
    current["cases"][0]["scores"][0]["status"] = "fail"
    diff = compare(current, baseline)
    assert diff["comparable"] is True
    assert diff["changes"][0]["case_id"] == "MT-01"
    current["metadata"]["model"]["temperature"] = 0
    assert compare(current, baseline)["comparable"] is False


async def test_cookie_redaction_preserves_valid_report_json(tmp_path):
    import json

    report = await run_suite(load_cases()[:1])
    report["cases"][0]["output"]["secret"] = "Cookie: sid=private-value"
    path = tmp_path / "run.json"
    write_report(report, path)
    saved = json.loads(path.read_text())
    assert saved["cases"][0]["output"]["secret"] == "[REDACTED]"


async def test_fault_condition_not_reached_is_not_pass_even_for_invalid_plan():
    from evals.planning.scoring import score_case

    case = {"checks": [{"id": "tool", "dimension": "mcp", "kind": "mcp_called"}]}
    assert (
        score_case(case, {"quality_error": "invalid_plan", "mcp_calls": 0})[0]["status"]
        == "not_exercised"
    )


async def test_reviewable_markdown_includes_actual_plan_and_pending_template(tmp_path):
    import json

    report = await run_suite(load_cases()[2:3])
    path = tmp_path / "run.json"
    write_report(report, path)
    assert "上海科技馆" in path.with_suffix(".md").read_text()
    reviews = json.loads(path.with_suffix(".reviews.json").read_text())
    assert reviews == [{"case_id": "CS-01", "check_id": "rest", "status": None, "reason": ""}]


async def test_frozen_report_has_no_review_template_even_when_overwriting_pending_report(tmp_path):
    report = await run_suite(load_cases()[2:3])
    report["metadata"]["mode"] = "model"
    path = tmp_path / "baseline.json"
    write_report(report, path)
    assert path.with_suffix(".reviews.json").exists()
    with pytest.raises(ValueError, match="review"):
        freeze_baseline(report)

    reviewed = apply_reviews(
        report,
        [{"case_id": "CS-01", "check_id": "rest", "status": "pass", "reason": "休息充分"}],
    )
    frozen = freeze_baseline(reviewed)
    write_report(frozen, path)
    assert path.exists()
    assert path.with_suffix(".md").exists()
    assert not path.with_suffix(".reviews.json").exists()

    fresh_path = tmp_path / "fresh-baseline.json"
    write_report(frozen, fresh_path)
    assert not fresh_path.with_suffix(".reviews.json").exists()


async def test_partial_checkpoint_is_saved_but_cannot_be_frozen():
    snapshots = []
    report = await run_suite(load_cases()[:2], checkpoint=lambda r: snapshots.append(deepcopy(r)))
    assert len(snapshots[0]["cases"]) == 1
    assert snapshots[0]["metadata"]["completed_at"] is None
    assert report["metadata"]["completed_at"] is not None
    partial = snapshots[0]
    partial["metadata"]["mode"] = "model"
    with pytest.raises(ValueError, match="complete"):
        freeze_baseline(partial)


async def test_report_redacts_assignment_keys_and_structured_credentials(tmp_path):
    import json

    report = await run_suite(load_cases()[:1])
    report["cases"][0]["output"]["unexpected"] = {
        "description": "api_key=sk-exampleabcdef password=hunter2",
        "token": "secret-token",
        "apiKey": "private-api-key",
    }
    path = tmp_path / "run.json"
    write_report(report, path)
    saved = path.read_text() + path.with_suffix(".md").read_text()
    assert all(
        secret not in saved
        for secret in ["sk-exampleabcdef", "hunter2", "secret-token", "private-api-key"]
    )
    assert json.loads(path.read_text())["cases"][0]["output"]["unexpected"]["token"] == "[REDACTED]"


async def test_incomplete_checkpoint_cannot_be_compared_to_complete_results():
    report = await run_suite(load_cases())
    partial = deepcopy(report)
    partial["cases"] = partial["cases"][:1]
    partial["metadata"]["completed_at"] = None
    result = compare(partial, report)
    assert result["comparable"] is False
    assert "result_checks" in result["condition_differences"]


async def test_model_run_overrides_request_timeout_and_records_effective_config(monkeypatch):
    import json

    from litellm import ModelResponse

    from src.infrastructure.llm import client

    captured = []
    case = load_cases()[0]
    n = 0

    async def completion(**kwargs):
        nonlocal n
        captured.append(kwargs["timeout"])
        if "旅行需求解析助手" in kwargs["messages"][0]["content"]:
            response = case["turns"][n]["response"]
            n += 1
        else:
            response = case["plan"]
        return ModelResponse(
            choices=[{"message": {"role": "assistant", "content": json.dumps(response)}}]
        )

    monkeypatch.setattr(client, "acompletion", completion)
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from src.application.model_actor import model_actor
    monkeypatch.setattr(client, "get_model_quota", lambda: AsyncMock())
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def permit(_kind):
        yield

    monkeypatch.setattr(client, "external_permit", permit)
    monkeypatch.setattr(client, "get_model_client", lambda: None)
    with model_actor(uuid4()):
        report = await run_suite([case], mode="model", request_timeout_seconds=45)
    assert captured == [45, 45, 45, 45]
    assert report["metadata"]["model"]["timeout_seconds"] == 45
    assert report["cases"][0]["output"]["plan"]
    with pytest.raises(ValueError):
        await run_suite([case], request_timeout_seconds=0)
