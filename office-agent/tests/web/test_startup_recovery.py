"""The desktop listener serves a safe, actionable page when startup fails."""

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
import uvicorn
from fastapi import FastAPI
from starlette.testclient import TestClient

from coscribe.web.startup_recovery import StartupConfigError, serve_with_recovery


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["config", "database"])
async def test_startup_fault_serves_loopback_recovery(
    fault: str, monkeypatch: pytest.MonkeyPatch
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
            assert client.get("/", headers={"host": "untrusted.invalid"}).status_code == 403
            assert client.post("/").status_code == 405
        checked = True

    monkeypatch.setattr(uvicorn.Server, "serve", inspect_server)
    await serve_with_recovery(factory, "127.0.0.1", 8000)
    assert checked
