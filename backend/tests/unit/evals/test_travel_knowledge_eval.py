from datetime import date

import pytest

from evals.travel_knowledge.scoring import citation_metrics, retrieval_metrics, semantic_metrics


@pytest.mark.asyncio
@pytest.mark.parametrize(('visit_date', 'start', 'end', 'allowed'), [
    ('2026-12-02', '16:00', '17:00', True),
    ('2026-12-03', '14:00', '15:00', True),
    ('2026-12-03', '15:00', '16:00', True),
    ('2026-12-03', '15:30', '16:30', False),
    ('2026-12-03', '16:00', '17:00', False),
    ('2026-12-04', '16:00', '17:00', True),
    ('2027-12-03', '16:00', '17:00', True),
])
async def test_shuzhuang_temporary_closure_only_applies_to_the_announced_day(visit_date, start, end, allowed):
    from evals.travel_knowledge.runner import SnapshotRetriever
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    from src.infrastructure.llm.schemas import TripPlan

    retriever = SnapshotRetriever()
    rows = await retriever.retrieve('厦门', ['菽庄花园'], '游览菽庄花园', date.fromisoformat(visit_date))
    assert any(row['source_id'] == 'shuzhuang-2026-12-03-early-closure' for row in rows) == (visit_date == '2026-12-03')
    guide = next(row for row in rows if row['source_id'] == 'shuzhuang-guide')
    result = TripPlan.model_validate({'days': [{'date': visit_date, 'items': [{
        'name': '菽庄花园', 'start_time': start, 'end_time': end, 'citation_ids': [guide['citation_id']],
    }]}]})
    errors = validate_knowledge(result, KnowledgeBundle({visit_date: rows}), '')
    if allowed:
        assert errors == []
    else:
        assert errors and all('关闭时间16:00' in error for error in errors)


def test_retrieval_counts_recall_and_rank_without_rewarding_duplicates():
    score = retrieval_metrics(["noise", "a", "a", "b"], ["a", "b"], k=3)
    assert score["recall_at_k"] == 0.5
    assert score["mrr"] == 0.5


def test_citation_validity_requires_used_evidence_and_allowed_source():
    result = citation_metrics(["a", "forged"], {"a": "s1"}, ["s1"])
    assert result["citation_validity"] == 0.5
    assert citation_metrics([], {"a": "s1"}, ["s1"])["citation_validity"] is None


def test_semantic_metrics_require_human_review():
    assert semantic_metrics(None) == {
        "groundedness": None,
        "unsupported_claim_rate": None,
        "review_status": "pending_human_review",
    }
    result = semantic_metrics([True, False, True])
    assert result["groundedness"] == pytest.approx(2 / 3)
    assert result["unsupported_claim_rate"] == pytest.approx(1 / 3)


def test_case_inventory_has_fixed_splits_and_manual_review_pending():
    import json
    from pathlib import Path

    cases = json.loads(
        (Path(__file__).resolve().parents[3] / "evals/travel_knowledge/cases.json").read_text()
    )["cases"]
    assert len(cases) == 60
    assert len({case["case_id"] for case in cases}) == 60
    assert sum(case["split"] == "dev" for case in cases) == 40
    assert sum(case["split"] == "holdout" for case in cases) == 20
    assert sum(case["kind"] == "planning" for case in cases) == 20
    assert all(case["human_review_status"] == "pending" for case in cases)


def test_report_marks_missing_prediction_and_semantic_review_pending():
    from evals.travel_knowledge.run import evaluate

    case = {"case_id": "c1", "expected_source_ids": ["s1"]}
    report = evaluate([case], {})
    assert report["cases"][0]["status"] == "not_run"
    assert report["cases"][0]["groundedness"] is None


@pytest.mark.asyncio
async def test_contract_executes_real_graph_and_rejects_monday_closure():
    import json
    from pathlib import Path

    from evals.travel_knowledge.runner import run_planning_case

    cases = json.loads(
        (Path(__file__).resolve().parents[3] / "evals/travel_knowledge/cases.json").read_text()
    )["cases"]
    output = await run_planning_case(next(c for c in cases if c["case_id"] == "knowledge-041"))
    assert output["execution_route"] == "graph.plan_itinerary"
    assert output["outcome"] == "validation_rejected"
    assert output["llm_calls"] >= 1
    assert any("闭馆" in error for error in output["validation_errors"])


def test_hit_at_k_is_any_relevant_hit_and_unanswerable_is_unscored():
    poor_order = retrieval_metrics(["noise", "a"], ["a", "b"], k=5)
    good_order = retrieval_metrics(["a", "noise"], ["a", "b"], k=5)
    assert poor_order["hit_at_k"] == good_order["hit_at_k"] == 1.0
    assert poor_order["recall_at_k"] == good_order["recall_at_k"] == 0.5
    assert poor_order["hit_at_1"] == 0.0 and good_order["hit_at_1"] == 1.0
    miss = retrieval_metrics(["noise"], ["a"], k=5)
    assert miss["hit_at_k"] == miss["hit_at_1"] == 0.0
    unanswerable = retrieval_metrics([], [], k=5)
    assert unanswerable["hit_at_1"] is None
    assert unanswerable["hit_at_k"] is None
    assert unanswerable["recall_at_k"] is None


@pytest.mark.asyncio
async def test_strategy_comparison_records_disabled_as_not_run(monkeypatch):
    from evals.travel_knowledge.runner import compare_retrieval
    from src.infrastructure.knowledge import retrieval

    monkeypatch.setattr(retrieval, "get_knowledge_retriever", lambda: None)
    rows = await compare_retrieval({"case_id": "c", "query": "厦博", "expected_source_ids": []})
    assert {r["strategy"] for r in rows} == {"keyword", "vector", "hybrid"}
    assert all(r["status"] == "not_run" and r["usage"]["provider_tokens"] is None for r in rows)


@pytest.mark.asyncio
async def test_contract_baseline_uses_same_input_without_knowledge():
    import json
    from pathlib import Path

    from evals.travel_knowledge.runner import run_planning_case

    cases = json.loads(
        (Path(__file__).resolve().parents[3] / "evals/travel_knowledge/cases.json").read_text()
    )["cases"]
    result = await run_planning_case(
        next(c for c in cases if c["case_id"] == "knowledge-041"), knowledge_enabled=False
    )
    assert result["outcome"] == "plan_returned"
    assert result["knowledge_enabled"] is False
    assert result["evidence_sources"] == {}
    assert result["latency_ms"] >= 0


@pytest.mark.asyncio
async def test_strategy_comparison_scores_actual_outputs_and_latency(monkeypatch):
    from evals.travel_knowledge.runner import compare_retrieval
    from src.infrastructure.knowledge import retrieval

    class FixedRetriever:
        async def retrieve(self, destination, names, query, visit_date=None, strategy="hybrid"):
            return [
                {
                    "source_id": "expected" if strategy == "hybrid" else "noise",
                    "retrieval_mode": strategy,
                }
            ]

    monkeypatch.setattr(retrieval, "get_knowledge_retriever", FixedRetriever)
    rows = await compare_retrieval(
        {"case_id": "c", "query": "厦博", "expected_source_ids": ["expected"]}
    )
    assert [r["hit_at_k"] for r in rows] == [0.0, 0.0, 1.0]
    assert all(r["latency_ms"] >= 0 for r in rows)
    assert [r["actual_modes"] for r in rows] == [["keyword"], ["vector"], ["hybrid"]]


@pytest.mark.asyncio
async def test_model_mode_without_configuration_is_explicitly_not_run(monkeypatch):
    from evals.travel_knowledge.runner import run_planning_case
    from src.infrastructure.config import settings

    monkeypatch.setattr(settings, "llm_api_key", "")
    result = await run_planning_case({"case_id": "c"}, mode="model")
    assert result["outcome"] == "not_run"
    assert result["reason"] == "model_provider_unconfigured"
    assert result["llm_calls"] == 0


def test_comparison_summary_never_turns_not_run_into_zero_quality():
    from evals.travel_knowledge.scoring import summarize_retrieval

    summary = summarize_retrieval(
        [
            {"strategy": "vector", "status": "not_run"},
            {
                "strategy": "hybrid",
                "status": "scored",
                "actual_modes": ["hybrid"],
                "hit_at_k": 1.0,
                "recall_at_k": 0.5,
                "mrr": 0.5,
                "latency_ms": 12.0,
                "usage": {"provider_tokens": None},
            },
        ]
    )
    assert summary["vector"]["hit_at_5"] is None
    assert summary["vector"]["not_run"] == 1
    assert summary["hybrid"]["hit_at_5"] == 1.0
    assert summary["hybrid"]["provider_tokens"] is None


@pytest.mark.asyncio
async def test_retrieval_usage_and_empty_fallback_mode_come_from_production_stats(monkeypatch):
    from evals.travel_knowledge.runner import run_retrieval_case
    from src.infrastructure.knowledge import retrieval

    class UnavailableVector:
        def __init__(self):
            self.last_retrieval_stats = {
                "retrieval_mode": "vector_unavailable",
                "provider_requests": 1,
                "provider_tokens": 17,
                "provider_cost": None,
            }

        async def retrieve(self, *args, **kwargs):
            return []

    monkeypatch.setattr(retrieval, "get_knowledge_retriever", UnavailableVector)
    row = await run_retrieval_case(
        {"case_id": "c", "query": "厦博", "expected_source_ids": ["museum-main-hours"]},
        strategy="vector",
    )
    assert row["usage"]["provider_tokens"] == 17
    assert row["actual_modes"] == ["vector_unavailable"]
    assert row["usage"]["provider_cost"] is None


def test_retrieval_summary_exposes_metric_denominator_and_unscored_negatives():
    from evals.travel_knowledge.scoring import summarize_retrieval
    rows = [
        {'strategy': 'hybrid', 'status': 'scored', 'actual_modes': ['hybrid'],
         **retrieval_metrics(['unrelated', 'target'], ['target'])},
        {'strategy': 'hybrid', 'status': 'scored', 'actual_modes': ['hybrid'],
         'retrieved_source_ids': ['nearby'], **retrieval_metrics(['nearby'], [])},
        {'strategy': 'hybrid', 'status': 'scored', 'actual_modes': ['hybrid'],
         'retrieved_source_ids': [], **retrieval_metrics([], [])},
        {'strategy': 'hybrid', 'status': 'not_run'},
    ]
    summary = summarize_retrieval(rows)['hybrid']
    assert summary['retrieval_metric_case_count'] == 1
    assert summary['hit_at_1'] == 0.0 and summary['hit_at_5'] == 1.0
    assert summary['scored_without_retrieval_target'] == 2
    assert summary['no_target_candidate_observations'] == 2
    assert summary['no_target_with_candidates'] == 1
    assert summary['scored'] == 3

@pytest.mark.asyncio
async def test_suite_tracks_actual_boundaries_separately_by_knowledge_configuration(monkeypatch):
    from evals.travel_knowledge import runner
    from src.infrastructure.llm.prompt_tracking import observe_prompt_call
    from src.infrastructure.llm.prompt_versions import get_prompt_identity

    async def execute(case, *, knowledge_enabled, **kwargs):
        observe_prompt_call(None, get_prompt_identity('trip_plan', knowledge_enabled=knowledge_enabled),
                            'initial', [], 'controlled')
        return {'case_id': case['case_id']}

    monkeypatch.setattr(runner, 'run_planning_case', execute)
    report = await runner.run_suite([{'case_id': 'c', 'kind': 'planning'}], mode='contract', knowledge_mode='compare')
    calls = report['prompt_tracking']['observed_calls']
    assert calls['c:knowledge=True'][0]['knowledge_enabled'] is True
    assert calls['c:knowledge=False'][0]['knowledge_enabled'] is False
    assert all(row[0]['call_index'] == 1 for row in calls.values())
