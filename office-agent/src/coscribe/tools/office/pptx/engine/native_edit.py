"""Targeted edits to an imported package. Never rebuild an imported deck from a preview."""

from __future__ import annotations

import hashlib
import io
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coscribe_pptx import MAX_DECK_BYTES, EditOperation, StaleRevision, edit_deck, inspect_deck
from pptx import Presentation
from pptx.util import Emu

from ...._file_locks import file_lock, write_atomically
from .native_text import NativeTextStyles
from .view import pages_folder
from .view_edit import SlideChanged


@dataclass
class _History:
    version: str
    undo: list[bytes] = field(default_factory=list)
    redo: list[bytes] = field(default_factory=list)


# Original files stay in memory only and never cross conversation boundaries.
_recent: OrderedDict[tuple[str, Path], _History] = OrderedDict()
_guard = threading.Lock()


def _history(key: tuple[str, Path], version: str) -> _History:
    with _guard:
        old = _recent.get(key)
        if old and old.version == version:
            return _History(version, old.undo.copy(), old.redo.copy())
        return _History(version)


def _remember(key: tuple[str, Path], history: _History) -> None:
    with _guard:
        _recent[key] = history
        _recent.move_to_end(key)
        while sum(len(b) for h in _recent.values() for b in h.undo + h.redo) > 2 * MAX_DECK_BYTES:
            if len(_recent) > 1:
                _recent.popitem(last=False)
            else:
                stack = history.undo if len(history.undo) > len(history.redo) else history.redo
                stack.pop(0)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _text_notice(obj: Any, shape: Any) -> dict[str, str]:
    reason = obj.refusals.get("text")
    if not reason:
        return {}
    # Pictures and empty shapes also have a text refusal. Read only the shape's own
    # text nodes, without creating a text frame or returning unsupported content.
    body = shape._element
    if not any(t.strip() for t in body.xpath("./p:txBody/a:p/*/a:t/text()")):
        return {}
    if len(body.xpath("./p:txBody/a:p/a:r")) > 1:
        reason = "This box contains multiple text runs, which cannot be edited here."
    return {"textRefusal": reason}


def capabilities(deck: Path, owner: str, prs: Any, data: bytes) -> dict[str, Any] | None:
    snapshot = inspect_deck(data, presentation=prs)
    if snapshot.reason:
        return None
    version = snapshot.revision
    history = _history((owner, deck.resolve()), version)
    styles = NativeTextStyles(prs)
    return {
        "version": version,
        "ratio": snapshot.width_emu / snapshot.height_emu,
        "heightPt": Emu(snapshot.height_emu).pt,
        "undo": bool(history.undo),
        "redo": bool(history.redo),
        "slides": [
            {
                "id": slide.id,
                "objects": [
                    {
                        "id": obj.id,
                        "name": obj.name,
                        "actions": list(obj.actions),
                        **_text_notice(obj, shape),
                        **(
                            {"text": obj.text, "textStyle": styles.read(shape)}
                            if obj.text is not None else {}
                        ),
                    }
                    for obj, shape in zip(slide.objects, page.shapes, strict=True)
                ],
            }
            for slide, page in zip(snapshot.slides, prs.slides, strict=True)
        ],
    }


def edit_native(
    deck: Path,
    owner: str,
    version: str,
    slide_id: int,
    target: int,
    action: str,
    value: str = "",
    image: bytes = b"",
) -> dict[str, Any]:
    with file_lock(deck):
        if pages_folder(deck) is not None or deck.stat().st_size > MAX_DECK_BYTES:
            raise ValueError("not an editable imported deck")
        data = deck.read_bytes()
        if _digest(data) != version:
            raise SlideChanged(deck.name)
        key = owner, deck.resolve()
        history = _history(key, version)
        receipt = None
        if action in ("undo", "redo"):
            past, future = history.undo, history.redo
            if action == "redo":
                past, future = future, past
            if not past:
                raise ValueError("no previous revision")
            new = past.pop()
            Presentation(io.BytesIO(new))
            future.append(data)
        else:
            op = EditOperation(
                slide_id, action, None if action == "picture" else target, value, image
            )
            try:
                result = edit_deck(data, version, [op])
                new, receipt = result.data, result.receipt
            except StaleRevision as exc:
                raise SlideChanged(deck.name) from exc
            history.undo.append(data)
            history.redo.clear()
        if len(new) > MAX_DECK_BYTES:
            raise ValueError("presentation too large")

        def publish(tmp: Path) -> None:
            tmp.write_bytes(new)
            if _digest(deck.read_bytes()) != version:
                raise SlideChanged(deck.name)

        write_atomically(deck, publish)
        history.version = _digest(new)
        _remember(key, history)
        return {
            "version": history.version,
            "undo": bool(history.undo),
            "redo": bool(history.redo),
            **({"receipt": receipt} if receipt is not None else {}),
        }
