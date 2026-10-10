from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class GenerationTelemetry:
    llm_calls: int = 0
    mcp_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    has_input_tokens: bool = False
    has_output_tokens: bool = False
    cost_usd: float = 0.0
    has_cost: bool = False
    retries: int = 0


_current: ContextVar[GenerationTelemetry | None] = ContextVar(
    "generation_telemetry", default=None
)


@contextmanager
def generation_telemetry() -> Generator[GenerationTelemetry]:
    stats = GenerationTelemetry()
    token = _current.set(stats)
    try:
        yield stats
    finally:
        _current.reset(token)


def record_llm_usage(
    input_tokens: int | None,
    output_tokens: int | None,
    cost_usd: float | None,
) -> None:
    stats = _current.get()
    if stats is None:
        return
    stats.llm_calls += 1
    if input_tokens is not None:
        stats.input_tokens += input_tokens
        stats.has_input_tokens = True
    if output_tokens is not None:
        stats.output_tokens += output_tokens
        stats.has_output_tokens = True
    if cost_usd is not None:
        stats.cost_usd += cost_usd
        stats.has_cost = True


def record_mcp_call() -> None:
    stats = _current.get()
    if stats is not None:
        stats.mcp_calls += 1


def record_retry() -> None:
    stats = _current.get()
    if stats is not None:
        stats.retries += 1


def set_generation_attributes(span, stats: GenerationTelemetry) -> None:
    span.set_attribute("tripilot.llm.call_count", stats.llm_calls)
    span.set_attribute("tripilot.mcp.call_count", stats.mcp_calls)
    if stats.has_input_tokens:
        span.set_attribute("tripilot.gen_ai.input_tokens", stats.input_tokens)
    if stats.has_output_tokens:
        span.set_attribute("tripilot.gen_ai.output_tokens", stats.output_tokens)
    span.set_attribute("tripilot.retry.count", stats.retries)
    if stats.has_cost:
        span.set_attribute("tripilot.gen_ai.cost.usd", stats.cost_usd)
