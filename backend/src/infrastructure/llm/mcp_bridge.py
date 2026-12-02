"""高德官方 MCP 服务的桥接层。

在单次行程生成内为 LLM 提供真实地图工具（POI / 坐标 / 路线 / 天气等），
并在不可用时静默降级为纯模型（见 spec R3 / R4 / R6）。

设计要点（design.md D1 / D2 / D4）：
- **连接按「单次生成」复用**：一次生成内所有工具调用共用同一条连接与
  `ClientSession`，不再每次调用都重新建连 + `initialize`（实测这是最大的无效开销，
  也是旧实现里调用超时频发的主因）。
- 工具 schema 进程内惰性缓存；缓存未命中时由当前会话拉取，与工具调用共用连接。
- 未配置 key / 连接失败 / 鉴权失败 / 配额耗尽 / 网络挂起超时 → 返回 None/空串，不抛异常。
- 建连与单次调用各自受超时约束，避免高德端点不可达时生成被无限挂起。
- 高德免费接口 QPS 上限约 3 次/秒（CUQPS_HAS_EXCEEDED_THE_LIMIT）：进程内**严格令牌桶**
  （burst=1）把出站速率平滑压在限额内 + 命中限流时退避重试（基数 1.1s，跨过 1 秒窗口）。
  跨进程（多个 worker 共用同一 key）的聚合 QPS 令牌桶收敛不了，需部署侧兜底
  （worker 单并发 / Redis 令牌桶 / 升级配额，见 `_RateLimiter` / `_AmapRateLimitError`）。
"""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from src.application.operation_context import current_operation
from src.domain.exceptions import PlanningAdmissionError
from src.domain.interfaces.mcp import ToolExecutionResult, ToolRejectionReason
from src.infrastructure.config import settings
from src.infrastructure.external_capacity import external_permit
from src.infrastructure.llm.map_tool_policy import (
    PolicyError,
    available_tools,
    tool_label,
    validate_arguments,
)
from src.infrastructure.llm.tool_data_authorization import authorized_tool_arguments
from src.infrastructure.observability.generation import record_mcp_call, record_retry
from src.infrastructure.observability.metrics import record_mcp_result, record_mcp_retry
from src.infrastructure.persistence.planning_operations import get_planning_operations

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)
# arq 的 default_log_config 只把 `arq` logger 配成 INFO，应用内 `src.*` logger 仍继承
# root 默认级别 WARNING，导致本模块的 INFO 成功日志被过滤、终端看不到。这里显式挂
# 一个 handler + INFO 级别，保证在 dev / worker 中都能看到高德调用日志（不污染其他 logger）。
logger.setLevel(logging.INFO)
if not logger.handlers:
    _mcp_log_handler = logging.StreamHandler()
    _mcp_log_handler.setFormatter(
        logging.Formatter("%(asctime)s: %(name)s: %(message)s")
    )
    logger.addHandler(_mcp_log_handler)
    logger.propagate = False

_AMAP_MCP_URL = "https://mcp.amap.com/mcp?key={key}"
_MAX_TOOL_RESULT_CHARS = 4000
_MAX_TOOL_EVIDENCE_CHARS = 64 * 1024
# 建立连接（含 initialize）与拉取工具列表的预算（秒）；超时视为不可用、降级纯模型。
_CONNECT_TIMEOUT_SECONDS = 10
# 单次工具调用的执行预算（秒）。连接复用后这笔预算不再包含建连开销，
# 因此比「建连 + 调用」共用一份预算时更从容。
_CALL_TIMEOUT_SECONDS = 30

# 高德免费开发者接口 QPS 上限约 3 次/秒（CUQPS_HAS_EXCEEDED_THE_LIMIT）。
# 令牌桶把「进程内」对高德 MCP 的出站速率压在该限额内；用 burst=1 的严格令牌桶，
# 开局也不突发，让出站速率平滑 ≤3/s 并留出余量（实测单进程串行调用约 2.7/s，
# 仍贴着上限，故不靠突发、靠均匀错开最稳）。跨进程（多个 worker 共用同一 key）
# 无法在此收敛，那是部署侧（worker 单并发 / Redis 令牌桶 / 升级配额）要兜底的边界。
_RATE_LIMIT_QPS = 3.0
_RATE_LIMIT_BURST = 1
# 命中限流后的退避重试：指数退避，最多 3 次。基数取 1.1s（> 高德 1 秒 QPS 窗口），
# 确保退避后重试已跨过限流窗口、而不是还在同一秒窗口里继续被限。0.5s 不够跨窗口，
# 实测会导致重试再次限流、把生成卡在退避循环里（曾出现单任务耗时 248s）。
_RATE_LIMIT_MAX_RETRIES = 3
_RATE_LIMIT_BACKOFF_BASE = 1.1


class _RateLimiter:
    """进程内令牌桶，限制对高德 MCP 的请求速率。

    同一时刻只允许一个协程取令牌（`Lock` 串行化），从而保证整个进程的出站速率
    不超过 `_RATE_LIMIT_QPS`。突发允许的令牌数由 `_RATE_LIMIT_BURST` 控制。
    """

    def __init__(self, rate: float, burst: int) -> None:
        self._rate = rate
        self._burst = float(burst)
        self._tokens = float(burst)
        self._lock = asyncio.Lock()
        self._updated_at = 0.0

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._updated_at == 0.0:
                self._updated_at = now
            else:
                elapsed = now - self._updated_at
                self._tokens = min(self._burst, self._tokens + elapsed * self._rate)
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                self._updated_at = now
                return
            wait = (1.0 - self._tokens) / self._rate
            self._tokens = 0.0
            self._updated_at = now + wait
            await asyncio.sleep(wait)


_RATE_LIMITER = _RateLimiter(_RATE_LIMIT_QPS, _RATE_LIMIT_BURST)


class _AmapRateLimitError(Exception):
    """高德返回限流错误（CUQPS/QPS HAS_EXCEEDED_THE_LIMIT）时由 `_extract_text` 抛出。"""


def _is_rate_limit(body: str) -> bool:
    # 高德限流错误体形如「API 调用失败：CUQPS_HAS_EXCEEDED_THE_LIMIT」。
    return "EXCEEDED_THE_LIMIT" in body


def _extract_text(result: Any, name: str) -> str:
    # 工具返回错误或空结果时不抛异常，若不记日志，模型只会拿到空串并反复重试，
    # 表现为「MCP 全程失败但服务端无异常」。这里显式留痕。
    if getattr(result, "is_error", False):
        # is_error 时高德会把失败原因放在 content 里；不打印就完全看不到根因。
        body = "\n".join(
            b.text for b in getattr(result, "content", []) or []
            if getattr(b, "type", None) == "text"
        )
        if _is_rate_limit(body):
            # 限流需退避重试，用异常把信号传到 call_tool，而不是当作「失败」返回空串
            # 被熔断逻辑快速跳走。
            logger.warning(
                "高德 MCP 返回限流错误: %s",
                name,
            )
            raise _AmapRateLimitError(body or "<无错误体>")
        logger.warning(
            "高德 MCP 工具返回错误结果: %s",
            name,
        )
        return ""
    parts: list[str] = []
    for block in getattr(result, "content", []) or []:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    text = "\n".join(parts)
    if not text.strip():
        logger.warning("高德 MCP 工具返回空结果: %s", name)
    return text[:_MAX_TOOL_EVIDENCE_CHARS + 1]


def _to_schemas(result: Any) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.input_schema,
            },
        }
        for tool in result.tools
    ]


class _SchemaCache:
    """进程内共享的工具 schema 缓存（schema 与 key 绑定，与连接无关）。"""

    def __init__(self) -> None:
        self.value: list[dict] | None = None


async def _check_cancellation():
    operation = current_operation()
    if operation is not None and await get_planning_operations().cancellation_requested(operation.operation_id):
        raise PlanningAdmissionError("operation_cancelled", operation_id=operation.operation_id)


def reject_tool_request(name: str, reason: ToolRejectionReason) -> ToolExecutionResult:
    """A finite, payload-free local result, shared with the model input boundary."""
    policy = reason in {"tool_not_allowed", "contract_unavailable", "unauthorized_data"}
    status = "policy_rejected" if policy else "invalid_arguments"
    if reason == "tool_not_allowed":
        text = "地图工具请求被拒绝（tool_not_allowed），请使用已提供的工具。"
    elif reason == "unauthorized_data":
        text = "地图工具请求包含未获授权的历史数据，已在出站前拒绝；请仅使用当前旅行目标所需信息。"
    elif reason == "contract_unavailable":
        text = "地图工具请求被拒绝（contract_unavailable），请使用其他可用工具或依据已有信息继续。"
    else:
        text = f"地图工具参数无效（{reason}），请按工具参数说明修正。"
    label = tool_label(name)
    logger.info("地图工具请求拒绝: tool=%s reason=%s requested=false", label, reason)
    trace.get_current_span().add_event("mcp.rejected", {
        "tripilot.mcp.tool.name": label, "reason_code": reason, "requested": False,
    })
    record_mcp_result(status, reason, 0, requested=False)
    return ToolExecutionResult(text, False, "not_executed", status=status, reason_code=reason)


class McpSession:
    """单次生成内复用的高德 MCP 会话。

    同一条连接上顺序执行多次工具调用；任何失败都返回空串交由模型兜底，不抛异常。
    """

    def __init__(self, session: ClientSession, cache: _SchemaCache) -> None:
        self._session = session
        self._cache = cache

    async def list_tools(self) -> list[dict] | None:
        """返回 OpenAI tools 格式 schema；命中进程内缓存时不再请求服务端。"""
        if self._cache.value is not None:
            return available_tools(self._cache.value)
        await _check_cancellation()
        with tracer.start_as_current_span("mcp.list_tools", record_exception=False) as span:
            try:
                result = await asyncio.wait_for(
                    self._session.list_tools(), timeout=_CONNECT_TIMEOUT_SECONDS
                )
            except TimeoutError:
                span.set_attribute("error.type", "mcp_timeout")
                span.set_status(Status(StatusCode.ERROR))
                logger.warning("高德 MCP 获取工具列表超时(%ss)", _CONNECT_TIMEOUT_SECONDS)
                return None
            except PlanningAdmissionError:
                raise
            except Exception:
                span.set_attribute("error.type", "mcp_transport")
                span.set_status(Status(StatusCode.ERROR))
                logger.warning("高德 MCP 获取工具列表失败，降级纯模型")
                return None
        schemas = _to_schemas(result)
        self._cache.value = schemas
        return available_tools(schemas)

    async def call_tool(self, name: str, arguments: Any) -> str:
        """在已建立的连接上执行工具；限流时退避重试，其他失败/超时返回空串（模型兜底）。"""
        return (await self.execute_tool(name, arguments)).text

    async def execute_tool(self, name: str, arguments: Any) -> ToolExecutionResult:
        record_mcp_call()
        with tracer.start_as_current_span(
            "mcp.call_tool",
            attributes={"tripilot.mcp.tool.name": tool_label(name)},
            record_exception=False,
        ) as span:
            return await self._call_tool(span, name, arguments)

    async def _call_tool(self, span, name: str, arguments: Any) -> ToolExecutionResult:
        from src.application.planning_activity import current_activity
        from src.domain.value_objects.planning_activity import tool_code, tool_facts
        started = time.perf_counter()
        requested = False
        try:
            await _check_cancellation()
            try:
                arguments = validate_arguments(name, arguments)
            except PolicyError as exc:
                return reject_tool_request(name, exc.reason)
            if not authorized_tool_arguments(arguments):
                return reject_tool_request(name, "unauthorized_data")
            tools = await self.list_tools()
            schema = next((tool["function"]["parameters"] for tool in tools or []
                           if tool["function"]["name"] == name), None)
            if schema is None:
                return reject_tool_request(name, "contract_unavailable")
            try:
                arguments = validate_arguments(name, arguments, schema)
            except PolicyError as exc:
                return reject_tool_request(name, exc.reason)
            recorder = current_activity()
            activity_id, code = uuid4(), tool_code(name)
            category, subject, count = 'unknown', None, None

            async def finish(
                text: str, error_type: str = "none", *, complete_text: str | None = None,
            ) -> ToolExecutionResult:
                outcome = category if error_type == 'none' else 'not_executed' if not requested else 'empty' if error_type == 'mcp_empty_result' else 'failed'
                if recorder and requested:
                    await recorder.emit(activity_id, 'tool', code, 'succeeded' if outcome == 'valid' else 'failed',
                                        subject=subject, count=count)
                record_mcp_result(
                    "success" if error_type == "none" else "failure",
                    error_type, time.perf_counter() - started, requested=requested,
                )
                return ToolExecutionResult(text, requested, outcome, subject, count,
                                           "success" if error_type == "none" else "provider_failure",
                                           error_type, complete_text=complete_text)

            # 出站前先取令牌，把速率压在免费限额内（3 次/秒），避免瞬时多发触发限流。
            # 每次重试前也重新取令牌：否则重试调用不受令牌桶约束，可能在退避间隙
            # 立即又打给高德形成补刀，反而加重限流。
            for attempt in range(_RATE_LIMIT_MAX_RETRIES + 1):
                await _check_cancellation()
                await _RATE_LIMITER.acquire()
                await _check_cancellation()
                if attempt > 0:
                    record_mcp_retry()
                if not requested and recorder:
                    await recorder.emit(activity_id, 'tool', code, 'running')
                try:
                    requested = True
                    result = await asyncio.wait_for(
                        self._session.call_tool(name, arguments),
                        timeout=_CALL_TIMEOUT_SECONDS,
                    )
                    # _extract_text 遇限流错误会抛 _AmapRateLimitError，须在同一 try 内
                    # 才能被下面的退避重试捕获，而不是冒泡成「失败」被熔断逻辑跳过。
                    raw = _extract_text(result, name)
                    text = raw[:_MAX_TOOL_RESULT_CHARS]
                    complete_text = raw if len(raw) <= _MAX_TOOL_EVIDENCE_CHARS else None
                    data = getattr(result, 'structured_content', None)
                    if not isinstance(data, dict):
                        try:
                            data = json.loads(text)
                        except (ValueError, TypeError):
                            data = None
                    category, subject, count = tool_facts(data)
                except TimeoutError:
                    span.set_attribute("error.type", "mcp_timeout")
                    span.set_status(Status(StatusCode.ERROR))
                    logger.warning(
                        "高德 MCP 工具调用超时(%ss)，模型兜底: %s",
                        _CALL_TIMEOUT_SECONDS,
                        name,
                    )
                    return await finish("", "mcp_timeout")
                except _AmapRateLimitError:
                    record_retry()
                    span.add_event(
                        "retry",
                        {"component": "mcp", "reason": "rate_limited", "attempt": attempt + 1},
                    )
                    # 高德按秒窗口限流：退避后重试，而不是当作「失败」立即返空串
                    # （否则会被连续失败熔断逻辑当掉、模型直接收尾拿不到数据）。
                    delay = _RATE_LIMIT_BACKOFF_BASE * (2 ** attempt)
                    logger.warning(
                        "高德 MCP 限流，退避 %.1fs 后重试(%d/%d): %s",
                        delay, attempt + 1, _RATE_LIMIT_MAX_RETRIES, name,
                    )
                    await asyncio.sleep(delay)
                    continue
                except PlanningAdmissionError:
                    raise
                except Exception:
                    span.set_attribute("error.type", "mcp_transport")
                    span.set_status(Status(StatusCode.ERROR))
                    logger.warning("高德 MCP 工具调用失败，模型兜底: %s", name)
                    return await finish("", "mcp_transport")
                if text.strip():
                    logger.info("高德 MCP 工具调用成功: %s", name)
                return await finish(
                    text, "none" if text.strip() else "mcp_empty_result", complete_text=complete_text,
                )
            span.set_attribute("error.type", "mcp_rate_limited")
            span.set_status(Status(StatusCode.ERROR))
            logger.warning("高德 MCP 限流重试耗尽，模型兜底: %s", name)
            return await finish("", "mcp_rate_limited")
        except (asyncio.CancelledError, PlanningAdmissionError) as exc:
            reason = "worker_cancelled" if isinstance(exc, asyncio.CancelledError) else exc.code
            record_mcp_result("failure", reason, time.perf_counter() - started, requested=requested)
            raise
        finally:
            span.set_attribute("tripilot.mcp.requested", requested)



class AmapMcpBridge:
    """高德 MCP 桥接层，对应 `McpToolProvider` 契约。"""

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = api_key
        self._schema_cache = _SchemaCache()

    @property
    def enabled(self) -> bool:
        return bool(self._api_key)

    @contextlib.asynccontextmanager
    async def _open_session(self) -> AsyncIterator[McpSession | None]:
        """建立本次生成复用的 MCP 会话；不可用时 yield None（调用方降级纯模型）。"""
        if not self.enabled:
            yield None
            return
        stack = contextlib.AsyncExitStack()
        try:
            async with asyncio.timeout(_CONNECT_TIMEOUT_SECONDS):
                session = await self._open(stack)
        except asyncio.CancelledError:
            await stack.aclose()
            raise
        except PlanningAdmissionError:
            await stack.aclose()
            raise
        except TimeoutError:
            logger.warning(
                "高德 MCP 建立连接超时(%ss)，降级纯模型", _CONNECT_TIMEOUT_SECONDS
            )
            await stack.aclose()
            yield None
            return
        except Exception:
            logger.warning("高德 MCP 建立连接失败，降级纯模型")
            await stack.aclose()
            yield None
            return
        try:
            yield McpSession(session, self._schema_cache)
        finally:
            await stack.aclose()

    @contextlib.asynccontextmanager
    async def open_session(self) -> AsyncIterator[McpSession | None]:
        if not self.enabled:
            yield None
            return
        async with external_permit("mcp"):
            async with self._open_session() as session:
                yield session

    async def _open(self, stack: contextlib.AsyncExitStack) -> ClientSession:
        url = _AMAP_MCP_URL.format(key=self._api_key)
        client = await stack.enter_async_context(httpx2.AsyncClient(
            # Legacy MCP sends cancellation notifications and DELETE while the
            # SSE subscription and tools/call POST are both still in flight.
            # Reserve a control connection so cancellation cannot wait on itself.
            limits=httpx2.Limits(max_connections=3, max_keepalive_connections=3),
            timeout=_CALL_TIMEOUT_SECONDS))
        read_stream, write_stream = await stack.enter_async_context(
            streamable_http_client(url, http_client=client)
        )
        session = await stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await _check_cancellation()
        await session.initialize()
        return session

    async def list_tools(self) -> list[dict] | None:
        """返回 OpenAI tools 格式的 schema 列表；不可用返回 None。"""
        if not self.enabled:
            return None
        if self._schema_cache.value is not None:
            return available_tools(self._schema_cache.value)
        async with self.open_session() as mcp:
            if mcp is None:
                return None
            return await mcp.list_tools()

    async def call_tool(self, name: str, arguments: Any) -> str:
        """兼容字符串接口，所有调用委托受控的结构化执行入口。"""
        return (await self.execute_tool(name, arguments)).text

    async def execute_tool(self, name: str, arguments: Any) -> ToolExecutionResult:
        """单次受控调用；本地可判定的拒绝发生在建连和容量申请之前。"""
        await _check_cancellation()
        try:
            arguments = validate_arguments(name, arguments)
        except PolicyError as exc:
            return reject_tool_request(name, exc.reason)
        if not authorized_tool_arguments(arguments):
            return reject_tool_request(name, "unauthorized_data")
        unavailable = ToolExecutionResult("", False, "not_executed",
                                          status="provider_failure", reason_code="mcp_unavailable")
        if not self.enabled:
            return unavailable
        async with self.open_session() as mcp:
            if mcp is None:
                return unavailable
            return await mcp.execute_tool(name, arguments)


amap_bridge = AmapMcpBridge(settings.amap_mcp_key)
