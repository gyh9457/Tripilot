"""Fixed prompt identity contracts: no runtime request data is fingerprinted."""
import dataclasses
import json

import pytest

from src.infrastructure.llm import prompt_versions as versions
from src.infrastructure.llm import prompts


@pytest.fixture(autouse=True)
def clear_identity_cache():
    versions.get_prompt_identity.cache_clear()
    yield
    versions.get_prompt_identity.cache_clear()


def test_canonical_objects_and_tool_order_preserve_semantic_arrays():
    assert versions.canonical_digest({'a': 1, 'b': 2}) == versions.canonical_digest({'b': 2, 'a': 1})
    assert versions.canonical_digest([1, 2]) != versions.canonical_digest([2, 1])
    tools = [{'type': 'function', 'function': {'name': name}} for name in ['b', 'a']]
    assert versions.tool_schema_digest(tools) == versions.tool_schema_digest(tools[::-1])
    assert versions.tool_schema_digest(None) == versions.tool_schema_digest([])


def test_identity_is_cached_immutable_safe_and_definitions_cover_five_combinations():
    identity = versions.get_prompt_identity('trip_plan')
    assert identity is versions.get_prompt_identity('trip_plan')
    assert identity.status == 'tracked' and identity.digest is not None
    assert len(identity.digest) == 64
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(identity, 'digest', 'changed')  # noqa: B010 - Exercise frozen dataclass at runtime.
    assert set(identity.safe_dict()) == {'prompt_id', 'digest', 'status', 'knowledge_enabled', 'manifest_format'}
    assert len(versions.definitions()) == 5
    assert '你是' not in json.dumps(versions.definitions(), ensure_ascii=False)


def test_fixed_instruction_and_schema_rendering_source_changes_affect_identity(monkeypatch):
    original = versions.get_prompt_identity('trip_plan').digest
    monkeypatch.setattr(prompts, 'SYSTEM_PROMPT', prompts.SYSTEM_PROMPT + '\n')
    versions.get_prompt_identity.cache_clear()
    assert versions.get_prompt_identity('trip_plan').digest != original


def test_source_changes_and_unavailable_source(monkeypatch):
    original = versions.get_prompt_identity('requirement_parse').digest
    real = versions.inspect.getsource
    monkeypatch.setattr(versions.inspect, 'getsource', lambda fn: real(fn) + '# changed\n')
    versions.get_prompt_identity.cache_clear()
    assert versions.get_prompt_identity('requirement_parse').digest != original
    def missing(fn):
        raise OSError('source missing')
    monkeypatch.setattr(versions.inspect, 'getsource', missing)
    versions.get_prompt_identity.cache_clear()
    identity = versions.get_prompt_identity('trip_plan')
    assert identity.status == 'unavailable' and identity.digest is None


def test_knowledge_rules_only_affect_enabled_generation(monkeypatch):
    from src.infrastructure.llm import knowledge
    before = {(row['prompt_id'], row['knowledge_enabled']): row['digest'] for row in versions.definitions()}
    monkeypatch.setattr(knowledge, 'KNOWLEDGE_RULES', knowledge.KNOWLEDGE_RULES + '\n')
    versions.get_prompt_identity.cache_clear()
    for row in versions.definitions():
        assert (row['digest'] != before[row['prompt_id'], row['knowledge_enabled']]) == row['knowledge_enabled']
    assert versions.get_prompt_identity('requirement_parse', knowledge_enabled=True) == versions.get_prompt_identity('requirement_parse')


@pytest.mark.parametrize('prompt_id', ['requirement_parse', 'trip_plan', 'trip_revision'])
def test_schema_and_trust_rule_changes_are_tracked(prompt_id, monkeypatch):
    from src.infrastructure.llm import revision_planner
    from src.infrastructure.llm.schemas import RequirementParse, TripPlan
    original = versions.get_prompt_identity(prompt_id).digest
    schema_type = {'requirement_parse': RequirementParse, 'trip_plan': TripPlan,
                   'trip_revision': revision_planner.RevisionPlan}[prompt_id]
    schema = schema_type.model_json_schema()
    monkeypatch.setattr(schema_type, 'model_json_schema', lambda: {**schema, 'description': 'changed'})
    versions.get_prompt_identity.cache_clear()
    assert versions.get_prompt_identity(prompt_id).digest != original
    monkeypatch.undo()
    monkeypatch.setattr(prompts, 'CONTEXT_TRUST_RULES', prompts.CONTEXT_TRUST_RULES + 'changed')
    versions.get_prompt_identity.cache_clear()
    assert versions.get_prompt_identity(prompt_id).digest != original


def test_manifest_has_no_dynamic_request_inputs():
    import inspect
    assert list(inspect.signature(versions.get_prompt_identity).parameters) == ['prompt_id', 'knowledge_enabled']
    manifest = versions._manifest('trip_plan', False)
    assert set(manifest) == {'manifest_format', 'prompt_id', 'knowledge_enabled', 'instructions',
                             'schema', 'source_components', 'redaction_patterns',
                             'assembly_constants', 'knowledge_constants'}
    components = manifest['source_components']
    assert any(name.endswith('redact_sensitive') for name in components)
    assert any(name.endswith('build_date_requirements') for name in components)
    assert all(len(value) == 64 for value in components.values())


def test_schema_rendering_and_revision_extractions_preserve_exact_text():
    from datetime import date
    from types import SimpleNamespace

    from src.infrastructure.llm import revision_planner as revision
    schema = {'title': '中文', 'type': 'object'}
    assert prompts.render_system_prompt('fixed\n', schema) == (
        'fixed\n\n输出 JSON 需严格符合以下 JSON Schema：\n'
        + json.dumps(schema, ensure_ascii=False))
    scope = SimpleNamespace(date=date(2026, 10, 27), to_dict=lambda: {'target': 'museum'})
    snapshot = {'destination': {'city': '厦门'}}
    expected = json.dumps({'destination': snapshot['destination'], 'scope': scope.to_dict(),
                           'target_day': {'id': 'day'}, 'constraints': ['室内']}, ensure_ascii=False)
    assert revision.build_revision_prompt(snapshot, scope, {'id': 'day'},
                                          {'knowledge_constraints': ['室内']}) == expected
    assert revision.build_revision_feedback(ValueError('bad'), scope,
        SimpleNamespace(enabled=True, citation_guidance='citations')) == (
        '只修正目标items，校验错误：bad\n目标日期保持为2026-10-27，保留范围外项目及其历史证据。\ncitations')


@pytest.mark.parametrize('component,affected', [
    ('parse', {'requirement_parse'}),
    ('generate', {'trip_plan'}),
    ('tool_loop', {'trip_plan', 'trip_revision'}),
    ('revision', {'trip_revision'}),
])
def test_caller_assembly_source_changes_are_scoped(component, affected, monkeypatch):
    from src.infrastructure.llm import graph, requirement_parser, revision_planner
    functions = {'parse': requirement_parser.LLMRequirementExtractor.parse,
                 'generate': graph._generate, 'tool_loop': graph._run_tool_loop,
                 'revision': revision_planner.generate_revision}
    before = {row['prompt_id']: row['digest'] for row in versions.definitions()
              if not row['knowledge_enabled']}
    original = versions.inspect.getsource
    monkeypatch.setattr(versions.inspect, 'getsource', lambda fn: original(fn) + (
        '\n# assembly changed\n' if fn is functions[component] else ''))
    versions.get_prompt_identity.cache_clear()
    for prompt_id, digest in before.items():
        assert (versions.get_prompt_identity(prompt_id).digest != digest) == (prompt_id in affected)


@pytest.mark.asyncio
async def test_api_and_worker_startup_warm_prompt_identities(monkeypatch):
    from unittest.mock import AsyncMock

    from src.infrastructure import runtime_resources
    from src.infrastructure.jobs import maintenance, queue, worker
    from src.infrastructure.persistence import database
    from src.presentation import app

    monkeypatch.setattr(maintenance, 'start_maintenance', AsyncMock(return_value=None))
    monkeypatch.setattr(maintenance, 'stop_maintenance', AsyncMock())
    monkeypatch.setattr(runtime_resources, 'close_resources', AsyncMock())
    monkeypatch.setattr(runtime_resources, 'get_business_redis', lambda **kwargs: None)
    monkeypatch.setattr(queue, 'close_queue_pool', AsyncMock())
    monkeypatch.setattr(database, 'dispose_database', AsyncMock())
    monkeypatch.setattr(worker, 'start_readiness', AsyncMock())
    monkeypatch.setattr(app, 'shutdown_metrics', lambda: None)
    expected = versions.definitions()
    versions.get_prompt_identity.cache_clear()
    async with app.lifespan(app.create_app()):
        assert versions._identity.cache_info().currsize == 5
        assert versions.definitions() == expected
    versions.get_prompt_identity.cache_clear()
    await worker.on_startup({})
    assert versions._identity.cache_info().currsize == 5
    assert versions.definitions() == expected


@pytest.mark.parametrize('component', ['place_id', 'validated_citation_scopes'])
def test_knowledge_assembly_dependencies_only_change_enabled_combinations(component, monkeypatch):
    from src.infrastructure.knowledge import retrieval
    from src.infrastructure.llm import knowledge

    function = (knowledge.place_id if component == 'place_id'
                else retrieval.validated_citation_scopes)
    before = {(row['prompt_id'], row['knowledge_enabled']): row['digest']
              for row in versions.definitions()}
    original = versions.inspect.getsource
    monkeypatch.setattr(versions.inspect, 'getsource', lambda fn: original(fn) + (
        '\n# citation formatting changed\n' if fn is function else ''))
    versions.get_prompt_identity.cache_clear()
    for row in versions.definitions():
        assert (row['digest'] != before[row['prompt_id'], row['knowledge_enabled']]) == row['knowledge_enabled']
