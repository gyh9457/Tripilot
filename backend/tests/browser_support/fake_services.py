"""Test-only OpenAI and MCP supplier service; run with python -m."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.mcpserver import MCPServer
from mcp.types import ClientNotification, ClientRequest, JSONRPCNotification, JSONRPCRequest
from pydantic import BaseModel, TypeAdapter, ValidationError

from tests.browser_support.scenarios import POI_RESULT, classify_request, response_message

_CLIENT_REQUEST_ADAPTER = TypeAdapter(ClientRequest)
_CLIENT_NOTIFICATION_ADAPTER = TypeAdapter(ClientNotification)


class ResetRequest(BaseModel):
    scenario: Literal["success", "failure"]


def create_app(*, gate_timeout: float = 30, transport_security=None) -> FastAPI:
    scenario = "success"
    calls: list[dict] = []
    violations: list[str] = []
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

    mcp = MCPServer("Tripilot browser E2E maps")

    @mcp.tool(structured_output=False)
    async def maps_text_search(keywords: str, city: str | None = None) -> str:
        """Search deterministic Xiamen POIs; keywords is required."""
        if keywords not in ("鼓浪屿", "南普陀寺") or city not in (None, "厦门"):
            violations.append("unexpected maps_text_search arguments")
            raise ValueError("unexpected maps_text_search arguments")
        return json.dumps(POI_RESULT, ensure_ascii=False)

    mcp_app = mcp.streamable_http_app(json_response=True, stateless_http=True, transport_security=transport_security)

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
            if method not in ("initialize", "notifications/initialized", "tools/list", "tools/call", "ping"):
                violations.append(f"unknown MCP method: {method}")
                return error("unknown MCP method")
            if method == "tools/call" and params.get("name") != "maps_text_search":
                violations.append(f"unknown MCP tool: {params.get('name')}")
                return error("unknown MCP tool")
            if method == "tools/call":
                arguments = params.get("arguments")
                if (not isinstance(arguments, dict)
                        or set(arguments) - {"keywords", "city"}
                        or arguments.get("keywords") not in ("鼓浪屿", "南普陀寺")
                        or arguments.get("city") not in (None, "厦门")):
                    violations.append("unexpected maps_text_search arguments")
                    return error("unexpected maps_text_search arguments")
            try:
                if method == "notifications/initialized":
                    JSONRPCNotification.model_validate(payload)
                    _CLIENT_NOTIFICATION_ADAPTER.validate_python(payload)
                else:
                    JSONRPCRequest.model_validate(payload)
                    _CLIENT_REQUEST_ADAPTER.validate_python(payload)
            except ValidationError:
                violations.append("invalid MCP SDK envelope or params")
                return error("invalid MCP SDK envelope or params")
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
        scenario = body.scenario
        calls.clear()
        released.clear()
        return {"scenario": scenario}

    @app.post("/control/release")
    async def release():
        released.set()
        return {"released": True}

    @app.get("/control/records")
    async def records():
        return snapshot()

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                raise TypeError("expected chat request object")
            stage = classify_request(payload, allow_failure_fallback=scenario == "failure")
        except (ValueError, TypeError) as exc:
            violations.append(str(exc))
            return error(str(exc))
        calls.append({"kind": "llm", "stage": stage, "model": payload.get("model")})
        persist()
        if stage.startswith("generation_"):
            try:
                await asyncio.wait_for(released.wait(), timeout=gate_timeout)
            except TimeoutError:
                violations.append("generation gate timeout; browser did not release within budget")
                return error("generation gate timeout")
            if scenario == "failure":
                return error("deterministic E2E generation failure", "e2e_generation_failure")
        message = response_message(payload)
        return {"id": "chatcmpl-e2e", "object": "chat.completion", "created": 1,
                "model": payload.get("model", "gpt-4o-mini"), "choices": [{
                    "index": 0, "message": message,
                    "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
                }], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}

    app.mount("/", mcp_app)
    return app


def main() -> None:
    from tests.browser_support.guard import install_from_env

    install_from_env()
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ["E2E_FAKE_PORT"]), loop="asyncio")


if __name__ == "__main__":
    main()
