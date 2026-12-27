"""Undoing a slide deletion already reported on a turn reports the restored slide."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from pptx import Presentation

from coscribe.conversation.deck_edits import deck_edits_note
from coscribe.tools import WorkspaceScope

from ..test_deck_arrange import _deck
from .helpers import FakeToolCallingChatModel, _client_lg
from .test_thread_slides import _apply


@pytest.mark.parametrize("report_delete", [True, False])
def test_undo_and_redo_report_only_changes_since_the_last_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report_delete: bool
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    deck = _deck(root)
    history = [
        AIMessage(
            content="",
            tool_calls=[{"name": "Read", "args": {"path": deck.name}, "id": "read-deck"}],
        ),
        ToolMessage(content="Read the two slides", tool_call_id="read-deck"),
    ]

    def note() -> str:
        before = deck.read_bytes()
        message = deck_edits_note(history, {}, WorkspaceScope(root))
        assert deck.read_bytes() == before
        return message

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert note() == ""
        _apply(client, "arrange", "delete", index=1)
        assert len(Presentation(str(deck)).slides) == 1
        if report_delete:
            assert "removed 02-cards.svg" in note()
            assert note() == ""
        _apply(client, "history", "undo")
        assert len(Presentation(str(deck)).slides) == 2
        if report_delete:
            assert "added 02-cards.svg" in note()
        assert note() == ""
        _apply(client, "history", "redo")
        assert len(Presentation(str(deck)).slides) == 1
        assert "removed 02-cards.svg" in note()
        assert note() == ""
