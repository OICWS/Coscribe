"""Targeted edits to an imported package. Never rebuild an imported deck from a preview."""

from __future__ import annotations

import hashlib
import io
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coscribe_pptx import (
    MAX_DECK_BYTES,
    EditOperation,
    StaleRevision,
    VerificationError,
    edit_deck,
    inspect_deck,
)
from pptx import Presentation
from pptx.util import Emu

from ...._file_locks import file_lock, write_atomically
from .native_text import NativeTextStyles
from .view import pages_folder
from .view_edit import SlideChanged


@dataclass(frozen=True)
class _Revision:
    # Undo and redo restore the exact bytes on either side of one verified edit.
    # Both directions have the same changed field locations.
    data: bytes
    version: str
    receipt: dict[str, list[str]]


@dataclass
class _History:
    version: str
    undo: list[_Revision] = field(default_factory=list)
    redo: list[_Revision] = field(default_factory=list)

    def reply(self, receipt: dict[str, list[str]]) -> dict[str, Any]:
        return {
            "version": self.version,
            "undo": bool(self.undo),
            "redo": bool(self.redo),
            "receipt": {"unverified": [], **{k: v.copy() for k, v in receipt.items()}},
        }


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
        while (
            sum(len(r.data) for h in _recent.values() for r in h.undo + h.redo) > 2 * MAX_DECK_BYTES
        ):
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
    from .import_preview import draft_pages

    snapshot = inspect_deck(data, presentation=prs)
    if snapshot.reason:
        return None
    version = snapshot.revision
    history = _history((owner, deck.resolve()), version)
    styles = NativeTextStyles(prs)
    pages = draft_pages(io.BytesIO(data))
    return {
        "version": version,
        "ratio": snapshot.width_emu / snapshot.height_emu,
        "heightPt": Emu(snapshot.height_emu).pt,
        "undo": bool(history.undo),
        "redo": bool(history.redo),
        "slides": [
            {
                "id": slide.id,
                **({"draftFingerprint": pages[index]} if index < len(pages) else {}),
                "objects": [
                    {
                        "id": obj.id,
                        "name": obj.name,
                        "actions": list(obj.actions),
                        **_text_notice(obj, shape),
                        **(
                            {"text": obj.text, "textStyle": styles.read(shape)}
                            if obj.text is not None
                            else {}
                        ),
                    }
                    for obj, shape in zip(slide.objects, page.shapes, strict=True)
                ],
            }
            for index, (slide, page) in enumerate(zip(snapshot.slides, prs.slides, strict=True))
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
        if action in ("undo", "redo"):
            past, future = history.undo, history.redo
            if action == "redo":
                past, future = future, past
            if not past:
                raise ValueError("no previous revision")
            new = past.pop()
            Presentation(io.BytesIO(new.data))
            future.append(_Revision(data, version, new.receipt))
        else:
            op = EditOperation(
                slide_id, action, None if action == "picture" else target, value, image
            )
            try:
                result = edit_deck(data, version, [op])
            except StaleRevision as exc:
                raise SlideChanged(deck.name) from exc
            if not result.changed_members:
                # A verified no-op is not a new undo step or a new history branch.
                if _digest(deck.read_bytes()) != version:
                    raise SlideChanged(deck.name)
                return history.reply(result.receipt)
            new = _Revision(result.data, result.revision, result.receipt)
            history.undo.append(_Revision(data, version, new.receipt))
            history.redo.clear()
        if len(new.data) > MAX_DECK_BYTES:
            raise ValueError("presentation too large")

        def publish(tmp: Path) -> None:
            tmp.write_bytes(new.data)
            with tmp.open("rb") as staged:
                if hashlib.file_digest(staged, "sha256").hexdigest() != new.version:
                    raise VerificationError("PowerPoint save refused, the verified file changed.")
            if _digest(deck.read_bytes()) != version:
                raise SlideChanged(deck.name)

        write_atomically(deck, publish)
        history.version = new.version
        _remember(key, history)
        return history.reply(new.receipt)
