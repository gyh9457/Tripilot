"""Cached, request-independent identities for the fixed model prompt combinations."""

import hashlib
import inspect
import json
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Literal

MANIFEST_FORMAT = 1


def canonical_digest(value) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def tool_schema_digest(tools: list[dict] | None) -> str:
    ordered = sorted(tools or [], key=lambda tool: (tool.get('function', {}).get('name', ''),
                                                  canonical_digest(tool)))
    return canonical_digest(ordered)


@dataclass(frozen=True)
class PromptIdentity:
    prompt_id: str
    digest: str | None
    status: Literal['tracked', 'unavailable']
    knowledge_enabled: bool = False
    manifest_format: int = MANIFEST_FORMAT

    def safe_dict(self) -> dict:
        return asdict(self)


def _manifest(prompt_id: str, knowledge_enabled: bool) -> dict:
    # Lazy imports avoid a dependency cycle with callers that attach identities.
    from src.domain.services import text_redaction
    from src.infrastructure.llm import (
        graph,
        knowledge,
        prompts,
        requirement_parser,
        revision_planner,
    )
    from src.infrastructure.llm.schemas import RequirementParse, TripPlan

    functions = [prompts.build_context_messages, prompts.build_data_message,
                 prompts.render_system_prompt, text_redaction.redact_sensitive]
    instructions = [prompts.CONTEXT_TRUST_RULES]
    if prompt_id == 'requirement_parse':
        instructions.append(prompts.REQUIREMENT_SYSTEM_PROMPT)
        functions.append(requirement_parser.LLMRequirementExtractor.parse)
        schema = RequirementParse.model_json_schema()
    else:
        functions.extend([graph._assistant_toolcall_message,
                          graph._replay_tool_arguments, graph._run_tool_loop])
        instructions.extend([graph._TOOL_FAILURE_NOTICE, graph._MAP_EVIDENCE_NOTICE,
                             graph._TOOL_FINALIZATION_NOTICE])
        if prompt_id == 'trip_plan':
            instructions.extend([prompts.SYSTEM_PROMPT, graph._FEEDBACK_HEADER])
            functions.extend([graph.build_validation_feedback, graph._generate, graph._format_errors,
                              prompts.build_date_requirements, prompts.build_user_prompt])
            schema = TripPlan.model_json_schema()
        else:
            instructions.append(revision_planner.build_revision_system_prompt())
            functions.extend([revision_planner.build_revision_system_prompt,
                              revision_planner.build_revision_prompt,
                              revision_planner.build_revision_feedback,
                              revision_planner.generate_revision,
                              revision_planner.snapshot_trip,
                              revision_planner.RevisionScope.to_dict])
            schema = revision_planner.RevisionPlan.model_json_schema()
        if knowledge_enabled:
            from src.infrastructure.knowledge.retrieval import validated_citation_scopes

            instructions.append(knowledge.KNOWLEDGE_RULES)
            functions.extend([knowledge.KnowledgeBundle.prompt.fget,
                              knowledge.KnowledgeBundle.citation_guidance.fget,
                              knowledge._citation_purpose, knowledge._primary_visit_name,
                              knowledge.place_id, validated_citation_scopes])
    components = {f'{fn.__module__}.{fn.__qualname__}': hashlib.sha256(
        inspect.getsource(fn).replace('\r\n', '\n').encode('utf-8')).hexdigest()
        for fn in functions}
    return {'manifest_format': MANIFEST_FORMAT, 'prompt_id': prompt_id,
            'knowledge_enabled': knowledge_enabled, 'instructions': instructions,
            'schema': schema, 'source_components': components,
            'assembly_constants': ({'max_errors': graph._MAX_ERRORS_IN_FEEDBACK}
                                   if prompt_id != 'requirement_parse' else {}),
            'knowledge_constants': ({'places': knowledge.PLACES,
                                     'citation_limitations': knowledge.CITATION_LIMITATIONS}
                                    if knowledge_enabled else {}),
            'redaction_patterns': [(pattern.pattern, pattern.flags)
                                   for pattern in text_redaction._REDACTIONS]}


@lru_cache(maxsize=5)
def _identity(prompt_id: str, knowledge_enabled: bool) -> PromptIdentity:
    try:
        digest = canonical_digest(_manifest(prompt_id, knowledge_enabled))
    except (OSError, TypeError):
        return PromptIdentity(prompt_id, None, 'unavailable', knowledge_enabled)
    return PromptIdentity(prompt_id, digest, 'tracked', knowledge_enabled)


def get_prompt_identity(prompt_id: str, *, knowledge_enabled: bool = False) -> PromptIdentity:
    if prompt_id not in {'requirement_parse', 'trip_plan', 'trip_revision'}:
        raise ValueError(f'Unknown prompt purpose: {prompt_id}')
    return _identity(prompt_id, bool(knowledge_enabled) and prompt_id != 'requirement_parse')


get_prompt_identity.cache_clear = _identity.cache_clear


def definitions() -> list[dict]:
    return [get_prompt_identity(prompt_id, knowledge_enabled=enabled).safe_dict()
            for prompt_id in ('requirement_parse', 'trip_plan', 'trip_revision')
            for enabled in ((False,) if prompt_id == 'requirement_parse' else (False, True))]
