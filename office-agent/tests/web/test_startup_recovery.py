"""The desktop listener serves a safe, actionable page when startup fails."""

import asyncio
import socket
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
import uvicorn
import websockets
from fastapi import FastAPI, WebSocket
from starlette.testclient import TestClient

from coscribe.web.local_guard import LocalOnlyGuard
from coscribe.web.startup_recovery import StartupConfigError, serve_with_recovery


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["config", "database"])
async def test_startup_fault_serves_loopback_recovery(
    fault: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    config_message = "The model provider configuration could not be read."
    data_message = "Coscribe could not open or upgrade its local data."
    expected = config_message if fault == "config" else data_message
    checked = False

    @asynccontextmanager
    async def broken_lifespan(_: FastAPI) -> AsyncIterator[None]:
        if fault == "database":
            raise sqlite3.DatabaseError("private database details")
        yield

    def factory() -> FastAPI:
        if fault == "config":
            raise StartupConfigError(config_message)
        return FastAPI(lifespan=broken_lifespan)

    async def inspect_server(server: uvicorn.Server) -> None:
        nonlocal checked
        assert not server.config.access_log
        with TestClient(server.config.app, base_url="http://127.0.0.1") as client:
            response = client.get("/")
            assert response.status_code == 503
            assert expected in response.text
            assert "private database details" not in response.text
            # Shown only by the desktop app, which makes the report (startUpReportWindow.ts).
            assert "<button hidden>Save a problem report…</button>" in response.text
            assert client.get("/", headers={"host": "untrusted.invalid"}).status_code == 403
            assert client.post("/").status_code == 405
        checked = True

    monkeypatch.setattr(uvicorn.Server, "serve", inspect_server)
    await serve_with_recovery(factory, "127.0.0.1", 8000)
    assert checked
    if fault == "database":
        # startUpReport.ts reads the error's type from these words.
        assert "Startup data initialization failed (DatabaseError)" in caplog.messages


@pytest.mark.asyncio
async def test_the_server_log_never_holds_the_launch_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    app = FastAPI()
    app.add_middleware(LocalOnlyGuard, token="right-token")

    @app.websocket("/ws/{thread}")
    async def ws(socket: WebSocket, thread: str) -> None:
        await socket.accept()
        await socket.send_text(thread)
        await socket.close()

    servers: list[uvicorn.Server] = []
    serve = uvicorn.Server.serve

    async def kept(server: uvicorn.Server) -> None:
        servers.append(server)
        await serve(server)

    monkeypatch.setattr(uvicorn.Server, "serve", kept)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    running = asyncio.create_task(serve_with_recovery(lambda: app, "127.0.0.1", port))
    try:
        async with asyncio.timeout(20):
            while not (servers and servers[0].started):
                await asyncio.sleep(0.01)
            address = f"ws://127.0.0.1:{port}/ws"
            async with websockets.connect(f"{address}/one?token=right-token&y=2") as open_socket:
                assert await open_socket.recv() == "one"
            with pytest.raises(websockets.InvalidStatus):
                await websockets.connect(f"{address}/two?y=2&token=wrong-token")
    finally:
        servers[0].should_exit = True
        await running

    log = capsys.readouterr().err
    assert '"WebSocket /ws/one?token=[hidden]&y=2" [accepted]' in log
    assert '"WebSocket /ws/two?y=2&token=[hidden]" 403' in log
    assert "right-token" not in log and "wrong-token" not in log
