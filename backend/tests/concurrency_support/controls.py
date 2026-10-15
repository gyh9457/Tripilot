"""Test-only request barriers and observed supplier counters."""

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request

Operation = Literal[
    "llm.requirement_incomplete", "llm.requirement_dates", "llm.requirement_confirm",
    "llm.generation_tools", "llm.generation_plan", "llm.generation_fallback",
    "mcp.initialize", "mcp.notifications/initialized", "mcp.notifications/cancelled",
    "mcp.tools/list", "mcp.tools/call", "mcp.ping",
]


class OperationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delay_seconds: float = Field(default=0, ge=0, le=300)
    block: bool = False
    outcome: Literal["success", "http500", "timeout"] = "success"
    timeout_seconds: float = Field(default=300, gt=0, le=300)


class ConfigureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operations: dict[Operation, OperationConfig]


class ReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operations: list[Operation] | None = None


class ConcurrencyControls:
    def __init__(self, persist):
        self.persist = persist
        self.configs = {}
        self.gates = {}
        self.counters = {}
        self.journal = []
        self.sequence = 0
        self.sessions = {}
        self.clear()

    @property
    def active(self):
        return any(value["current"] for value in self.counters.values())

    def clear(self):
        self.configs.clear()
        self.gates.clear()
        self.counters = {group: {"current": 0, "peak": 0} for group in ("llm", "mcp", "mcp_sessions")}
        self.journal.clear()
        self.sequence = 0

    def configure(self, body):
        self.configs = body.operations
        self.gates = {operation: asyncio.Event() for operation in body.operations}

    def release(self, operations):
        for operation in self.gates if operations is None else operations:
            if operation in self.gates:
                self.gates[operation].set()

    def snapshot(self):
        return {"counters": self.counters, "journal": self.journal,
                "operations": {operation: config.model_dump() for operation, config in self.configs.items()}}

    def start(self, operation, group):
        self.sequence += 1
        token = self.sequence
        for key in (group, operation):
            counter = self.counters.setdefault(key, {"current": 0, "peak": 0})
            counter["current"] += 1
            counter["peak"] = max(counter["peak"], counter["current"])
        self.journal.append({"call_id": token, "operation": operation, "group": group,
                             "event": "start", "time": time.monotonic()})
        self.persist()
        return token

    def end(self, token, operation, group, outcome):
        for key in (group, operation):
            self.counters[key]["current"] -= 1
        self.journal.append({"call_id": token, "operation": operation, "group": group,
                             "event": "end", "time": time.monotonic(), "outcome": outcome})
        self.persist()

    @asynccontextmanager
    async def call(self, operation, request):
        group = operation.split(".", 1)[0]
        token = self.start(operation, group)
        outcome = "cancelled"
        try:
            config = self.configs.get(operation, OperationConfig())
            gate = self.gates.get(operation)
            began = time.monotonic()
            connection = Request(request.scope, receive=request.scope["supplier_receive"])
            while True:
                if await connection.is_disconnected():
                    outcome = "disconnected"
                    break
                elapsed = time.monotonic() - began
                released = gate is not None and gate.is_set()
                waiting = (elapsed < config.delay_seconds
                           or (config.block and not released)
                           or (config.outcome == "timeout" and not released))
                if not waiting:
                    outcome = config.outcome
                    break
                if elapsed >= config.timeout_seconds:
                    outcome = "timeout"
                    break
                await asyncio.sleep(0.01)
            yield outcome
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            self.end(token, operation, group, outcome)

    def open_session(self, session_id, pending=None):
        if session_id not in self.sessions:
            self.sessions[session_id] = pending if pending is not None else self.start("mcp.session", "mcp_sessions")

    def close_session(self, session_id, outcome):
        token = self.sessions.pop(session_id, None)
        if token is not None:
            self.end(token, "mcp.session", "mcp_sessions", outcome)


class SessionObserver:
    """Observe SDK session headers, DELETE and the long-lived GET disconnect."""

    def __init__(self, app, controls):
        self.app = app
        self.controls = controls

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            # BaseHTTPMiddleware's task-based receive cannot be polled reliably
            # with Request.is_disconnected's immediately cancelled scope.
            scope["supplier_receive"] = receive
        if scope["type"] != "http" or scope["path"] != "/mcp":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        session_id = headers.get(b"mcp-session-id", b"").decode()
        disconnected = False

        async def observed_receive():
            nonlocal disconnected
            message = await receive()
            if message["type"] == "http.disconnect":
                disconnected = True
            return message

        async def observed_send(message):
            if message["type"] == "http.response.start" and message["status"] < 400:
                response_headers = dict(message.get("headers", []))
                returned_id = response_headers.get(b"mcp-session-id")
                if returned_id and scope["method"] == "POST":
                    pending = scope.pop("supplier_pending_session", None)
                    self.controls.open_session(returned_id.decode(), pending)
                if scope["method"] == "GET" and session_id:
                    self.controls.open_session(session_id)
                if scope["method"] == "DELETE":
                    self.controls.close_session(session_id, "closed")
            await send(message)

        try:
            await self.app(scope, observed_receive, observed_send)
        finally:
            pending = scope.pop("supplier_pending_session", None)
            if pending is not None:
                self.controls.end(pending, "mcp.session", "mcp_sessions", "initialization_failed")
            if scope["method"] == "GET" and disconnected:
                self.controls.close_session(session_id, "disconnected")
