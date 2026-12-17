"""A dashboard's page or dataset replaced by another program after this conversation read it: a
save from the stale read is refused and the newer bytes stay, whether the other program wrote
before the save began or while it was being published."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from coscribe.tools import files as files_module
from coscribe.tools.files import build_file_tools

PATHS = ["sales.html", "sales.dashboard/data/q1.json", "sales.dashboard/datasets.json"]
NEWER = b'{"rows": "written by another program"}'


def _tools(root: Path) -> dict[str, Callable[..., Any]]:
    return {tool.__name__: tool for tool in build_file_tools(root)}  # type: ignore[attr-defined]


def _save(tools: dict[str, Callable[..., Any]], how: str, path: str) -> None:
    if how == "Write":
        tools["Write"](path=path, content="stale")
    else:
        tools["Edit"](path=path, old_text="read", new_text="stale")


@pytest.mark.parametrize("how", ["Write", "Edit"])
@pytest.mark.parametrize("path", PATHS)
def test_a_replacement_before_the_save_is_kept(tmp_path: Path, how: str, path: str) -> None:
    tools = _tools(tmp_path)
    tools["Write"](path=path, content="as read")
    (tmp_path / path).write_bytes(NEWER)
    with pytest.raises(ValueError, match="changed since"):
        _save(tools, how, path)
    assert (tmp_path / path).read_bytes() == NEWER


@pytest.mark.parametrize("how", ["Write", "Edit"])
@pytest.mark.parametrize("path", PATHS)
def test_a_replacement_while_the_save_is_published_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str, path: str
) -> None:
    tools = _tools(tmp_path)
    tools["Write"](path=path, content="as read")
    publish = files_module.publish_text

    def replaced_meanwhile(target: Path, *args: Any, **kwargs: Any) -> None:
        # After the revision check, before the replacement: another program saves.
        target.write_bytes(NEWER)
        publish(target, *args, **kwargs)

    monkeypatch.setattr(files_module, "publish_text", replaced_meanwhile)
    with pytest.raises(ValueError, match="changed"):
        _save(tools, how, path)
    assert (tmp_path / path).read_bytes() == NEWER
    assert not list((tmp_path / path).parent.glob(".*.tmp"))


def test_a_new_dataset_is_still_written(tmp_path: Path) -> None:
    _tools(tmp_path)["Write"](path="sales.dashboard/data/q2.json", content="[]")
    assert (tmp_path / "sales.dashboard/data/q2.json").read_text(encoding="utf-8") == "[]"


def test_another_writer_claims_a_new_dataset_before_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = _tools(tmp_path)
    path = "sales.dashboard/data/q2.json"
    publish = files_module.publish_text

    def created_meanwhile(target: Path, *args: Any, **kwargs: Any) -> None:
        with target.open("xb") as other:
            other.write(NEWER)
        publish(target, *args, **kwargs)

    monkeypatch.setattr(files_module, "publish_text", created_meanwhile)
    with pytest.raises(ValueError, match="conflict"):
        _save(tools, "Write", path)
    assert (tmp_path / path).read_bytes() == NEWER
    assert not list((tmp_path / path).parent.glob(".*.tmp"))
