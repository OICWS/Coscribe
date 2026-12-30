"""A delete that stops halfway through a group: the app restarts and the group comes back, or the
delete stays finished, and a file made since under the same name is kept as it is."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from coscribe.conversation.artifact_files import trash_file
from coscribe.conversation.artifacts import ArtifactRegistry

from .test_artifact_files import _doc


class Stopped(BaseException):
    """The process ending: no `except Exception` runs, so the rollback does not either."""


def _files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


def _stop_after_first_recycle(monkeypatch: pytest.MonkeyPatch, bin_: Path) -> None:
    sent: list[str] = []

    def recycle(location: str) -> None:
        if sent:
            raise Stopped
        sent.append(location)
        shutil.move(location, bin_ / Path(location).name)

    monkeypatch.setattr("send2trash.send2trash", recycle)


def _restart(state: Path, page: Path) -> None:
    (state / "artifacts.json").write_text(
        json.dumps([{"id": "a1", "location": str(page), "folders": [], "thread_id": "t1"}]),
        encoding="utf-8",
    )
    ArtifactRegistry(state)


@pytest.fixture
def stopped_delete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, dict]:
    work, state, bin_ = tmp_path / "work", tmp_path / "state", tmp_path / "bin"
    for folder in (work, state, bin_):
        folder.mkdir()
    page = _doc(work)
    before = _files(work)
    _stop_after_first_recycle(monkeypatch, bin_)
    with pytest.raises(Stopped):
        trash_file(page)
    # The Doc is in the bin and its side folder is not: the group is split.
    assert not page.exists() and (work / "plan.doc").is_dir()
    monkeypatch.undo()
    return work, state, before


def test_a_group_stopped_halfway_is_put_back_on_restart(stopped_delete) -> None:
    work, state, before = stopped_delete
    _restart(state, work / "plan.md")
    assert _files(work) == before
    assert not list(work.glob(".coscribe-trash-*"))


def test_a_newer_file_of_the_same_name_is_kept_on_restart(stopped_delete) -> None:
    work, state, before = stopped_delete
    (work / "plan.md").write_text("A new plan, written after the stop.", encoding="utf-8")
    _restart(state, work / "plan.md")
    assert _files(work) == {**before, "plan.md": b"A new plan, written after the stop."}
    assert not list(work.glob(".coscribe-trash-*"))


def test_a_copy_that_lost_a_member_is_kept_for_a_person(stopped_delete) -> None:
    work, state, before = stopped_delete
    (backup,) = work.glob(".coscribe-trash-*")
    (backup / "0").unlink()
    _restart(state, work / "plan.md")
    assert not (work / "plan.md").exists()
    assert _files(work / "plan.doc") == {
        k.removeprefix("plan.doc/"): v for k, v in before.items() if k.startswith("plan.doc/")
    }
    assert backup.is_dir()


def test_a_copy_naming_a_place_outside_its_folder_is_left_alone(tmp_path: Path) -> None:
    work, state = tmp_path / "work", tmp_path / "state"
    work.mkdir()
    state.mkdir()
    page = _doc(work)
    backup = work / ".coscribe-trash-x"
    backup.mkdir()
    (backup / "group.json").write_text(json.dumps(["../escaped.md"]), encoding="utf-8")
    (backup / "0").write_text("planted", encoding="utf-8")
    _restart(state, page)
    assert not (tmp_path / "escaped.md").exists()
    assert (backup / "0").read_text(encoding="utf-8") == "planted"
