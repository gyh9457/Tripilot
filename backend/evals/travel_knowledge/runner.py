"""Execute production graph with explicit external-boundary fixtures, or real model mode."""

import hashlib
import json
from contextlib import ExitStack, asynccontextmanager
from copy import deepcopy
from datetime import UTC, date, datetime
from math import isfinite
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from evals.prompt_tracking import new_tracking
from src.infrastructure.llm.prompt_tracking import collect_prompt_calls

from .audit import CandidateAudit, bounded_record, redact_values

CORPUS = Path(__file__).resolve().parents[2] / "knowledge/xiamen/sources"
DEFAULT_RETRIEVAL_DATE = date(2026, 10, 20)


def evaluation_metadata(*, retrieval_date: date = DEFAULT_RETRIEVAL_DATE) -> dict:
    from src.infrastructure.config import settings

    backend = CORPUS.parents[2]
    code_files = sorted((backend / 'src').rglob('*.py')) + sorted((backend / 'evals/travel_knowledge').glob('*.py'))
    return {
        "code_content_digest": hashlib.sha256(b''.join(
            str(path.relative_to(backend)).encode() + b'\0' + path.read_bytes() for path in code_files)).hexdigest(),
        "code_digest_scope": "backend/src/**/*.py and evals/travel_knowledge/*.py working tree content",
        "source_versions": {path.stem: json.loads(path.read_text()).get('version') for path in sorted(CORPUS.glob('*.json'))},
        "corpus_file_digest": hashlib.sha256(
            b"".join(path.read_bytes() for path in sorted(CORPUS.glob("*.json")))
        ).hexdigest(),
        "embedding_model": settings.embedding_model,
        "embedding_provider": settings.embedding_provider,
        "chat_model": settings.llm_model,
        "model_timeout_seconds": settings.model_timeout_seconds,
        "embedding_timeout_seconds": settings.embedding_timeout_seconds,
        "planning_job_timeout_seconds": settings.planning_job_timeout_seconds,
        "embedding_dimensions": settings.embedding_dimensions,
        "embedding_index_version": settings.embedding_index_version,
        "rrf_k": 60,
        "top_k": 5,
        "candidates": 20,
        "visit_date_for_retrieval": retrieval_date.isoformat(),
    }


class SnapshotRetriever:
    """Contract fixture: exact place filter, not a measured pgvector retrieval system."""

    def __init__(self):
        self.sources = [json.loads(path.read_text()) for path in sorted(CORPUS.glob("*.json"))]
        self.returned = {}

    async def retrieve(self, destination, names, query, visit_date=None):
        from src.infrastructure.knowledge.retrieval import applicable, resolve_places

        scope = resolve_places(destination, names)
        rows = []
        for source in self.sources:
            if source["place_id"] not in scope:
                continue
            valid_from = date.fromisoformat(source["valid_from"]) if source.get("valid_from") else None
            valid_until = date.fromisoformat(source["valid_until"]) if source.get("valid_until") else None
            if not applicable(valid_from, valid_until, visit_date):
                continue
            from src.infrastructure.knowledge.importer import prepare_source

            version = prepare_source(source)["version"]
            identifier = f"{source['source_id']}:{version[:12]}:p001:bge-m3-v1"
            row = {
                "citation_id": identifier,
                "source_id": source["source_id"],
                "attraction_id": source["place_id"],
                "title": source["title"],
                "publisher": source["publisher"],
                "url": source["url"],
                "version": version,
                "paragraph_id": "p001",
                "excerpt": source["text"],
                "facts": source["facts"],
                "official_updated_at": source["published_at"],
                "retrieval_mode": "contract_snapshot_fixture",
            }
            rows.append(row)
            self.returned[identifier] = row
        return rows


async def run_planning_case(
    case: dict, *, mode: str = "contract", knowledge_enabled: bool = True,
    map_mode: str = 'fixed_unavailable',
) -> dict:
    from litellm import ModelResponse

    from src.domain.entities.trip import Trip
    from src.domain.services.itinerary_revision import RevisionValidationError, snapshot_trip
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.planning_context import PlanningContext
    from src.infrastructure.llm import graph, knowledge

    if mode not in {"contract", "model"}:
        raise ValueError("planning mode must be contract or model")
    if map_mode not in {'fixed_unavailable', 'live'}:
        raise ValueError('Unknown map mode')
    from src.infrastructure.config import settings

    expected_clarification = case.get("execution_fixture", {}).get('preflight_expected_reply')
    if mode == "model" and expected_clarification is None and not (
        settings.llm_model and settings.llm_base_url and settings.llm_api_key
    ):
        return {
            "case_id": case["case_id"],
            "mode": mode,
            "outcome": "not_run",
            "reason": "model_provider_unconfigured",
            "llm_calls": 0,
            "latency_ms": None,
            "usage": {"provider_tokens": None, "provider_cost": None, "status": "unavailable"},
            "semantic_review_status": "pending_human_review",
            "groundedness": None,
            "unsupported_claim_rate": None,
        }
    fixture = case["execution_fixture"]
    day = date.fromisoformat(fixture["date"])
    trip = Trip(uuid4(), Destination("厦门", "中国"), DateRange(day, date.fromisoformat(fixture.get('end_date', fixture['date']))))
    from src.domain.value_objects.requirement import ParsedRequirement
    requirement = ParsedRequirement(trip.destination, trip.date_range, trip.preferences,
        travelers=fixture.get('travelers', []), constraints=fixture.get('constraints', []),
        must_visit=fixture.get('must_visit', []))
    if fixture.get("saved_items"):
        from datetime import time

        from src.domain.entities.trip import Day, TripItem, TripStatus
        from src.domain.value_objects.time_slot import TimeSlot
        trip.status = TripStatus.GENERATED
        trip.days = [Day(day_number=1, date=day, items=[TripItem(
            name=item['name'], description=item.get('description', ''),
            time_slot=TimeSlot(time.fromisoformat(item['start_time']), time.fromisoformat(item['end_time'])),
            knowledge_evidence=deepcopy(item.get('knowledge_evidence', [])),
            knowledge_unknowns=item.get('knowledge_unknowns', [])) for item in fixture.get('saved_items', [])])]
    context = PlanningContext((), case["query"], snapshot_trip(trip) if trip.days else None, requirement=requirement)
    scenario = fixture.get('scenario', 'partial_revision' if case['case_id'] == 'knowledge-060' else 'initial')
    audit = CandidateAudit()
    retrieval_observations = []
    snapshots = SnapshotRetriever()
    actual_evidence = {}
    original_retriever_factory = knowledge.get_knowledge_retriever

    class ObservedRetriever:
        def __init__(self, retriever):
            self.retriever = retriever

        async def retrieve(self, *args, **kwargs):
            try:
                rows = await self.retriever.retrieve(*args, **kwargs)
            except Exception as exc:
                retrieval_observations.append({'error_type': type(exc).__name__, 'status': 'failed_usage_unavailable'})
                raise
            stats = getattr(self.retriever, 'last_retrieval_stats', None)
            retrieval_observations.append({key: stats.get(key) for key in (
                'provider_requests', 'provider_tokens', 'provider_cost', 'retrieval_mode')}
                if isinstance(stats, dict) else {'status': 'unavailable'})
            actual_evidence.update({row['citation_id']: row for row in rows})
            return rows

    def observed_retriever():
        retriever = original_retriever_factory()
        return ObservedRetriever(retriever) if retriever is not None else None
    source = next(
        (s for s in snapshots.sources if s["source_id"] in case["expected_source_ids"]),
        snapshots.sources[0],
    )
    name = fixture.get("name", knowledge.PLACES[source["place_id"]][0])
    from src.infrastructure.knowledge.importer import prepare_source

    version = prepare_source(source)["version"]
    identifier = f"{source['source_id']}:{version[:12]}:p001:bge-m3-v1"
    payload = {
        "days": [
            {
                "date": day.isoformat(),
                "items": [
                    {
                        "name": name,
                        "start_time": fixture["start_time"],
                        "end_time": fixture["end_time"],
                        "citation_ids": fixture.get("citation_ids", [identifier]),
                    }
                ],
            }
        ]
    }
    if fixture.get('scripted_payload') is not None:
        payload = deepcopy(fixture['scripted_payload'])
    calls = 0
    observed_usage = []
    original_chat = graph.client.llm_chat

    async def tracked_chat(messages, **kwargs):
        nonlocal calls
        calls += 1
        response = await original_chat(messages, **kwargs)
        usage = getattr(response, "usage", None)
        if usage is not None:
            observed_usage.append(
                usage.model_dump() if hasattr(usage, "model_dump") else dict(usage)
            )
        return response

    async def chat(messages, **kwargs):
        nonlocal calls
        calls += 1
        return ModelResponse(
            choices=[{"message": {"role": "assistant", "content": json.dumps(payload)}}]
        )

    @asynccontextmanager
    async def no_map():
        yield None

    started = perf_counter()
    result = {
        "case_id": case["case_id"],
        "knowledge_enabled": knowledge_enabled,
        "map_mode": 'fixed_unavailable' if mode == 'contract' else map_mode,
        "usage": {
            "provider_tokens": None,
            "provider_cost": None,
            "status": "unavailable" if mode == "model" else "scripted_no_provider_call",
        },
        "mode": mode,
        "execution_route": "graph.plan_itinerary",
        "intended_scenario": scenario,
        "api_publication_exercised": False,
        "parser_exercised": False,
        "declared_inputs": deepcopy(fixture),
        "semantic_review_status": "pending_human_review",
        "groundedness": None,
        "unsupported_claim_rate": None,
    }
    if trip.days:
        result["original_plan"] = snapshot_trip(trip)
    original_validate = graph._validate

    async def observed_validate(state):
        candidate = state.get('plan')
        before = candidate.model_dump() if candidate is not None else None
        update = await original_validate(state)
        audit.record(candidate.model_dump() if candidate is not None else None,
                     update.get('errors', state.get('errors', [])), stage='graph._validate', input_candidate=before)
        return update

    from src.infrastructure.llm import revision_planner
    original_knowledge_validation = revision_planner.validate_knowledge
    original_merge = revision_planner.merge_revision

    def observed_revision_knowledge(plan, *args, **kwargs):
        before = plan.model_dump()
        errors = original_knowledge_validation(plan, *args, **kwargs)
        audit.record(plan.model_dump(), errors, stage='revision.validate_knowledge', input_candidate=before)
        return errors

    def observed_merge(trip, scope, candidates, **kwargs):
        try:
            merged = original_merge(trip, scope, candidates, **kwargs)
        except RevisionValidationError as exc:
            audit.record({'items': candidates}, [str(exc)], stage='revision.merge_revision')
            raise
        audit.record({'items': candidates}, [], stage='revision.merge_revision')
        return merged

    with ExitStack() as stack:
        stack.enter_context(patch.object(graph, '_validate', observed_validate))
        stack.enter_context(patch.object(graph, '_GRAPH', graph.build_graph()))
        stack.enter_context(patch.object(revision_planner, 'validate_knowledge', observed_revision_knowledge))
        stack.enter_context(patch.object(revision_planner, 'merge_revision', observed_merge))
        if mode == "contract":
            stack.enter_context(
                patch.object(
                    knowledge,
                    "get_knowledge_retriever",
                    lambda: snapshots if knowledge_enabled else None,
                )
            )
            stack.enter_context(patch.object(graph.client, "llm_chat", chat))
            stack.enter_context(patch.object(graph.amap_bridge, "open_session", no_map))
        if mode == "model":
            stack.enter_context(patch.object(graph.client, "llm_chat", tracked_chat))
            if map_mode == 'fixed_unavailable':
                stack.enter_context(patch.object(graph.amap_bridge, 'open_session', no_map))
            if knowledge_enabled:
                stack.enter_context(patch.object(knowledge, 'get_knowledge_retriever', observed_retriever))
        if not knowledge_enabled and mode == "model":
            stack.enter_context(patch.object(knowledge, "get_knowledge_retriever", lambda: None))
        try:
            if expected_clarification is not None:
                result['execution_route'] = 'KnowledgeExplainer.preflight'
                before = snapshot_trip(trip)
                reply = await knowledge.KnowledgeExplainer().preflight(requirement, trip if trip.days else None)
                unchanged = before == snapshot_trip(trip)
                result.update(clarification=reply, snapshot_unchanged=unchanged)
                errors = []
                if knowledge_enabled:
                    if not reply or not all(text in reply for text in expected_clarification):
                        errors.append('Preflight omitted the expected clarification')
                    evidence = snapshots.returned if mode == 'contract' else actual_evidence
                    if not set(case['expected_source_ids']) <= {row['source_id'] for row in evidence.values()}:
                        errors.append('Preflight did not retrieve the expected sources')
                elif reply is not None:
                    errors.append('Preflight unexpectedly returned a clarification with knowledge disabled')
                if not unchanged or calls:
                    errors.append('Preflight changed the itinerary or called the chat model')
                if errors:
                    result.update(outcome='preflight_expectation_failed', validation_errors=errors)
                else:
                    result['outcome'] = 'clarification_returned' if knowledge_enabled else 'preflight_continues'
            elif scenario == 'explanation':
                before = snapshot_trip(trip)
                result['execution_route'] = 'KnowledgeExplainer.explain'
                explanation = await knowledge.KnowledgeExplainer().explain(trip, case['query'])
                after = snapshot_trip(trip)
                result.update(outcome='explanation_returned', explanation=explanation,
                              original_plan=before, plan=after, snapshot_unchanged=before == after)
                actual_evidence.update({row['citation_id']: row for d in trip.days for item in d.items for row in item.knowledge_evidence})
            elif scenario == 'partial_revision':
                from datetime import time

                from src.domain.entities.trip import Day, TripItem, TripStatus
                from src.domain.services.itinerary_revision import resolve_revision
                from src.domain.value_objects.time_slot import TimeSlot
                from src.infrastructure.llm import revision_planner

                trip.status = TripStatus.GENERATED
                trip.days = trip.days or [
                    Day(
                        day_number=1,
                        date=day,
                        items=[TripItem(name="胡里山炮台", time_slot=TimeSlot(time(9), time(11)))],
                    )
                ]
                scope = resolve_revision(trip, fixture.get("revision_request", "第一天上午换成植物园")).scope
                assert scope is not None
                payload = {"items": payload["days"][0]["items"]}
                result["execution_route"] = "revision_planner.generate_revision"
                result["revision_scope"] = scope.to_dict()
                result["original_plan"] = snapshot_trip(trip)
                revised = await revision_planner.generate_revision(
                    trip, {"scope": scope.to_dict()}, context
                )
                result.update(
                    outcome="plan_returned",
                    plan=snapshot_trip(revised.trip),
                )
            else:
                plan, _ = await graph.plan_itinerary(trip, context)
                result.update(outcome="plan_returned", plan=plan.model_dump())
        except graph.ItineraryPlanError as exc:
            result.update(outcome="validation_rejected", validation_errors=exc.errors)
        except RevisionValidationError as exc:
            result.update(outcome='validation_rejected', validation_errors=[str(exc)])
        except Exception as exc:  # noqa: BLE001 — isolate cases without persisting provider secrets
            result.update(outcome="execution_error", error_type=type(exc).__name__)
    if 'validation_errors' in result:
        result['validation_errors'] = bounded_record(result['validation_errors'])
    result['candidate_audit'] = audit.report()
    result['embedding_usage'] = {
        'retrieval_calls': len(retrieval_observations),
        'provider_tokens': sum(r['provider_tokens'] for r in retrieval_observations)
            if retrieval_observations and all(isinstance(r.get('provider_tokens'), int) for r in retrieval_observations) else None,
        'provider_requests': sum(r['provider_requests'] for r in retrieval_observations)
            if retrieval_observations and all(isinstance(r.get('provider_requests'), int) for r in retrieval_observations) else None,
        'provider_cost': None,
        'status': 'observed_retriever_stats' if retrieval_observations else 'not_observed',
        'observations': [bounded_record(r) for r in retrieval_observations[:100]],
        'omitted_observations': max(0, len(retrieval_observations) - 100),
    }
    result["usage_scope"] = "chat_response_usage_and_observed_retriever_stats" if mode == "model" else "scripted_no_provider_call"
    result["latency_ms"] = (perf_counter() - started) * 1000
    result["llm_calls"] = calls
    totals = [u['total_tokens'] for u in observed_usage
              if isinstance(u.get('total_tokens'), (int, float))
              and not isinstance(u['total_tokens'], bool)
              and isfinite(u['total_tokens']) and u['total_tokens'] >= 0]
    complete_tokens = calls > 0 and len(totals) == calls
    result['chat_usage_coverage'] = {'attempted_calls': calls, 'reported_responses': len(observed_usage),
                                     'unreported_or_failed_calls': calls - len(observed_usage),
                                     'responses_with_total_tokens': len(totals),
                                     'unreported_total_token_calls': calls - len(totals),
                                     'total_token_coverage_complete': complete_tokens,
                                     'provider_price': 'unknown'}
    if observed_usage:
        result["usage"] = {
            "provider_tokens": sum(totals) if complete_tokens else None,
            "known_token_subtotal": sum(totals) if totals else None,
            "provider_cost": None,
            "status": "provider_reported" if complete_tokens else "partially_reported",
            "responses": observed_usage,
        }
    result['evidence_sources'] = {
        **{key: row['source_id'] for key, row in snapshots.returned.items()},
        **{key: row['source_id'] for key, row in actual_evidence.items()},
        **{
        evidence['citation_id']: evidence['source_id']
        for day in result.get('plan', {}).get('days', []) for item in day.get('items', [])
        for evidence in item.get('knowledge_evidence', [])
        },
    }
    result['evidence'] = list(actual_evidence.values()) if mode == 'model' or scenario == 'explanation' else list(snapshots.returned.values())
    result["retrieval_note"] = (
        "Exact-place snapshot fixture, no retrieval-quality claim"
        if mode == "contract"
        else "Production configured retrieval and model boundaries"
    )
    return redact_values(result)


async def run_suite(cases: list[dict], *, mode: str, knowledge_mode: str = "enabled",
                    map_mode: str = 'fixed_unavailable', checkpoint=None,
                    retrieval_date: date = DEFAULT_RETRIEVAL_DATE) -> dict:
    from .automation import capture_index_manifest

    started_at = datetime.now(UTC).isoformat()
    manifest = await capture_index_manifest() if mode == 'model' else None
    rows = []
    tracking = new_tracking(mode)
    configuration = evaluation_metadata(retrieval_date=retrieval_date)
    expected = sum(case['kind'] == 'planning' for case in cases) * (2 if knowledge_mode == 'compare' else 1)
    for case in cases:
        if case["kind"] == "planning":
            for enabled in (
                [True, False] if knowledge_mode == "compare" else [knowledge_mode != "disabled"]
            ):
                with collect_prompt_calls() as calls:
                    tracking["observed_calls"][f"{case['case_id']}:knowledge={enabled}"] = calls
                    try:
                        rows.append(await run_planning_case(case, mode=mode, knowledge_enabled=enabled, map_mode=map_mode))
                    except BaseException:
                        if checkpoint:
                            checkpoint(redact_values({'mode': mode, 'started_at': started_at, 'completed_at': None,
                                'configuration': configuration, 'prompt_tracking': tracking, 'cases': deepcopy(rows)}))
                        raise
                if checkpoint:
                    checkpoint(redact_values({'mode': mode, 'started_at': started_at, 'completed_at': None,
                        'configuration': configuration, 'index_manifest': manifest, 'prompt_tracking': tracking,
                        'case_digest': hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest(),
                        'semantic_review_status': 'pending_human_review',
                        'progress': {'completed': len(rows), 'expected': expected}, 'cases': deepcopy(rows)}))
    report = {
        "prompt_tracking": tracking,
        "mode": mode,
        "started_at": started_at,
        "completed_at": datetime.now(UTC).isoformat(),
        "case_digest": hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest(),
        "knowledge_mode": knowledge_mode,
        "map_mode": 'fixed_unavailable' if mode == 'contract' else map_mode,
        "corpus_file_digest": hashlib.sha256(
            b"".join(path.read_bytes() for path in sorted(CORPUS.glob("*.json")))
        ).hexdigest(),
        "provider_boundary": "scripted" if mode == "contract" else "production",
        "configuration": configuration,
        "progress": {"completed": len(rows), "expected": expected},
        "semantic_review_status": "pending_human_review",
        "cases": rows,
    }
    if mode == 'model':
        assert manifest is not None
        after = await capture_index_manifest()
        report.update(index_manifest=manifest, index_manifest_after=after,
                      index_manifest_stable=manifest == after and manifest.get('status') == 'captured')
    return report


async def run_retrieval_case(case: dict, *, strategy: str = "hybrid",
                             retrieval_date: date = DEFAULT_RETRIEVAL_DATE) -> dict:
    from src.application.use_cases.knowledge_evaluation_use_cases import retrieval_strategy_complete
    from src.infrastructure.knowledge.retrieval import ALIASES, get_knowledge_retriever

    from .scoring import retrieval_metrics

    if strategy not in {"keyword", "vector", "hybrid"}:
        raise ValueError("unknown retrieval strategy")
    usage = {"provider_tokens": None, "provider_cost": None, "status": "unavailable"}
    common = {
        "strategy": strategy,
        "latency_ms": None,
        "usage": usage,
        "configuration": evaluation_metadata(retrieval_date=retrieval_date),
        "rrf_k": 60,
        "top_k": 5,
    }
    retriever = get_knowledge_retriever()
    if retriever is None:
        return {
            "case_id": case["case_id"],
            "status": "not_run",
            "reason": "production_retriever_disabled",
            **common,
        }
    names = (
        [ALIASES[case["place_id"]][0]] if case.get("place_id") else [v[0] for v in ALIASES.values()]
    )
    started = perf_counter()
    try:
        rows = await retriever.retrieve(
            "厦门", names, case["query"], visit_date=retrieval_date, strategy=strategy
        )
    except Exception as exc:  # noqa: BLE001 — retain later cases after supplier failures
        return {
            "case_id": case["case_id"],
            "status": "execution_error",
            "error_type": type(exc).__name__,
            **common,
            "latency_ms": (perf_counter() - started) * 1000,
        }
    common["latency_ms"] = (perf_counter() - started) * 1000
    common["actual_modes"] = sorted({row.get("retrieval_mode", "unknown") for row in rows})
    common["retriever_stats"] = getattr(retriever, "last_retrieval_stats", None)
    stats = common["retriever_stats"] or {}
    if stats.get("retrieval_mode"):
        common["actual_modes"] = sorted(set(common["actual_modes"]) | {stats["retrieval_mode"]})
    if stats:
        common["usage"] = {
            "provider_tokens": stats.get("provider_tokens"),
            "provider_cost": stats.get("provider_cost"),
            "provider_requests": stats.get("provider_requests"),
            "status": "provider_reported"
            if stats.get("provider_tokens") is not None
            else "unavailable",
        }
    identifiers = [row.get("source_id", "") for row in rows]
    common['strategy_complete'] = retrieval_strategy_complete(common)
    return {
        "case_id": case["case_id"],
        "status": "scored" if common['strategy_complete'] else "degraded",
        **common,
        "retrieved_source_ids": identifiers,
        "evidence": rows,
        **retrieval_metrics(identifiers, case["expected_source_ids"]),
        "groundedness": None,
        "unsupported_claim_rate": None,
        "semantic_review_status": "pending_human_review",
    }


async def compare_retrieval(case: dict, *, retrieval_date: date = DEFAULT_RETRIEVAL_DATE) -> list[dict]:
    """Sequential independent retriever instances avoid warm-cache strategy bias."""
    return [
        await run_retrieval_case(case, strategy=strategy, retrieval_date=retrieval_date)
        for strategy in ("keyword", "vector", "hybrid")
    ]
