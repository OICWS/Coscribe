"""A local recovery screen for faults that prevent the normal app from starting."""

from __future__ import annotations

import html
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager

import uvicorn
from fastapi import FastAPI
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from .local_guard import LocalOnlyGuard, keep_token_out_of_log

logger = logging.getLogger(__name__)


class StartupConfigError(ValueError):
    """A message about a configuration file that can be shown at startup."""


def _recovery_page(message: str, action: str) -> LocalOnlyGuard:
    async def index(_: Request) -> HTMLResponse:
        return HTMLResponse(
            '<!doctype html><meta charset="utf-8"><title>Coscribe startup recovery</title>'
            "<style>html{color-scheme:light dark}body{font:16px/1.5 system-ui,sans-serif;"
            "margin:15vh auto;padding:0 24px;max-width:36rem}h1{font-size:1.55rem}"
            "button{font:inherit;padding:.3em .9em}</style>"
            "<main><h1>Coscribe couldn’t finish starting</h1>"
            f"<p>{html.escape(message)}</p><p>{html.escape(action)}</p>"
            "<p>After recovery, quit Coscribe from the tray and reopen it.</p>"
            # The desktop app makes the report, because this server has only this page. It
            # names the button too, in the person's language.
            "<button hidden></button></main>"
            "<script>const report=window.coscribeDesktop?.startUpReport;"
            'const button=document.querySelector("button");button.onclick=()=>report.open();'
            "report?.label().then(text=>{button.textContent=text;button.hidden=!text})</script>",
            status_code=503,
            headers={"Cache-Control": "no-store"},
        )

    return LocalOnlyGuard(Starlette(routes=[Route("/", index)]))


async def serve_with_recovery(factory: Callable[[], FastAPI], host: str, port: int) -> None:
    logging.getLogger("uvicorn.error").addFilter(keep_token_out_of_log)
    config_action = "Restore the last working setup or share this message with your administrator."
    try:
        app = factory()
    except StartupConfigError as exc:
        logger.error("%s", exc)
        target = _recovery_page(str(exc), config_action)
    except ValidationError as exc:
        fields = ", ".join(str(error["loc"][0]) for error in exc.errors() if error["loc"])
        logger.error("Startup settings validation failed for: %s", fields)
        target = _recovery_page(f"Some saved settings are invalid ({fields}).", config_action)
    except (OSError, ValueError) as exc:
        logger.error("App initialization failed (%s)", type(exc).__name__)
        target = _recovery_page(
            "Coscribe could not read its startup files.",
            "Check that the application and its data folder are available, or reinstall Coscribe.",
        )
    else:
        await _serve_app(app, host, port)
        return
    await uvicorn.Server(uvicorn.Config(target, host=host, port=port, access_log=False)).serve()


async def _serve_app(app: FastAPI, host: str, port: int) -> None:
    lifespan = app.router.lifespan_context
    recovery: LocalOnlyGuard | None = None

    @asynccontextmanager
    async def guarded_lifespan(application: FastAPI) -> AsyncIterator[None]:
        nonlocal recovery
        async with AsyncExitStack() as stack:
            try:
                await stack.enter_async_context(lifespan(application))
            except (OSError, sqlite3.Error, ValueError) as exc:
                logger.error("Startup data initialization failed (%s)", type(exc).__name__)
                recovery = _recovery_page(
                    "Coscribe could not open or upgrade its local data.",
                    "Close other copies of Coscribe and verify that its data folder is accessible. "
                    "Keep your original data if you need to restore a backup or request support.",
                )
            yield

    app.router.lifespan_context = guarded_lifespan

    async def dispatch(scope: Scope, receive: Receive, send: Send) -> None:
        target = recovery if recovery is not None and scope["type"] != "lifespan" else app
        await target(scope, receive, send)

    await uvicorn.Server(uvicorn.Config(dispatch, host=host, port=port, access_log=False)).serve()
