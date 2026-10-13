"""Reject unsafe writes and bound received bytes before dispatching business code."""

from fastapi.responses import JSONResponse

from src.infrastructure.config import is_exact_origin


class AccessBoundaryMiddleware:
    def __init__(self, app, *, origins: list[str], max_bytes: int):
        self.app = app
        self.origins = origins
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = scope["headers"]
        if scope["path"].startswith("/api/v1") and scope["method"] in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        }:
            origins = [
                value.decode("latin1") for name, value in headers if name.lower() == b"origin"
            ]
            if (
                len(origins) != 1
                or not is_exact_origin(origins[0])
                or origins[0] not in self.origins
            ):
                return await JSONResponse(
                    status_code=403,
                    content={
                        "error": "untrusted_origin",
                        "message": "请求来源不受信任，请从应用页面重试",
                    },
                )(scope, receive, send)
        # Buffer at most the configured limit. Checking only Content-Length can be bypassed.
        chunks = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            size += len(message.get("body", b""))
            if size > self.max_bytes:
                return await JSONResponse(
                    status_code=413,
                    content={
                        "error": "request_body_too_large",
                        "message": "请求正文过大，请缩短后重试",
                    },
                )(scope, receive, send)
            chunks.append(message)
            if not message.get("more_body", False):
                break
        index = 0

        async def bounded_receive():
            nonlocal index
            if index < len(chunks):
                message = chunks[index]
                index += 1
                return message
            return await receive()

        await self.app(scope, bounded_receive, send)
