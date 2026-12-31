"""WebSocket routes: the chat protocol and the browser panel."""

from __future__ import annotations

import asyncio
from typing import Any

from dotenv import dotenv_values
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ...conversation import ChatSessionLG, question_answer
from ...conversation.wire import ErrorEvent
from ..browser_panel import BrowserPanelError, BrowserPanelSession
from ..state import AppState


def _unsent(message: str, unsent_request_id: str | None) -> ErrorEvent:
    error = ErrorEvent(type="error", message=message)
    if unsent_request_id:
        error["unsent_request_id"] = unsent_request_id
    return error


async def _stop(session: ChatSessionLG, websocket: WebSocket) -> None:
    if not session.request_stop():
        # The page thought a reply was running and waits for its end, with "Send now" holding
        # the person's notes until then: nothing else would end that wait.
        await session.send_state(websocket, with_turn=True)
    await session.run_interrupt_hooks()


# The page offers Settings > Providers on its own; this is for a message sent anyway.
NO_MODEL_MESSAGE = "Add a model to start: open Settings > Providers and add one."


async def _model_ready(session: ChatSessionLG, websocket: WebSocket, default_model: str) -> bool:
    """Whether the conversation has a model to answer with. One opened before any provider was
    added takes the default as soon as there is one."""
    if session.model_string:
        return True
    if default_model:
        await session.switch_model(default_model, websocket, opening=True)
        return bool(session.model_string)
    await websocket.send_json({"type": "error", "message": NO_MODEL_MESSAGE})
    return False


def _unverified_message() -> str:
    # The old UI displays the socket error verbatim. Read the same saved
    # appearance setting as /api/config, including changes since launch.
    try:
        if dotenv_values(".env").get("COSCRIBE_UI_LANGUAGE") == "zh-CN":
            return "无法确认你选择的消息。请刷新页面或更新 Coscribe，然后重新选择消息。"
    except (OSError, UnicodeError):
        pass
    return "Refresh or update Coscribe, then select the message again to edit or rewind."


async def _message(
    session: ChatSessionLG,
    websocket: WebSocket,
    data: dict[str, Any],
    state: AppState,
    history: Any,
) -> None:
    # This tab's history stays bound to the original socket even when another
    # connection becomes the newest watcher during a connector wait.
    fresh = data["type"] == "user_message"
    target = None if fresh else history.target(data)
    if not fresh and target is None:
        # Refuse before preparing a provider, connector or destructive turn.
        await websocket.send_json({"type": "error", "message": _unverified_message()})
        await history.send_history(websocket)
        return
    request_id = data.get("request_id") if fresh else None
    if fresh:
        if not history.accept_request(data):
            await websocket.send_json({"type": "error", "message": "Invalid message request."})
            await history.send_history(websocket)
            return
        # Register the received frame before any preparation await. A new tab
        # must see pending even while model/session/connectors are being prepared.
        if not session.send_receipts.accept(request_id):
            await session.send_state(websocket, with_turn=True)
            await history.send_history(websocket)
            return
    handed_off = False
    try:
        if data["type"] != "rewind_message":
            if not await _model_ready(session, websocket, state.settings.default_model):
                return
            if fresh and session._fallback_model and data["text"].strip().lower() != "/clear":
                try:
                    await session._assembly.check_switch_window(
                        session.lg_agent, session.model, opening=True
                    )
                    session._fallback_model = False
                except ValueError as exc:
                    await websocket.send_json(_unsent(str(exc), request_id))
                    return
            await state.wait_for_session_start(session.thread_id)
            await state.prepare_workspace_connectors(session)
        if not fresh:
            # The rerun may need an approval only the receive loop can deliver.
            asyncio.create_task(history.change_message(target, data, websocket))
            return
        asyncio.create_task(
            session.handle_user_message(
                data["text"],
                session.via(websocket),
                images=data.get("images"),
                artifact=data.get("artifact"),
                design_system=data.get("design_system"),
                open_file=data.get("open_file"),
                saved=history.receipt(websocket, request_id),
                request_id=request_id,
            )
        )
        handed_off = True
    finally:
        # The turn owns the reservation only after task creation. A rejected,
        # failed or cancelled preparation must settle its own reservation.
        if fresh and not handed_off:
            await session.finish_send_request(request_id, websocket, completed=False)


async def _resume_session(session: ChatSessionLG, websocket: WebSocket, state: AppState) -> None:
    await state.wait_for_session_start(session.thread_id)
    session.schedule_inbox_delivery()
    await session.resume_after_reconnect(websocket)


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    meta_store = state.meta_store
    _get_session = state.get_session
    _track_background = state.track_background
    _prepare_workspace = state.prepare_workspace_connectors
    _write_workspace_sidecar = state.thread_files.write_workspace_sidecar

    @router.websocket("/ws/browser")
    async def browser_panel_ws(websocket: WebSocket) -> None:
        """Separate socket from /ws/{thread_id} on purpose, not new
        message types bolted onto that one -- screencast frames are a
        fundamentally different traffic shape (many small JPEGs a
        second, independent of any chat turn) from the chat protocol's
        own carefully-paced agent_delta/tool_result stream, and mixing
        them risks one starving the other. Not thread_id-scoped either:
        one browser_panel.py session for the lifetime of this one
        connection, closed the moment it drops -- see BrowserPanelSession's
        own docstring for why this is a companion tool, not conversation
        state.

        Registered *before* /ws/{thread_id} below on purpose -- Starlette
        matches WebSocket routes in registration order, and /ws/{thread_id}
        is a path-param route that would otherwise swallow /ws/browser
        first (thread_id="browser"), never reaching this handler at all.
        Confirmed the hard way: a route-order test written against a fake
        BrowserPanelSession failed with resolve_chat_model raising on the
        literal string "browser" as a model id, coming from _get_session --
        proof the request was landing in ws_endpoint instead."""
        await websocket.accept()
        session = BrowserPanelSession()
        try:
            await session.launch()
        except BrowserPanelError as exc:
            await websocket.send_json({"type": "error", "message": str(exc)})
            await websocket.close()
            return

        async def on_frame(data: str) -> None:
            await websocket.send_json({"type": "frame", "data": data})

        await session.start_screencast(on_frame)
        try:
            while True:
                data = await websocket.receive_json()
                message_type = data.get("type")
                try:
                    if message_type == "navigate":
                        await session.navigate(data["url"])
                    elif message_type == "reload":
                        await session.reload()
                    elif message_type == "back":
                        await session.go_back()
                    elif message_type == "forward":
                        await session.go_forward()
                    elif message_type == "mouse":
                        await session.dispatch_mouse(
                            data["kind"],
                            data["x"],
                            data["y"],
                            button=data.get("button", "left"),
                            delta_x=data.get("deltaX", 0),
                            delta_y=data.get("deltaY", 0),
                        )
                    elif message_type == "key":
                        await session.dispatch_key(data["kind"], data["key"])
                    elif message_type == "text":
                        await session.insert_text(data["text"])
                    elif message_type == "resize":
                        await session.resize(data["width"], data["height"], data.get("scale", 1.0))
                    elif message_type == "hover_element":
                        element = await session.hover_element(data["x"], data["y"])
                        await websocket.send_json({"type": "hover", "element": element})
                    elif message_type == "pick_element":
                        picked = await session.pick_element(data["x"], data["y"])
                        await websocket.send_json({"type": "picked", **picked})
                except BrowserPanelError as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
        except WebSocketDisconnect:
            pass
        finally:
            await session.close()

    @router.websocket("/ws/{thread_id}")
    async def ws_endpoint(websocket: WebSocket, thread_id: str) -> None:
        await websocket.accept()
        session = await _get_session(thread_id)
        # The one place that knows a tab watches this thread (see notify_resync). A second tab
        # or a reload overwrites it with the newest connection: resync is a best-effort nudge,
        # and the newest tab is the one worth nudging.
        history = session.watch(websocket)
        history.use_message_ids(websocket.query_params.get("identity") == "1")
        meta_store.mark_seen(thread_id)
        # Written while the person types their first message, so it can carry the brief.
        session._assembly.folder_briefs.refresh(session._assembly.folders())
        try:
            await _prepare_workspace(session)
            await session.send_state(websocket, with_turn=True)
            await history.send_history(websocket, paged=websocket.query_params.get("pages") == "1")
            # A pending approval from before a restart or dropped connection
            # doesn't wait for a new user_message to surface -- redeliver it
            # now. Backgrounded (not awaited) for the same reason
            # user_message handling is: it can block on a future that only
            # resolves via an approval_response arriving through the loop
            # below, so awaiting it inline here would deadlock.
            # Tracked, so shutdown stops it before the checkpointer it reads
            # closes.
            _track_background(asyncio.create_task(_resume_session(session, websocket, state)))
            while True:
                data = await websocket.receive_json()
                message_type = data.get("type")
                if message_type in ("user_message", "edit_message", "rewind_message"):
                    await _message(session, websocket, data, state, history)
                elif message_type == "approval_response":
                    approved, scope = bool(data.get("approved")), data.get("scope")
                    session.resolve_approval(data["id"], approved, scope, data.get("reply"))
                elif message_type == "question_response":
                    session.resolve_question(data["id"], question_answer(data))
                elif message_type == "steer":
                    session.add_steer(data.get("id", ""), data.get("text"), data.get("images"))
                elif message_type == "detach_command":
                    session.detach_command(str(data.get("script", "")))
                elif message_type == "stop":
                    await _stop(session, websocket)
                elif message_type == "switch_model":
                    # Directly awaited, not asyncio.create_task like
                    # user_message -- same reasoning as web/app.py's
                    # identical handler: a model switch has no unbounded
                    # wait on a human the way an approval-blocked turn
                    # does, and Starlette's WebSocket.send() has no
                    # internal locking against concurrent callers.
                    await session.switch_model(data["model"], websocket, data.get("effort"))
                elif message_type == "set_environment":
                    await session.set_environment(
                        str(data.get("environment", "")), websocket, data.get("revision")
                    )
                elif message_type == "add_folder":
                    if await session.add_folder(str(data.get("folder", "")), websocket):
                        _write_workspace_sidecar(thread_id, [str(f) for f in session.folders])
                elif message_type == "load_older_messages":
                    # Directly awaited, not asyncio.create_task like
                    # user_message -- same reasoning as switch_model above:
                    # this never blocks on a human, so there's nothing to
                    # keep this loop free to service concurrently.
                    await history.load_older_messages(websocket, data.get("page_cursor"))
        except WebSocketDisconnect:
            # A turn still blocked on an approval for *this* connection at
            # the moment it drops would otherwise dangle forever: nothing
            # can ever resolve that pending Future once the socket that
            # would have carried its approval_response is gone, and
            # ChatSessionLG._turn_lock means an orphaned task like that
            # blocks every future turn on this thread_id too -- including
            # resume_after_reconnect's own attempt to redeliver the same
            # pending approval to a fresh connection. abandon_orphaned_turn
            # (not request_stop -- see its own docstring for why) hard-
            # cancels that task without ever resolving the approval or
            # resuming the graph, so the checkpointer's real pending state
            # is untouched and a genuine reconnect still redelivers it.
            session.abandon_orphaned_turn(websocket)
            await session.run_session_end_hooks()
        finally:
            # Only clear if this is still *this* connection's own socket --
            # a newer connection (see the comment above where this is set)
            # may have already overwritten it with itself, and this older,
            # now-dead connection's teardown must not clobber that.
            if session._live_websocket is websocket:
                session._live_websocket = None

    return router
