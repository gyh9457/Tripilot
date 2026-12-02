"""Test-only OpenAI and MCP supplier service; run with python -m."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.tools.base import Tool
from mcp.types import ClientNotification, ClientRequest, JSONRPCNotification, JSONRPCRequest
from pydantic import BaseModel, TypeAdapter, ValidationError

from tests.browser_support.scenarios import (
    POI_RESULT,
    REVISION_POI_RESULT,
    classify_request,
    response_message,
)
from tests.concurrency_support.controls import (
    ConcurrencyControls,
    ConfigureRequest,
    ReleaseRequest,
    SessionObserver,
)
from tests.map_tools import schema as tool_schema

_CLIENT_REQUEST_ADAPTER = TypeAdapter(ClientRequest)
_CLIENT_NOTIFICATION_ADAPTER = TypeAdapter(ClientNotification)


class ResetRequest(BaseModel):
    scenario: Literal["success", "failure"]


def create_app(*, gate_timeout: float = 30, transport_security=None,
               browser_gate: bool = True, stateful_mcp: bool = False) -> FastAPI:
    scenario = "success"
    calls: list[dict] = []
    violations: list[str] = []
    known_mcp_requests: set[tuple[str | None, int | str]] = set()
    released = asyncio.Event()
    results_dir = os.environ.get("E2E_RESULTS_DIR")

    def snapshot() -> dict:
        return {"scenario": scenario, "calls": calls, "violations": violations, "released": released.is_set()}

    def persist() -> None:
        if results_dir:
            directory = Path(results_dir)
            directory.mkdir(parents=True, exist_ok=True)
            temporary = directory / "fake-records.json.tmp"
            temporary.write_text(json.dumps(snapshot(), ensure_ascii=False), encoding="utf-8")
            temporary.replace(directory / "fake-records.json")
            concurrency = directory / "fake-concurrency.json.tmp"
            concurrency.write_text(json.dumps(controls.snapshot()), encoding="utf-8")
            concurrency.replace(directory / "fake-concurrency.json")

    controls = ConcurrencyControls(persist)

    async def maps_text_search(keywords: str, city: str | None = None, types: str | None = None) -> str:
        """Search deterministic Xiamen POIs; keywords is required."""
        if keywords not in ("鼓浪屿", "南普陀寺", "厦门博物馆") or city not in (None, "厦门"):
            violations.append("unexpected maps_text_search arguments")
            raise ValueError("unexpected maps_text_search arguments")
        return json.dumps(REVISION_POI_RESULT if keywords == "厦门博物馆" else POI_RESULT, ensure_ascii=False)

    # Mirror the official flat MCP contract instead of Python's nullable annotations.
    tool = Tool.from_function(maps_text_search, structured_output=False)
    tool.parameters = tool_schema("maps_text_search")
    mcp = MCPServer("Tripilot browser E2E maps", tools=[tool])
    mcp_app = mcp.streamable_http_app(json_response=True, stateless_http=not stateful_mcp,
                                    transport_security=transport_security)

    @asynccontextmanager
    async def lifespan(app):
        async with mcp_app.router.lifespan_context(mcp_app):
            yield

    app = FastAPI(lifespan=lifespan)

    def error(message: str, code: str = "e2e_contract_violation") -> JSONResponse:
        persist()
        return JSONResponse(status_code=400, content={"error": {
            "message": message, "type": "invalid_request_error", "code": code,
        }})

    @app.middleware("http")
    async def record_mcp(request: Request, call_next):
        if request.url.path == "/mcp" and request.method == "POST":
            try:
                payload = await request.json()
            except ValueError:
                violations.append("invalid MCP JSON request")
                return error("invalid MCP JSON request")
            method = payload.get("method") if isinstance(payload, dict) else None
            params = payload.get("params", {}) if isinstance(payload, dict) else {}
            if not isinstance(params, dict):
                violations.append("invalid MCP params")
                return error("invalid MCP params")
            calls.append({"kind": "mcp", "method": method, "name": params.get("name"), "arguments": params.get("arguments")})
            if method not in ("initialize", "notifications/initialized", "notifications/cancelled",
                              "tools/list", "tools/call", "ping"):
                violations.append(f"unknown MCP method: {method}")
                return error("unknown MCP method")
            if method == "tools/call" and params.get("name") != "maps_text_search":
                violations.append(f"unknown MCP tool: {params.get('name')}")
                return error("unknown MCP tool")
            if method == "tools/call":
                arguments = params.get("arguments")
                if (not isinstance(arguments, dict)
                        or set(arguments) - {"keywords", "city"}
                        or arguments.get("keywords") not in ("鼓浪屿", "南普陀寺", "厦门博物馆")
                        or arguments.get("city") not in (None, "厦门")):
                    violations.append("unexpected maps_text_search arguments")
                    return error("unexpected maps_text_search arguments")
            try:
                if method in ("notifications/initialized", "notifications/cancelled"):
                    JSONRPCNotification.model_validate(payload)
                    _CLIENT_NOTIFICATION_ADAPTER.validate_python(payload)
                else:
                    JSONRPCRequest.model_validate(payload)
                    _CLIENT_REQUEST_ADAPTER.validate_python(payload)
            except ValidationError:
                violations.append("invalid MCP SDK envelope or params")
                return error("invalid MCP SDK envelope or params")
            session_id = request.headers.get("mcp-session-id")
            if method == "notifications/cancelled":
                if (session_id, params["requestId"]) not in known_mcp_requests:
                    violations.append("unexpected MCP cancellation request correlation")
                    return error("unexpected MCP cancellation request correlation")
            elif method != "notifications/initialized":
                # Cancellation can arrive after a request closes; retain known
                # correlations for this scenario rather than rejecting that race.
                known_mcp_requests.add((session_id, payload["id"]))
            if stateful_mcp and method == "initialize":
                request.scope["supplier_pending_session"] = controls.start("mcp.session", "mcp_sessions")
            async with controls.call(f"mcp.{method}", request) as outcome:
                if outcome != "success":
                    return injected_error(outcome)
                response = await call_next(request)
        else:
            response = await call_next(request)
        if request.url.path == "/mcp" and response.status_code >= 400:
            violations.append(f"MCP HTTP error: {response.status_code}")
        if response.status_code == 404:
            violations.append(f"unknown endpoint: {request.method} {request.url.path}")
        persist()
        return response

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.post("/control/reset")
    async def reset(body: ResetRequest):
        nonlocal scenario
        if controls.active:
            return JSONResponse(status_code=409, content={"error": "supplier calls or sessions still active"})
        scenario = body.scenario
        calls.clear()
        known_mcp_requests.clear()
        released.clear()
        controls.clear()
        persist()
        return {"scenario": scenario}

    @app.post("/control/release")
    async def release(body: ReleaseRequest | None = None):
        if body is None or body.operations is None:
            released.set()
        controls.release(None if body is None else body.operations)
        return {"released": True}

    @app.post("/control/configure")
    async def configure(body: ConfigureRequest):
        if controls.active:
            return JSONResponse(status_code=409, content={"error": "supplier calls or sessions still active"})
        controls.configure(body)
        persist()
        return controls.snapshot()

    @app.get("/control/concurrency")
    async def concurrency():
        return controls.snapshot()

    def injected_error(outcome):
        return JSONResponse(status_code=500 if outcome == "http500" else 504, content={"error": {
            "message": f"deterministic supplier {outcome}", "type": "server_error", "code": f"e2e_{outcome}",
        }})

    @app.get("/control/records")
    async def records():
        return snapshot()

    def expected_controlled_fallback():
        # Require a real request to have started under a planned fault. Client
        # deadlines can recover before this supplier observes transport closure.
        for event in controls.journal:
            operation = event["operation"]
            config = controls.configs.get(operation)
            mcp_failure = operation in ("mcp.initialize", "mcp.tools/list") and config is not None and config.outcome in ("http500", "timeout")
            model_failure = operation == "llm.generation_tools" and config is not None and (config.outcome in ("http500", "timeout") or config.block)
            if ((mcp_failure or model_failure)
                    and event["event"] == "start"):
                return True
        return False

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                raise TypeError("expected chat request object")
            stage = classify_request(payload, allow_failure_fallback=scenario == "failure" or expected_controlled_fallback())
        except (ValueError, TypeError) as exc:
            violations.append(str(exc))
            return error(str(exc))
        calls.append({"kind": "llm", "stage": stage, "model": payload.get("model")})
        persist()
        async with controls.call(f"llm.{stage}", request) as outcome:
            if outcome != "success":
                return injected_error(outcome)
            return await chat_response(payload, stage)

    async def chat_response(payload, stage):
        if browser_gate and stage.startswith(("generation_", "revision_")):
            try:
                await asyncio.wait_for(released.wait(), timeout=gate_timeout)
            except TimeoutError:
                violations.append("generation gate timeout; browser did not release within budget")
                return error("generation gate timeout")
        if stage.startswith(("generation_", "revision_")) and scenario == "failure":
            return error("deterministic E2E generation failure", "e2e_generation_failure")
        message = response_message(payload, allow_failure_fallback=stage == "generation_fallback")
        metadata = {"id": "chatcmpl-e2e", "created": 1, "model": payload.get("model", "gpt-4o-mini")}
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        finish = "tool_calls" if message.get("tool_calls") else "stop"
        if payload.get("stream"):
            async def chunks():
                delta = dict(message)
                if finish == "tool_calls":
                    delta["tool_calls"] = [
                        {**tool, "index": index} for index, tool in enumerate(message["tool_calls"])
                    ]
                content = delta.pop("content", None)
                deltas = [delta]
                if content:
                    deltas.extend({"content": content[i:i + 256]} for i in range(0, len(content), 256))
                frames = [
                    *({"choices": [{"index": 0, "delta": value, "finish_reason": None}]} for value in deltas),
                    {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
                    {"choices": [], "usage": usage},
                ]
                for frame in frames:
                    chunk = {**metadata, "object": "chat.completion.chunk", **frame}
                    yield f"data: {json.dumps(chunk)}\n\n"
                yield "data: [DONE]\n\n"

            return StreamingResponse(chunks(), media_type="text/event-stream")
        return {**metadata, "object": "chat.completion", "choices": [{
            "index": 0, "message": message, "finish_reason": finish,
        }], "usage": usage}

    app.mount("/", mcp_app)
    app.add_middleware(SessionObserver, controls=controls)
    return app


def main() -> None:
    from tests.browser_support.guard import install_from_env

    install_from_env()
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ["E2E_FAKE_PORT"]), loop="asyncio")


if __name__ == "__main__":
    main()
