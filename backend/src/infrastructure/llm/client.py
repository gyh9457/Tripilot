import asyncio
from math import isfinite
from typing import cast

from litellm import (
    ModelResponse,
    acompletion,
    completion_cost,
    get_model_info,
    stream_chunk_builder,
)
from litellm.exceptions import RateLimitError, Timeout
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from src.application.model_actor import current_model_actor
from src.domain.exceptions import ModelUnavailableError
from src.infrastructure.config import settings
from src.infrastructure.external_capacity import external_permit
from src.infrastructure.llm.plan_preview import PlanPreview, preview_config
from src.infrastructure.llm.prompt_tracking import PromptCall, observe_prompt_call
from src.infrastructure.model_quota import get_model_quota
from src.infrastructure.observability.diagnostics import configure_diagnostics
from src.infrastructure.observability.generation import record_llm_usage
from src.infrastructure.observability.metrics import record_llm_call, record_llm_response
from src.infrastructure.runtime_resources import get_model_client

tracer = trace.get_tracer(__name__)


def _llm_error_type(exc: BaseException) -> str:
    if isinstance(exc, asyncio.CancelledError):
        return "worker_cancelled"
    if isinstance(exc, (Timeout, TimeoutError)):
        return "llm_timeout"
    if isinstance(exc, RateLimitError):
        return "llm_rate_limited"
    return "llm_provider"


def _usage_value(usage, *names: str) -> int | None:
    if usage is None:
        return None
    for name in names:
        value = getattr(usage, name, None)
        if type(value) is int and value >= 0:
            return value
    return None


def _cost_unknown_reason(
    response: ModelResponse, request_model: str, input_tokens: int | None,
    output_tokens: int | None, cost: float | None,
) -> str | None:
    if input_tokens is None or output_tokens is None:
        return "usage_missing"
    model = getattr(response, "model", None) or request_model
    try:
        info = get_model_info(model=model)
        prices: list[float] = []
        for key in ("input_cost_per_token", "output_cost_per_token"):
            price = info.get(key)
            if not isinstance(price, (int, float)) or isinstance(price, bool):
                return "price_unknown"
            if not isfinite(price) or price < 0:
                return "price_unknown"
            prices.append(price)
    except Exception:  # noqa: BLE001 - LiteLLM can raise provider-specific pricing errors.
        return "price_unknown"
    if cost is None or not isfinite(cost) or cost < 0:
        return "calculation_failed"
    if cost == 0 and any(tokens > 0 and price > 0 for tokens, price in zip((input_tokens, output_tokens), prices, strict=True)):
        return "calculation_failed"
    return None


def _observe_response(span, response: ModelResponse, request_model: str) -> None:
    usage = getattr(response, "usage", None)
    input_tokens = _usage_value(usage, "prompt_tokens", "input_tokens")
    output_tokens = _usage_value(usage, "completion_tokens", "output_tokens")
    response_model = getattr(response, "model", None)
    if response_model:
        span.set_attribute("gen_ai.response.model", response_model)
    span.set_attribute("gen_ai.request.model", request_model)
    if input_tokens is not None:
        span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
    if output_tokens is not None:
        span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
    finish_reason = getattr(response.choices[0], "finish_reason", None) if response.choices else None
    if finish_reason:
        span.set_attribute("gen_ai.response.finish_reasons", [str(finish_reason)])
    try:
        cost = float(completion_cost(completion_response=response))
    except Exception:  # noqa: BLE001 — supplier pricing metadata may be unavailable
        cost = None
    if cost is not None:
        span.set_attribute("tripilot.gen_ai.cost.usd", cost)
    record_llm_usage(input_tokens, output_tokens, cost)
    record_llm_call(request_model, "success")
    unknown_reason = _cost_unknown_reason(response, request_model, input_tokens, output_tokens, cost)
    record_llm_response(request_model, input_tokens, output_tokens, cost, unknown_reason)


def _resolve_model(model: str | None) -> str:
    """解析模型标识：无 provider 前缀时按 OpenAI 兼容端点路由。

    供 `llm_complete` 与 `llm_chat` 共用，避免重复实现。
    """
    resolved = model or settings.llm_model
    if resolved and "/" not in resolved:
        resolved = f"openai/{resolved}"
    return resolved


async def _admit(model: str | None) -> str:
    configure_diagnostics(settings)
    actor = current_model_actor()
    configured = settings.llm_model
    if not configured or not settings.llm_base_url or not settings.llm_api_key or (model is not None and _resolve_model(model) != _resolve_model(None)):
        raise ModelUnavailableError("模型服务配置不可用，请联系管理员。")
    await get_model_quota().consume(actor)
    return _resolve_model(None)


async def _request(*, prompt_tracking: PromptCall | None = None, **kwargs):
    # Kimi K3 fixes sampling parameters; let its provider supply the supported default.
    if kwargs.get("model", "").rsplit("/", 1)[-1] == "kimi-k3":
        kwargs.pop("temperature", None)
    kwargs["client"] = get_model_client()
    observe_prompt_call(
        trace.get_current_span(), prompt_tracking.identity if prompt_tracking else None,
        prompt_tracking.stage if prompt_tracking else 'initial',
        kwargs.get('tools'), kwargs['model'], timeout_seconds=kwargs.get('timeout'),
        temperature=kwargs.get('temperature'), max_tokens=kwargs.get('max_tokens'),
    )
    # Bound the entire supplier operation as well as each SDK network timeout.
    async with asyncio.timeout(settings.model_timeout_seconds):
        return await acompletion(**kwargs)


async def _llm_complete(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
    prompt_tracking: PromptCall | None = None,
) -> str:
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
    resolved_model = await _admit(model)
    with tracer.start_as_current_span(
        "gen_ai.chat", record_exception=False
    ) as span:
        try:
            response = cast(
                ModelResponse,
                await _request(
                    prompt_tracking=prompt_tracking,
                    model=resolved_model,
                    api_base=settings.llm_base_url or None,
                    api_key=settings.llm_api_key or None,
                    messages=messages,
                    temperature=0.7,
                    stream=False,
                    drop_params=True,
                    timeout=settings.model_timeout_seconds,
                    num_retries=0,
                    max_retries=0,
                ),
            )
        except (Exception, asyncio.CancelledError) as exc:
            record_llm_call(resolved_model, "failure", _llm_error_type(exc))
            span.set_attribute("error.type", _llm_error_type(exc))
            span.set_status(Status(StatusCode.ERROR))
            raise
        _observe_response(span, response, resolved_model)
    content = response.choices[0].message.content
    if content is None:
        raise RuntimeError("LLM 返回内容为空")
    return content


async def _llm_chat(
    messages: list[dict],
    *,
    tools: list[dict] | None = None,
    model: str | None = None,
    prompt_tracking: PromptCall | None = None,
) -> ModelResponse:
    """带工具调用的模型对话，返回完整 `ModelResponse`（含 `tool_calls`）。

    规划链路通过此接口保留数据来源、原生角色及已完成的工具消息。
    """
    resolved_model = await _admit(model)
    preview = preview_config.get()
    with tracer.start_as_current_span(
        "gen_ai.chat", record_exception=False
    ) as span:
        if prompt_tracking and prompt_tracking.identity.prompt_id in {"trip_plan", "trip_revision"}:
            span.set_attribute("tripilot.map_context.mode", settings.planning_map_context_mode)
        try:
            async with asyncio.timeout(settings.model_timeout_seconds):
                if preview is not None:
                    span.add_event("planning.stream.request_started")
                result = await _request(
                    prompt_tracking=prompt_tracking,
                    model=resolved_model,
                    api_base=settings.llm_base_url or None,
                    api_key=settings.llm_api_key or None,
                    messages=messages,
                    tools=tools,
                    tool_choice="auto" if tools else None,
                    temperature=0.7,
                    stream=preview is not None,
                    drop_params=True,
                    timeout=settings.model_timeout_seconds,
                    num_retries=0,
                    max_retries=0,
                    **({"stream_options": {"include_usage": True}} if preview else {}),
                )
                if preview is not None and not isinstance(result, ModelResponse):
                    response = await _collect_chat_stream(result, PlanPreview(*preview), messages)
                else:
                    response = cast(ModelResponse, result)
        except (Exception, asyncio.CancelledError) as exc:
            record_llm_call(resolved_model, "failure", _llm_error_type(exc))
            span.set_attribute("error.type", _llm_error_type(exc))
            span.set_status(Status(StatusCode.ERROR))
            raise
        _observe_response(span, response, resolved_model)
        return response


async def _collect_chat_stream(stream, preview: PlanPreview, messages: list[dict]) -> ModelResponse:
    chunks = []
    span = trace.get_current_span()
    seen_content = False
    seen_tool_call = False
    try:
        async for chunk in stream:
            chunks.append(chunk)
            for choice in chunk.choices:
                if choice.index != 0:
                    continue
                if choice.delta.tool_calls:
                    seen_tool_call = True
                    await preview.suppress()
                elif choice.delta.content:
                    if not seen_content and choice.delta.content.strip():
                        span.add_event("planning.stream.first_content")
                        seen_content = True
                    await preview.feed(choice.delta.content)
        if seen_content or seen_tool_call:
            span.add_event("planning.stream.ended")
    finally:
        await stream.aclose()
    response = stream_chunk_builder(chunks, messages=messages)
    if not isinstance(response, ModelResponse) or not response.choices:
        raise RuntimeError("LLM stream returned no response")
    return response


async def llm_complete(system_prompt: str, user_prompt: str, *, model: str | None = None,
                       prompt_tracking: PromptCall | None = None) -> str:
    async with external_permit("model"):
        return await _llm_complete(system_prompt, user_prompt, model=model, prompt_tracking=prompt_tracking)


async def llm_chat(messages: list[dict], *, tools: list[dict] | None = None, model: str | None = None,
                   prompt_tracking: PromptCall | None = None) -> ModelResponse:
    async with external_permit("model"):
        return await _llm_chat(messages, tools=tools, model=model, prompt_tracking=prompt_tracking)
