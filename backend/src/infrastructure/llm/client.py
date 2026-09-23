from typing import cast

from litellm import ModelResponse, acompletion, completion_cost
from litellm.exceptions import RateLimitError, Timeout
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from src.infrastructure.config import settings
from src.infrastructure.observability.generation import record_llm_usage

tracer = trace.get_tracer(__name__)


def _llm_error_type(exc: Exception) -> str:
    if isinstance(exc, Timeout):
        return "llm_timeout"
    if isinstance(exc, RateLimitError):
        return "llm_rate_limited"
    return "llm_provider"


def _usage_value(usage, *names: str) -> int | None:
    if usage is None:
        return None
    for name in names:
        value = getattr(usage, name, None)
        if type(value) is int:
            return value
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
    finish_reason = getattr(response.choices[0], "finish_reason", None)
    if finish_reason:
        span.set_attribute("gen_ai.response.finish_reasons", [str(finish_reason)])
    try:
        cost = float(completion_cost(completion_response=response))
    except Exception:
        cost = None
    if cost is not None:
        span.set_attribute("tripilot.gen_ai.cost.usd", cost)
    record_llm_usage(input_tokens, output_tokens, cost)


def _resolve_model(model: str | None) -> str:
    """解析模型标识：无 provider 前缀时按 OpenAI 兼容端点路由。

    供 `llm_complete` 与 `llm_chat` 共用，避免重复实现。
    """
    resolved = model or settings.llm_model
    if resolved and "/" not in resolved:
        resolved = f"openai/{resolved}"
    return resolved


async def llm_complete(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
) -> str:
    resolved_model = _resolve_model(model)
    with tracer.start_as_current_span(
        "gen_ai.chat", record_exception=False
    ) as span:
        try:
            response = cast(
                ModelResponse,
                await acompletion(
                    model=resolved_model,
                    api_base=settings.llm_base_url or None,
                    api_key=settings.llm_api_key or None,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.7,
                    stream=False,
                    drop_params=True,
                    timeout=120,
                ),
            )
        except Exception as exc:
            span.set_attribute("error.type", _llm_error_type(exc))
            span.set_status(Status(StatusCode.ERROR))
            raise
        _observe_response(span, response, resolved_model)
    content = response.choices[0].message.content
    if content is None:
        raise RuntimeError("LLM 返回内容为空")
    return content


async def llm_chat(
    messages: list[dict],
    *,
    tools: list[dict] | None = None,
    model: str | None = None,
) -> ModelResponse:
    """带工具调用的模型对话，返回完整 `ModelResponse`（含 `tool_calls`）。

    仅用于需要工具调用的生成链路；纯文本场景仍用 `llm_complete`。
    """
    resolved_model = _resolve_model(model)
    with tracer.start_as_current_span(
        "gen_ai.chat", record_exception=False
    ) as span:
        try:
            response = cast(
                ModelResponse,
                await acompletion(
                    model=resolved_model,
                    api_base=settings.llm_base_url or None,
                    api_key=settings.llm_api_key or None,
                    messages=messages,
                    tools=tools,
                    tool_choice="auto" if tools else None,
                    temperature=0.7,
                    stream=False,
                    drop_params=True,
                    timeout=120,
                ),
            )
        except Exception as exc:
            span.set_attribute("error.type", _llm_error_type(exc))
            span.set_status(Status(StatusCode.ERROR))
            raise
        _observe_response(span, response, resolved_model)
        return response
