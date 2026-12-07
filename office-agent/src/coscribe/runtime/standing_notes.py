"""Notes a tool appends to its result that must stay in front of the model for the rest of the
conversation, such as "change only what was asked" when a deck is first read.

A tool says such a note once, with its result. The result can later leave the context: the
automatic compaction replaces it with a summary, and clearing old tool results replaces it with a
placeholder. The model then edits without the rule it was given, so both put back the notes the
lost results carried (`runtime_lg/agent.py`, `runtime_lg/context_editing.py`). A note is found by
its exact text, so a tool registers it once, at import.
"""

from __future__ import annotations

from collections.abc import Iterable

_NOTES: list[str] = []


def standing_note(text: str) -> str:
    """Register `text` as a note that must outlive the result carrying it; returns `text`."""
    if text not in _NOTES:
        _NOTES.append(text)
    return text


def standing_notes_in(texts: Iterable[str]) -> list[str]:
    """The registered notes that appear in any of `texts`, in registration order."""
    joined = list(texts)
    return [note for note in _NOTES if any(note in text for text in joined)]
