"""The pictures a person attaches go to the model with the message, not through a tool, so the
workspace's rules on reading (decision 0106) are looked at here: a denied one stays back and the
person hears why, and one a rule asks about waits for their answer. A note added while a reply is
being worked on goes the same way."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import mimetypes
from pathlib import Path
from typing import Any

from .. import private_history
from ..runtime_lg import AuditLog
from .events import EventSink, deliver_steers
from .wire import PictureHeldEvent

_UPLOADS = Path(".coscribe") / "uploads"


def _bytes_of(url: str) -> tuple[bytes, str]:
    """A data URL's picture and the ending of its kind."""
    head, _, data = url.partition(",")
    kind = mimetypes.guess_extension(head.removeprefix("data:").partition(";")[0])
    try:
        return base64.b64decode(data), kind or ".png"
    except (binascii.Error, ValueError):
        return b"", kind or ".png"


def _saved_as(root: Path, url: str) -> tuple[list[str], str]:
    """The files the app keeps this picture in (`/api/upload` saves each one attached), and the
    name it has when there is none: a picture taken in the app is sent without being saved."""
    data, ending = _bytes_of(url)
    digest, found = hashlib.sha256(data).digest(), []
    for folder, _, names in private_history.walk(root / _UPLOADS):
        for name in names:
            file = Path(folder) / name
            try:
                if file.stat().st_size == len(data) and data:
                    if hashlib.sha256(file.read_bytes()).digest() == digest:
                        found.append(file.relative_to(root).as_posix())
            except OSError:
                continue
    return sorted(found), f"picture{ending}"


async def _asked(session: Any, path: str, rule: str, socket: EventSink | None) -> str | None:
    """None once the person said yes; otherwise why not, for the model."""
    args = {"path": path}
    answer = await session._approvals._ask_person_only(
        AuditLog(session.settings.state_dir),
        "Read",
        args,
        socket,
        "workspace_rule",
        f"The workspace's settings ask for this ({rule}).",
    )
    if answer["type"] != "approve":
        return str(answer.get("message") or "The user chose not to show it.")
    session._assembly.read_rules.approve("Read", args)
    if socket is not None:
        # The card is a call's: this ends it.
        shown = {"tool_name": "Read", "arguments": args, "result": {"path": path, "shown": True}}
        await socket.send_json({"type": "tool_result", **shown, "is_error": False})
    return None


async def pictures_for_model(
    session: Any, images: list[str] | None, socket: EventSink | None
) -> tuple[list[str], str]:
    """The attached pictures the model may see, and what it is told of the others."""
    rules = session._assembly.read_rules
    if not images or not rules.any():
        return images or [], ""
    shown, held = [], []
    for url in images:
        saved, name = await asyncio.to_thread(_saved_as, Path(session.workspace_root), url)
        found = rules.on_picture(saved, name)
        if found is None:
            shown.append(url)
            continue
        verdict, rule, path = found
        if verdict == "deny":
            why: str | None = f"The workspace's settings don't let it be read ({rule})."
            if socket is not None:
                event = PictureHeldEvent(type="picture_held", path=path, rule=rule)
                await socket.send_json(event)
        else:
            why = await _asked(session, path, rule, socket)
        if why is None:
            shown.append(url)
        else:
            held.append(f"{path}: {why}")
    if not held:
        return shown, ""
    listed = "\n".join(held)
    # Not shown to the person: `strip_mode_note` takes it off.
    return (
        shown,
        f"[Pictures not shown to you]\n{listed}\n[/Pictures not shown to you]\n",
    )


async def message_pictures(
    session: Any, images: list[str] | None, socket: EventSink
) -> tuple[list[str], str]:
    pictures = await pictures_for_model(session, images, socket)
    if session._stop_requested:  # while the person was being asked
        raise asyncio.CancelledError
    return pictures


async def take_steers(session: Any) -> list[tuple[str, list[str], str]]:
    """The notes added since the last step, for the model to read before the next."""
    waiting = list(session._steers)
    if not waiting:
        return []
    socket = session._live_websocket or session._turn_websocket
    ready = []
    for note in waiting:
        images, said = await pictures_for_model(session, note.images, socket)
        ready.append(note._replace(text=said + note.text, images=images))
    # One withdrawn while the person was asked about its picture is not read.
    left = {id(note) for note in session._steers}
    taken = [new for old, new in zip(waiting, ready, strict=True) if id(old) in left]
    read = {id(note) for note in waiting}
    session._steers = [note for note in session._steers if id(note) not in read]
    return await deliver_steers(socket, taken) if taken else []
