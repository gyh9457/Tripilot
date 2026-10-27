"""Sequential evaluation harness; patches external boundaries only during a run."""

import hashlib
import json
import subprocess
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

from litellm import ModelResponse

from evals.planning.cases import validate_cases
from evals.planning.scoring import score_case, summarize
from evals.prompt_tracking import new_tracking
from src.application.model_actor import current_model_actor
from src.application.use_cases.conversation_turn_use_case import SubmitConversationTurnUseCase
from src.domain.entities.conversation import Conversation, Message, MessageRole
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import ModelAdmissionError
from src.infrastructure.llm import client, graph
from src.infrastructure.llm.prompt_tracking import collect_prompt_calls
from src.infrastructure.llm.requirement_parser import LLMRequirementExtractor


class MemoryState:
    def __init__(self):
        self.user_id = uuid4()
        self.conversation = Conversation(user_id=self.user_id)
        self.messages = []
        self.trip = None
        self.contexts = []

    async def get_with_messages(self, conversation_id, user_id):
        return self.conversation, list(self.messages), self.trip.id if self.trip else None

    async def append_message_once(self, conversation_id, user_id, message):
        existing = next((m for m in self.messages if m.id == message.id), None)
        if existing:
            return existing
        self.messages.append(message)
        return message

    async def get_by_conversation_id(self, conversation_id, user_id):
        return self.trip

    async def create_trip(
        self, user_id, destination, date_range, preferences, conversation_id, *, context
    ):
        self.contexts.append(context)
        self.trip = Trip(
            user_id=user_id,
            destination=destination,
            date_range=date_range,
            preferences=preferences,
            conversation_id=conversation_id,
        )
        return self.trip, False


from src.domain.interfaces.mcp import ToolExecutionResult
from src.infrastructure.llm.map_tool_policy import local_schema


class FixedMcp:
    def __init__(self, condition):
        self.condition = condition
        self.calls = 0

    @asynccontextmanager
    async def open_session(self):
        yield None if self.condition == "unavailable" else self

    async def list_tools(self):
        return [local_schema("maps_text_search")]

    async def execute_tool(self, name, arguments):
        self.calls += 1
        return ToolExecutionResult("", True, "empty", status="provider_failure")


class ProviderFailure(Exception):
    """A safe category from the actual external model boundary."""


def _load_old_trip(case, state):
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.preferences import TravelPreferences

    state.trip = Trip(
        user_id=state.user_id,
        conversation_id=state.conversation.id,
        destination=Destination("上海", "中国"),
        date_range=DateRange(*(date.fromisoformat(d) for d in case["dates"])),
        preferences=TravelPreferences(interests=["文化", "美食"]),
        status=TripStatus.GENERATED,
        days=[
            Day(
                day_number=d["day_number"],
                date=date.fromisoformat(d["date"]),
                items=[
                    TripItem(type=i["type"], name=i["name"], order=n)
                    for n, i in enumerate(d["items"])
                ],
            )
            for d in case["baseline"]["days"]
        ],
    )
    # Persisted planning history gives the real extractor a source for unchanged fields.
    state.messages.append(
        Message(
            conversation_id=state.conversation.id,
            role=MessageRole.USER,
            content=f"{case['dates'][0]}至{case['dates'][1]}去上海，两位成人，文化与美食，预算中等。",
        )
    )


async def run_case(
    case: dict, *, mode: str = "contract", request_timeout_seconds: int = 120, progress=None
) -> dict:
    if mode not in {"contract", "model"}:
        raise ValueError("unknown evaluation mode")
    if case.get("case_type") == "partial":
        from evals.planning.revisions import run_revision_case
        return await run_revision_case(case, mode=mode)
    state = MemoryState()
    mcp = FixedMcp(case["mcp"])
    if case.get("baseline"):
        _load_old_trip(case, state)
    output = {"turns": [], "generation_count": 0, "mcp_calls": 0}
    response_fixture = None
    generation_inputs = []
    original_chat = client.llm_chat
    original_completion = client.acompletion

    async def completion(*args, **kwargs):
        kwargs["timeout"] = request_timeout_seconds
        return await original_completion(*args, **kwargs)

    async def chat(messages, **kwargs):
        is_parse = "旅行需求解析助手" in messages[0]["content"]
        if not is_parse:
            generation_inputs.append(messages)
        if mode == "model":
            started = monotonic()
            phase = "parsing" if is_parse else "generating"
            if progress:
                progress(f"{case['id']} {phase}: waiting for model")
            try:
                response = await original_chat(messages, **kwargs)
                if progress:
                    progress(
                        f"{case['id']} {phase}: response received after {monotonic() - started:.1f}s"
                    )
                return response
            except ModelAdmissionError:
                raise
            except Exception as exc:  # noqa: BLE001 — isolate provider errors without raw text
                raise ProviderFailure(client._llm_error_type(exc)) from None
        if is_parse:
            content = json.dumps(response_fixture, ensure_ascii=False)
            return ModelResponse(choices=[{"message": {"role": "assistant", "content": content}}])
        if kwargs.get("tools"):
            return ModelResponse(
                choices=[
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": f"call_{mcp.calls}",
                                    "type": "function",
                                    "function": {
                                        "name": "maps_text_search",
                                        "arguments": '{"keywords":"上海博物馆"}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            )
        return ModelResponse(
            choices=[
                {
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(case["plan"], ensure_ascii=False),
                    }
                }
            ]
        )

    uc = SubmitConversationTurnUseCase(state, state, LLMRequirementExtractor(), state)
    with (
        patch.object(client, "llm_chat", chat),
        patch.object(graph, "amap_bridge", mcp),
        patch.object(client, "acompletion", completion),
    ):
        try:
            for turn in case["turns"]:
                response_fixture = turn["response"]
                before = len(state.contexts)
                result = await uc.submit(
                    state.conversation.id, state.user_id, uuid4(), turn["text"]
                )
                output["turns"].append(
                    {
                        "parsed": asdict(result.parsed),
                        "reply": result.assistant_message.content,
                        "generated": len(state.contexts) > before,
                    }
                )
            output["generation_count"] = len(state.contexts)
            if state.contexts:
                assert state.trip is not None
                context = state.contexts[-1]
                output["context"] = asdict(context)
                plan, _ = await graph.plan_itinerary(state.trip, context)
                output["plan"] = plan.model_dump()
            else:
                output["quality_error"] = "generation_not_triggered"
        except ModelAdmissionError:
            raise
        except graph.ItineraryPlanError:
            output["quality_error"] = "invalid_plan"
        except ValueError as exc:
            if str(exc) == "invalid structured requirement response":
                output["quality_error"] = "invalid_requirement"
            else:
                output["error"] = "evaluation_error"
        except ProviderFailure as exc:
            # Never persist a provider's raw error, which can contain credentials.
            output["error"] = str(exc)
        except Exception:  # noqa: BLE001 — preserve later cases on an evaluator failure
            output["error"] = "evaluation_error"
    output["generation_count"] = len(state.contexts)
    output["mcp_calls"] = mcp.calls
    output["generation_requests"] = len(generation_inputs)
    return json.loads(json.dumps(output, default=str, ensure_ascii=False))


def _revision():
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or "unknown"


def _source_digest():
    source = Path(__file__).resolve().parents[2] / "src"
    digest = hashlib.sha256()
    for root in (source, Path(__file__).resolve().parent):
        for path in sorted(root.rglob("*.py")):
            digest.update(str(path.relative_to(source.parent)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


async def run_suite(
    cases: list[dict],
    *,
    mode: str = "contract",
    progress=None,
    checkpoint=None,
    request_timeout_seconds: int = 120,
) -> dict:
    validate_cases(cases)
    if mode not in {"contract", "model"}:
        raise ValueError("unknown evaluation mode")
    if type(request_timeout_seconds) is not int or request_timeout_seconds <= 0:
        raise ValueError("request timeout must be a positive integer")
    partial_cases = any(c.get("case_type") == "partial" for c in cases)
    if partial_cases and mode != "contract":
        raise ValueError("partial revision cases currently support contract mode only")
    if mode == "model":
        if request_timeout_seconds > 120:
            raise ValueError("model request timeout must be at most 120 seconds")
        current_model_actor()
    started = datetime.now(UTC).isoformat()
    settings = client.settings
    metadata = {
        "case_version": "partial-revisions-v1" if partial_cases else "planning-v1",
        "scoring_version": "partial-1" if partial_cases else "1",
        "mode": mode,
        "case_digest": hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest(),
        "case_ids": [c["id"] for c in cases],
        "git_revision": _revision(),
        "source_digest": _source_digest(),
        "started_at": started,
        "completed_at": None,
        "model": {
            "name": client._resolve_model(None) if mode == "model" else "scripted",
            "temperature": 0.7 if mode == "model" else None,
            "timeout_seconds": request_timeout_seconds if mode == "model" else None,
            "endpoint_digest": hashlib.sha256(settings.llm_base_url.encode()).hexdigest()
            if mode == "model"
            else None,
        },
        "mcp": {c["id"]: c["mcp"] for c in cases},
    }
    report = {"metadata": metadata, "cases": [], "summary": {}, "prompt_tracking": new_tracking(mode)}
    for case in cases:
        if progress:
            progress(case["id"])
        with collect_prompt_calls() as calls:
            report["prompt_tracking"]["observed_calls"][case["id"]] = calls
            try:
                output = await run_case(
                    case, mode=mode, request_timeout_seconds=request_timeout_seconds, progress=progress
                )
            except BaseException:
                if checkpoint:
                    checkpoint(report)
                raise
        report["cases"].append(
            {
                "id": case["id"],
                "category": case["category"],
                "input": case,
                "output": output,
                "scores": score_case(case, output),
            }
        )
        report["summary"] = summarize([s for c in report["cases"] for s in c["scores"]])
        if checkpoint:
            checkpoint(report)
    metadata["completed_at"] = datetime.now(UTC).isoformat()
    if checkpoint:
        checkpoint(report)
    return report
