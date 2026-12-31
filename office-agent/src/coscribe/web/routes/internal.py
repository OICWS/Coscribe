"""Internal routes."""

from __future__ import annotations

import asyncio
import hmac
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import (
    APIRouter,
    Request,
)
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from ...tools import BROWSER_HOST, ScheduledTriggerStore, parse_run_thread_id
from ..schemas import (
    BrowserHostReply,
)
from ..state import AppState


def _run_viewport(store: ScheduledTriggerStore, thread_id: str) -> dict[str, int] | None:
    parsed = parse_run_thread_id(thread_id)
    if parsed is None:
        return None
    trigger = store.load(parsed[0])
    run = trigger.find_run(parsed[1]) if trigger else None
    if not run or run.thread_id != thread_id or run.status not in {"running", "needs_approval"}:
        return None
    return run.browser_viewport.model_dump() if run.browser_viewport else None


async def _with_viewport(
    command: dict[str, Any],
    store: ScheduledTriggerStore,
    active: dict[str, dict[str, int] | None],
) -> dict[str, Any]:
    # Only the scheduler supplies metrics. In particular a timed prompt is still
    # subject to its normal approvals, not the consent of a reviewed workflow.
    thread = command["thread_id"]
    if command["action"] == "activity" and not command["args"]["active"]:
        active.pop(thread, None)
    if not command["id"] or parse_run_thread_id(thread) is None:
        return command
    if thread not in active:
        # Browser steps can occupy every asyncio worker waiting for this stream.
        # Read the run on Starlette's separate pool so the command can reach the desktop.
        active[thread] = await run_in_threadpool(_run_viewport, store, thread)
    viewport = active[thread]
    return {**command, "browser_viewport": viewport} if viewport else command


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    settings = state.settings
    background_events = state.background_events


    @router.get("/internal/events")
    async def background_events_stream() -> StreamingResponse:
        """Server-Sent Events stream of background_events.BackgroundEvent
        payloads -- see that module's docstring for why this exists.
        Under `/internal/` rather than `/api/` since this isn't for the
        bundled frontend (which already gets live updates over its own
        per-thread WebSocket) -- the one real subscriber is the desktop
        shell (office-agent-desktop), connecting once at startup to show a
        native notification when a background/scheduled run finishes
        while its window is hidden. No auth beyond "reachable on
        127.0.0.1 at all," same as every other endpoint here -- this
        process already assumes a single local user.
        """

        async def event_source() -> AsyncIterator[str]:
            queue = background_events.subscribe()
            try:
                while True:
                    event = await queue.get()
                    yield f"data: {json.dumps(event)}\n\n"
            finally:
                background_events.unsubscribe(queue)

        return StreamingResponse(event_source(), media_type="text/event-stream")

    def _is_browser_host(request: Request) -> bool:
        expected = settings.browser_host_token
        given = request.headers.get("x-coscribe-browser-token", "")
        return bool(expected) and hmac.compare_digest(given.encode(), str(expected).encode())

    @router.get("/internal/browser-host", response_model=None)
    async def browser_host_stream(request: Request) -> Response:
        """The desktop app's browser takes its commands from here; see
        tools/web/browser.py."""
        if not _is_browser_host(request):
            return JSONResponse({"error": "Not the desktop app's browser."}, status_code=403)
        outbox = BROWSER_HOST.attach()
        store = ScheduledTriggerStore(settings.state_dir)
        active: dict[str, dict[str, int] | None] = {}

        async def command_source() -> AsyncIterator[str]:
            try:
                yield ": connected\n\n"
                while True:
                    try:
                        command = await asyncio.wait_for(outbox.get(), 15)
                    except TimeoutError:
                        # A write is the only way a dropped connection gets
                        # noticed, and commands can be minutes apart.
                        yield ": ping\n\n"
                        continue
                    command = await _with_viewport(command, store, active)
                    yield f"data: {json.dumps(command)}\n\n"
            finally:
                BROWSER_HOST.detach(outbox)

        return StreamingResponse(command_source(), media_type="text/event-stream")

    @router.post("/internal/browser-host/result")
    async def browser_host_result(request: Request, reply: BrowserHostReply) -> JSONResponse:
        if not _is_browser_host(request):
            return JSONResponse({"error": "Not the desktop app's browser."}, status_code=403)
        BROWSER_HOST.resolve(reply.id, reply.model_dump())
        return JSONResponse({"ok": True})

    return router
