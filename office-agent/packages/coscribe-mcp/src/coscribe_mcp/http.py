"""A single-workspace Streamable HTTP endpoint protected by an operator token."""

from __future__ import annotations

from secrets import compare_digest

from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def authenticated_app(server: FastMCP, token: str) -> ASGIApp:
    if not token or not token.isascii() or not token.isprintable() or any(map(str.isspace, token)):
        raise ValueError(
            "HTTP requires COSCRIBE_MCP_TOKEN to contain a nonempty ASCII bearer token"
        )
    app = server.streamable_http_app()
    expected = token.encode("ascii")

    async def authenticated(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = [
                value for name, value in scope["headers"] if name.lower() == b"authorization"
            ]
            scheme, _, supplied = (
                headers[0].partition(b" ") if len(headers) == 1 else (b"", b"", b"")
            )
            if scheme.lower() != b"bearer" or not compare_digest(supplied, expected):
                response = JSONResponse(
                    {"error": "A valid bearer token is required."},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
                )
                await response(scope, receive, send)
                return

            async def send_private(message: Message) -> None:
                if message["type"] == "http.response.start":
                    headers = [
                        (key, value)
                        for key, value in message.get("headers", [])
                        if key.lower() != b"cache-control"
                    ]
                    message = {**message, "headers": [*headers, (b"cache-control", b"no-store")]}
                await send(message)

            await app(scope, receive, send_private)
            return
        await app(scope, receive, send)

    return authenticated
