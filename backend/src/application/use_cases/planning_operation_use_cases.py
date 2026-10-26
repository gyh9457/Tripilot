"""Paid entrypoints share reservation, durable replay and atomic generation staging."""
import asyncio
import re
from copy import deepcopy
from uuid import uuid5, uuid7

from src.application.cleanup import finish_cleanup
from src.application.operation_cancellation import managed_operation
from src.application.operation_codec import encode, message_from, parsed_from, trip_from
from src.application.operation_context import operation_context
from src.application.planning_context import build_planning_context, with_requirement
from src.application.requirement_limits import (
    validate_parsed_requirement,
    validate_trip_requirements,
)
from src.application.use_cases.conversation_turn_use_case import (
    _OFF_TOPIC_FIRST,
    _OFF_TOPIC_LATER,
    TurnResult,
    _reply,
)
from src.domain.entities.conversation import Message, MessageRole, MessageType
from src.domain.entities.trip import Trip, TripStatus
from src.domain.exceptions import (
    ConversationMessageConflictError,
    ConversationNotFoundError,
    DomainError,
    PlanningAdmissionError,
)
from src.domain.value_objects.requirement import ParsedRequirement


def replay_error(operation):
    if operation.error and operation.response is None:
        error = operation.error
        exc = PlanningAdmissionError(error["error"], error["message"], operation_id=operation.operation_id,
            run_id=operation.run_id, http_status=error.get("http_status"), retry_after=error.get("retry_after"))
        exc.reset_at = error.get("reset_at")
        raise exc


def failure(exc):
    if isinstance(exc, DomainError):
        return {"error": exc.code, "message": str(exc), "http_status": exc.http_status,
            **({"retry_after": exc.retry_after} if getattr(exc, "retry_after", None) else {}),
            **({"reset_at": exc.reset_at.isoformat()} if getattr(exc, "reset_at", None) else {})}
    code = "operation_timeout" if isinstance(exc, TimeoutError) else "operation_interrupted" if isinstance(exc, asyncio.CancelledError) else "planning_failed"
    error = PlanningAdmissionError(code)
    return {"error": code, "message": "行程处理失败，请手动重试。" if code == "planning_failed" else str(error), "http_status": 503}


def _read_only_knowledge_query(trip, text):
    from src.domain.services.itinerary_revision import resolve_revision

    boundaries = r'[，,。；;！？!?\s]'
    remaining, excluded = re.subn(
        rf'(^|{boundaries})(?:请)?不修改行程(?=$|{boundaries})', r'\1', text)
    if not excluded or not re.search(r'依据|预约规则', remaining):
        return False
    if not re.search(r'为什么|说明|解释|(?:依据|预约规则)[^。；;\n]*(?:是什么|[？?])', remaining):
        return False
    # Only the standalone no-edit clause is removed; positive/ambiguous edits stay conservative.
    return resolve_revision(trip, remaining).mode == 'none'


class PlanningOperationUseCases:
    def __init__(self, operations, reads, extractor, queue, *, parse_timeout_seconds=150, events=None, knowledge_explainer=None):
        self.operations, self.reads, self.extractor, self.queue = operations, reads, extractor, queue
        self.parse_timeout_seconds = parse_timeout_seconds
        self.events = events
        self.knowledge_explainer = knowledge_explainer

    async def cancel(self, operation_id, user_id):
        op = await self.operations.cancel(operation_id, user_id)
        if self.events is not None and op.trip_id and op.state in {"cancel_requested", "cancelled"}:
            try:
                trip = await self.reads.trip(op.trip_id, user_id)
                if trip:
                    await self.events.publish(op.trip_id, trip.status, run_id=op.run_id, operation_state=op.state)
            except Exception:  # noqa: BLE001, S110 - A notification cannot reverse durable cancellation.
                pass
        return op

    async def _failed(self, op, exc):
        error = failure(exc)
        state = "timed_out" if isinstance(exc, TimeoutError) else "interrupted" if isinstance(exc, asyncio.CancelledError) else "failed"
        try:
            terminal = await finish_cleanup(self.operations.fail(op.operation_id, error, state=state), 6)
        except (Exception, asyncio.CancelledError) as cleanup_error:
            if isinstance(exc, asyncio.CancelledError):
                raise exc
            raise PlanningAdmissionError("admission_unavailable", operation_id=op.operation_id, run_id=op.run_id) from cleanup_error
        if terminal.state == "cancelled":
            replay_error(terminal)
        if isinstance(exc, asyncio.CancelledError):
            raise exc
        refused = PlanningAdmissionError(error["error"], error["message"], operation_id=op.operation_id,
            http_status=error["http_status"], retry_after=error.get("retry_after"))
        refused.reset_at = error.get("reset_at")
        raise refused from exc

    async def _dispatch(self, operation, trip, user_id, context):
        try:
            current = await self.operations.get(operation.operation_id, user_id)
            if current.state in {"cancel_requested", "cancelled"}:
                return
            await self.queue.enqueue_trip_generation(trip.id, user_id, context, run_id=operation.run_id)
            await self.operations.mark_queued(operation.run_id)
        except (Exception, asyncio.CancelledError) as exc:
            if isinstance(exc, PlanningAdmissionError) and exc.code == "admission_unavailable":
                result = await self.operations.run_operation(operation.run_id)
                if result is not None and result.state in {"running", "suspect", "succeeded"}:
                    return
                raise PlanningAdmissionError("admission_unavailable", operation_id=operation.operation_id, run_id=operation.run_id) from exc
            result = await finish_cleanup(self.operations.queue_failed(operation.run_id), 6)
            if result.state in {"running", "suspect", "succeeded"}:
                return
            replay_error(result)
            raise PlanningAdmissionError("admission_unavailable", operation_id=operation.operation_id, run_id=operation.run_id) from exc

    async def parse(self, user_id, operation_id, text):
        op = await self.operations.reserve(operation_id, user_id, "parse", None, {"text": text})
        replay_error(op)
        if op.response is not None:
            return parsed_from(op.response["parsed"])
        try:
            with operation_context(op):
                async with managed_operation(self.operations, op), asyncio.timeout(self.parse_timeout_seconds):
                    parsed = await self.extractor.parse(text)
                    validate_parsed_requirement(parsed)
                    await self.operations.complete_response(operation_id, {"parsed": encode(parsed)}, 200)
            return parsed
        except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001 - Persist every admitted failure before surfacing it.
            await self._failed(op, exc)

    async def submit(self, conversation_id, user_id, message_id, text):
        if not text.strip() or len(text) > 4000:
            raise ValueError("text must contain 1 to 4000 characters")
        user_message = Message(id=message_id, conversation_id=conversation_id, role=MessageRole.USER, content=text)
        op = await self.operations.reserve(message_id, user_id, "turn", conversation_id, {"text": text}, message=user_message)
        replay_error(op)
        if op.response is not None:
            data = op.response
            return TurnResult(parsed_from(data["parsed"]), message_from(data["user_message"]), message_from(data["assistant_message"]), trip_from(data["trip"]), data.get("revision"))
        try:
            with operation_context(op):
                async with managed_operation(self.operations, op), asyncio.timeout(self.parse_timeout_seconds):
                    owned, trip = await self.reads.context(conversation_id, user_id)
                    if owned is None:
                        raise ConversationNotFoundError("conversation not found or not owned")
                    if trip is not None and (trip.user_id != user_id or trip.conversation_id != conversation_id):
                        raise ConversationNotFoundError("trip not found or not owned")
                    messages = [message for message in owned[1] if message.id != message_id]
                    context = build_planning_context(messages, conversation_id, message_id, text, trip=trip)
                    inquiry = None
                    if (trip is not None and trip.status == TripStatus.GENERATED
                            and self.knowledge_explainer is not None and _read_only_knowledge_query(trip, text)):
                        inquiry = ParsedRequirement(trip.destination, trip.date_range, trip.preferences, intent='inquiry')
                    revision_result = (None if inquiry is not None else await self._revision_turn(
                        trip, text, messages, conversation_id, user_id, message_id, user_message))
                    if revision_result is not None:
                        result, staged = revision_result
                        assert result.revision is not None
                        generate = result.revision["state"] == "accepted"
                        trip = result.trip
                    else:
                        result, staged, generate, trip, context = await self._ordinary_turn(
                            trip, text, messages, conversation_id, user_id, message_id, user_message, context,
                            parsed=inquiry)
            if generate:
                await self._dispatch(staged, trip, user_id, context)
            return result
        except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001 - Persist every admitted failure before surfacing it.
            await self._failed(op, exc)

    async def _ordinary_turn(self, trip, text, messages, conversation_id, user_id, message_id, user_message, context, *, parsed=None):
        if parsed is None:
            parsed = await self.extractor.parse(text, context=context)
        validate_parsed_requirement(parsed)
        context = with_requirement(context, parsed)
        has_failure = any(message.type == MessageType.GENERATION_FAILED for message in messages)
        generate = parsed.intent == "planning" and parsed.is_complete and (parsed.action == "confirm" or (
            trip is not None and (trip.status == TripStatus.GENERATED or has_failure) and parsed.action in ("supplement", "revise")))
        if generate and trip is not None and trip.status == TripStatus.GENERATED:
            from src.domain.services.itinerary_revision import resolve_revision
            if resolve_revision(trip, text).mode != "full":
                parsed = ParsedRequirement(trip.destination, trip.date_range, trip.preferences,
                                           missing_required=["revision.scope"], action="revise")
                generate = False
        knowledge_clarification = None
        if generate and self.knowledge_explainer is not None:
            knowledge_clarification = await self.knowledge_explainer.preflight(parsed, trip)
            if knowledge_clarification:
                generate = False
        if generate:
            destination, date_range, preferences = parsed.to_create_params()
            trip = self._trip(trip, user_id, conversation_id, destination, date_range, preferences, message_id)
        last_assistant = next((message for message in reversed(messages) if message.role == MessageRole.ASSISTANT and message.type is None), None)
        previous = last_assistant is not None and last_assistant.content in (_OFF_TOPIC_FIRST, _OFF_TOPIC_LATER)
        reply = knowledge_clarification or _reply(parsed, trip, previous)
        if parsed.intent == 'inquiry' and self.knowledge_explainer is not None:
            reply = await self.knowledge_explainer.explain(trip, text) or reply
        assistant = Message(id=uuid5(message_id, "assistant"), conversation_id=conversation_id,
            role=MessageRole.ASSISTANT, content=reply)
        result = TurnResult(parsed, user_message, assistant, trip)
        staged = await self.operations.complete_response(message_id, encode(result), 200,
            trip=trip if generate else None, assistant=assistant)
        return result, staged, generate, trip, context


    async def _revision_turn(self, trip, text, messages, conversation_id, user_id, message_id, user_message):
        if trip is None or trip.status != TripStatus.GENERATED:
            return None
        from src.domain.services.itinerary_revision import resolve_revision

        resolution = resolve_revision(trip, text)
        instruction = text
        # Only a short answer to the immediately preceding saved clarification
        # may complete its scope; unrelated new messages do not revive an edit.
        scope_answer = re.fullmatch(
            r"\s*(?:第?[一二三四五六七八九十\d]+天)?\s*(?:上午|下午|晚上|全天)?[。！!\s]*", text
        )
        clarification_question = re.fullmatch(
            r"\s*(?:需要补充什么信息|需要什么信息|补充什么|要补充什么信息|什么意思)[。？?！!\s]*", text
        )
        if resolution.mode in {"none", "clarification"} and (scope_answer or clarification_question):
            pending = await self.reads.pending_revision(conversation_id, user_id)
            if isinstance(pending, dict) and pending.get("instruction"):
                instruction = pending['instruction'] if clarification_question else f"{pending['instruction']}，{text}"
                resolution = resolve_revision(trip, instruction)
        if resolution.mode in {"none", "full"}:
            return None
        parsed = ParsedRequirement(trip.destination, trip.date_range, trip.preferences, action="revise")
        revision = {"mode": "partial", "state": "clarification", "instruction": instruction}
        reply = resolution.clarification or "请明确要修改哪一天、哪个时段，以及需要保留的安排。"
        staged_trip = None
        if resolution.mode == "partial" and trip.current_version_id is not None:
            assert resolution.scope is not None
            if self.knowledge_explainer is not None:
                context = build_planning_context(messages, conversation_id, message_id, instruction, trip=trip)
                requirements = await self.extractor.parse(instruction, context=context)
                validate_parsed_requirement(requirements)
                # Persist effective cross-turn constraints so queued retries enforce them too.
                revision["knowledge_constraints"] = requirements.constraints + requirements.travelers
            revision.update(state="accepted", baseline_version_id=str(trip.current_version_id),
                            scope=resolution.scope.to_dict())
            trip = deepcopy(trip)
            trip.operation_id, trip.run_id = message_id, uuid7()
            trip.revision = revision
            staged_trip = trip
            periods = {"day": "全天", "morning": "上午", "afternoon": "下午", "evening": "晚上"}
            exclusions = "，排除" + "、".join(resolution.scope.excluded_item_names) if resolution.scope.excluded_item_names else ""
            reply = f"正在修改第{resolution.scope.day_number}天{periods[resolution.scope.period]}{exclusions}，该范围内活动将重新安排，其余安排保留。原方案仍可查看。"
        elif resolution.mode == "partial":
            reply = "当前方案尚无可用的完整版本基线，暂不能安全局部修改。原方案仍可查看。"
        assistant = Message(id=uuid5(message_id, "assistant"), conversation_id=conversation_id,
                            role=MessageRole.ASSISTANT, content=reply)
        result = TurnResult(parsed, user_message, assistant, trip, revision)
        kwargs = {"trip": staged_trip, "assistant": assistant}
        if staged_trip is not None:
            kwargs["revision"] = revision
        staged = await self.operations.complete_response(message_id, encode(result), 200, **kwargs)
        return result, staged

    @staticmethod
    def _trip(trip, user_id, conversation_id, destination, date_range, preferences, operation_id):
        trip = deepcopy(trip) if trip is not None else Trip(user_id, destination, date_range, preferences, conversation_id=conversation_id)
        trip.destination, trip.date_range, trip.preferences = destination, date_range, preferences
        trip.status, trip.operation_id, trip.run_id = TripStatus.PLANNING, operation_id, uuid7()
        trip.revision = {"mode": "full", "state": "accepted", "baseline_version_id": str(trip.current_version_id) if trip.current_version_id else None}
        return trip

    async def create_trip(self, user_id, destination, date_range, preferences, conversation_id, *, operation_id, context=None):
        validate_trip_requirements(destination, date_range, preferences)
        payload = encode({"destination": destination, "date_range": date_range, "preferences": preferences})
        op = await self.operations.reserve(operation_id, user_id, "create", conversation_id, payload)
        replay_error(op)
        if op.response is not None:
            return trip_from(op.response["trip"]), op.response["created"]
        try:
            owned, existing = await self.reads.context(conversation_id, user_id)
            if owned is None:
                raise ConversationNotFoundError("conversation not found or not owned")
            trip = self._trip(existing, user_id, conversation_id, destination, date_range, preferences, operation_id)
            created = existing is None
            staged = await self.operations.complete_response(operation_id, {"trip": encode(trip), "created": created}, 201 if created else 200, trip=trip)
            await self._dispatch(staged, trip, user_id, context)
            return trip, created
        except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001 - Persist every admitted failure before surfacing it.
            await self._failed(op, exc)

    async def retry_generation(self, conversation_id, user_id, operation_id, *, source_run_id=None):
        op = await self.operations.reserve(operation_id, user_id, "retry", conversation_id, {"source_run_id": str(source_run_id)} if source_run_id else {})
        replay_error(op)
        if op.response is not None:
            return trip_from(op.response["trip"])
        try:
            with operation_context(op):
                async with managed_operation(self.operations, op), asyncio.timeout(self.parse_timeout_seconds):
                    owned, trip = await self.reads.context(conversation_id, user_id)
                    if owned is None or trip is None:
                        raise ConversationNotFoundError("trip not found or not owned")
                    if trip.status == TripStatus.GENERATED:
                        revision = await self.reads.failed_revision(conversation_id, user_id, source_run_id=source_run_id)
                        if not isinstance(revision, dict) or revision.get("mode") != "partial":
                            raise ConversationMessageConflictError("没有可重试的局部修改。")
                        if revision.get("baseline_version_id") != str(trip.current_version_id):
                            raise PlanningAdmissionError("stale_itinerary_version", http_status=409)
                        trip = deepcopy(trip)
                        trip.operation_id, trip.run_id = operation_id, uuid7()
                        trip.revision = revision
                        context = None
                        staged = await self.operations.complete_response(operation_id, {"trip": encode(trip)}, 200,
                                                                         trip=trip, revision=revision)
                    else:
                        messages = owned[1]
                        if trip.status != TripStatus.PLANNING or not any(m.type == MessageType.GENERATION_FAILED for m in messages):
                            raise ConversationMessageConflictError("generation has not failed")
                        latest = next((m for m in reversed(messages) if m.role == MessageRole.USER and m.type is None), None)
                        if latest is None:
                            raise ConversationMessageConflictError("no planning turn to retry")
                        context = build_planning_context(messages, conversation_id, latest.id, latest.content, trip=trip)
                        parsed = await self.extractor.parse(latest.content, context=context)
                        validate_parsed_requirement(parsed)
                        if not parsed.is_complete:
                            raise ConversationMessageConflictError("requirements are incomplete")
                        context = with_requirement(context, parsed)
                        destination, dates, preferences = parsed.to_create_params()
                        trip = self._trip(trip, user_id, conversation_id, destination, dates, preferences, operation_id)
                        staged = await self.operations.complete_response(operation_id, {"trip": encode(trip)}, 200, trip=trip)
            await self._dispatch(staged, trip, user_id, context)
            return trip
        except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001 - Persist every admitted failure before surfacing it.
            await self._failed(op, exc)
