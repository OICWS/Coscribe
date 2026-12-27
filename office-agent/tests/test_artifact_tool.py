from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import patch

from coscribe.config import Settings
from coscribe.conversation.artifact_tools import build_artifact_tools
from coscribe.conversation.artifacts import ArtifactRegistry
from coscribe.runtime import Environments
from coscribe.tools import WorkspaceScope


def _tool(state: Path, scope: WorkspaceScope) -> Any:
    settings = Settings(_env_file=None, state_dir=state, workspace_root=scope.root)
    return build_artifact_tools(settings, lambda: scope)[0]


def _made(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Two conversations' folders, each with a deck, and the registry that knows both."""
    here, there = tmp_path / "here", tmp_path / "there"
    for folder in (here, there):
        folder.mkdir()
    (here / "Q3 deck.pptx").write_bytes(b"x")
    (there / "budget.html").write_bytes(b"x")
    registry = ArtifactRegistry(tmp_path / "state")
    workspaces = Environments(tmp_path / "state")
    for thread, path in (("t1", here / "Q3 deck.pptx"), ("t2", there / "budget.html")):
        folders = [str(path.parent)]
        workspace = workspaces.with_folders(folders, thread)
        registry.adopt([str(path)], folders, thread, owner={"retained": workspace})
    return here, there, tmp_path / "state"


def test_it_lists_every_artifact_and_says_which_this_conversation_can_read(tmp_path: Path) -> None:
    here, there, state = _made(tmp_path)
    listed = {a["name"]: a for a in _tool(state, WorkspaceScope(here))()}

    assert listed["Q3 deck"]["readable"] is True and listed["Q3 deck"]["path"] == "Q3 deck.pptx"
    assert listed["budget"]["readable"] is False
    assert listed["budget"]["path"] == str(there / "budget.html")


def test_it_filters_by_kind_and_by_a_part_of_the_name(tmp_path: Path) -> None:
    here, _, state = _made(tmp_path)
    tool = _tool(state, WorkspaceScope(here))

    assert [a["name"] for a in tool(kind="design")] == ["budget"]
    assert [a["name"] for a in tool(query="q3")] == ["Q3 deck"]
    assert tool(query="nothing like it") == []


def test_a_file_that_is_gone_is_not_listed_and_the_limit_is_kept(tmp_path: Path) -> None:
    here, there, state = _made(tmp_path)
    (there / "budget.html").unlink()
    tool = _tool(state, WorkspaceScope(here))

    assert [a["name"] for a in tool()] == ["Q3 deck"]
    assert len(tool(limit=0)) == 1


def test_model_listing_uses_the_current_workspace_and_library_on_every_call(tmp_path: Path) -> None:
    here, there, state = _made(tmp_path)
    settings = Settings(_env_file=None, state_dir=state, workspace_root=here)
    registry = ArtifactRegistry(state)
    workspaces = Environments(state)
    first, second = registry.entries()
    workspace = first["owner"]["retained"]
    workspaces.delete(second["owner"]["retained"])
    outside = tmp_path / "picked"
    outside.mkdir()
    deck = outside / "example.pptx"
    deck.write_bytes(b"x")
    registry.update(first["id"], location=str(deck))
    registry.adopt([str(here / "unknown.pptx")], [str(here)], "unknown")
    settings.extra_readable_dirs = [outside]
    tool = build_artifact_tools(settings, lambda: WorkspaceScope(here))[0]
    with patch("coscribe.conversation.artifact_tools.describe_artifact") as read:
        assert tool() == []
        read.assert_not_called()
    workspaces.update(workspace, {"folders": [str(here), str(outside)]}, set())
    assert [item["name"] for item in tool()] == ["example"]
    caller = WorkspaceScope(here, extra_readable=[outside])
    (match,) = build_artifact_tools(settings, lambda: caller)[0]()
    assert match["readable"] and caller.resolve(match["path"]) == deck
    settings.extra_readable_dirs = []
    with patch("coscribe.conversation.artifact_tools.describe_artifact") as read:
        assert tool() == []
        read.assert_not_called()
    settings.extra_readable_dirs = [outside]
    assert [item["name"] for item in tool()] == ["example"]
    assert deck.is_file() and (there / "budget.html").is_file()
