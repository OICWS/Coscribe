"""A Doc on disk (decision 0025): read for the editor, saved as edits to named blocks, the versions
it keeps in its side folder, and what the person changed since coscribe was told."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from coscribe.tools import _file_locks
from coscribe.tools.office.doc import (
    BlocksRefused,
    DocFileChanged,
    DocVersionGone,
    NotADoc,
    doc_edits_since_told,
    read_doc_file,
    remember_doc_before_edit,
    remember_doc_version,
    restore_doc_version,
    save_doc_edits,
)
from coscribe.tools.office.doc.files import version_of

SOURCE = "---\ncoscribe: doc\ntitle: Plan\n---\n\n# Plan\n\nFirst paragraph.\n\n- one\n- two\n"


def _doc(tmp_path: Path, text: str = SOURCE) -> Path:
    path = tmp_path / "plan.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_doc_is_read_with_its_version_title_and_blocks(tmp_path: Path) -> None:
    read = read_doc_file(_doc(tmp_path))

    assert read["title"] == "Plan"
    assert [(b["index"], b["kind"]) for b in read["blocks"]] == [
        (0, "heading"),
        (1, "paragraph"),
        (2, "list"),
    ]
    assert len(read["version"]) == 32


def test_the_title_falls_back_to_the_first_heading_then_the_file_name(tmp_path: Path) -> None:
    assert read_doc_file(_doc(tmp_path, "---\ncoscribe: doc\n---\n\n# Heading\n"))["title"] == (
        "Heading"
    )
    assert read_doc_file(_doc(tmp_path, "---\ncoscribe: doc\n---\n\ntext\n"))["title"] == "plan"


def test_a_markdown_file_without_the_marker_is_not_a_doc(tmp_path: Path) -> None:
    with pytest.raises(NotADoc):
        read_doc_file(_doc(tmp_path, "# Just notes\n"))


def test_saving_applies_the_edits_to_the_version_that_was_read(tmp_path: Path) -> None:
    path = _doc(tmp_path)
    read = read_doc_file(path)

    saved = save_doc_edits(
        path,
        read["version"],
        [
            {"op": "replace", "index": 1, "expected": "First paragraph.", "text": "Reworded."},
            {"op": "insert", "after": 2, "text": "The end."},
        ],
    )

    assert path.read_text(encoding="utf-8") == SOURCE.replace("First paragraph.", "Reworded.") + (
        "\nThe end.\n"
    )
    assert saved["version"] != read["version"]
    assert saved["blocks"][-1]["text"] == "The end."


def test_a_save_over_a_file_that_changed_since_it_was_read_is_refused(tmp_path: Path) -> None:
    path = _doc(tmp_path)
    read = read_doc_file(path)
    path.write_text(SOURCE + "\nAdded by coscribe.\n", encoding="utf-8")

    with pytest.raises(DocFileChanged):
        save_doc_edits(path, read["version"], [{"op": "delete", "index": 0, "expected": "# Plan"}])

    assert "Added by coscribe." in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "edit",
    [
        "not an object",
        {"op": "move"},
        {"op": "replace", "index": 1},
        {"op": "replace", "index": "x", "expected": "a", "text": "b"},
        {"op": "replace", "index": 1, "expected": "wrong", "text": "b"},
        {"op": "delete", "index": 40, "expected": "a"},
    ],
)
def test_an_edit_that_cannot_apply_is_refused_and_nothing_is_written(
    tmp_path: Path, edit: object
) -> None:
    path = _doc(tmp_path)

    with pytest.raises(BlocksRefused):
        save_doc_edits(path, read_doc_file(path)["version"], [edit])

    assert path.read_text(encoding="utf-8") == SOURCE


def test_a_file_that_is_not_text_is_a_value_error(tmp_path: Path) -> None:
    path = tmp_path / "bad.md"
    path.write_bytes(b"\xff\xfe\x00bad")

    with pytest.raises(ValueError):
        read_doc_file(path)


def test_versions_are_kept_in_the_side_folder_and_one_can_be_put_back(tmp_path: Path) -> None:
    path = _doc(tmp_path)
    first = remember_doc_version(path, "seen")
    path.write_text(SOURCE + "\nBehind the editor.\n", encoding="utf-8")
    second = remember_doc_version(path, "seen")

    restored = restore_doc_version(path, second, first)

    assert path.read_text(encoding="utf-8") == SOURCE
    assert (tmp_path / "plan.doc" / "versions" / f"{first}.md").is_file()
    assert restored["version"] == first
    # The version that was replaced is kept, so the step can be taken back.
    again = restore_doc_version(path, first, second)
    assert "Behind the editor." in path.read_text(encoding="utf-8")
    assert again["version"] == second


def test_a_version_with_windows_line_endings_is_put_back_byte_for_byte(tmp_path: Path) -> None:
    """A Doc saved on Windows has CRLF; the version put back must be the very one asked for."""
    path = tmp_path / "plan.md"
    path.write_bytes(SOURCE.replace("\n", "\r\n").encode("utf-8"))
    first = remember_doc_version(path, "seen")
    path.write_bytes(path.read_bytes() + b"Behind the editor.\r\n")
    second = remember_doc_version(path, "seen")

    restored = restore_doc_version(path, second, first)

    assert restored["version"] == first
    assert path.read_bytes() == SOURCE.replace("\n", "\r\n").encode("utf-8")


def test_a_restore_over_a_newer_file_or_to_a_forgotten_version_is_refused(tmp_path: Path) -> None:
    path = _doc(tmp_path)
    held = remember_doc_version(path, "seen")
    with pytest.raises(DocVersionGone):
        restore_doc_version(path, held, "deadbeef")
    path.write_text(SOURCE + "\nNewer.\n", encoding="utf-8")
    with pytest.raises(DocFileChanged):
        restore_doc_version(path, held, held)


def test_a_kept_version_with_other_bytes_is_not_put_back(tmp_path: Path) -> None:
    """Bug 194: Undo put back whatever the snapshot held and reported another version."""
    path = _doc(tmp_path)
    first = remember_doc_version(path, "seen")
    path.write_text(SOURCE + "\nNewer.\n", encoding="utf-8")
    second = remember_doc_version(path, "seen")
    versions = tmp_path / "plan.doc" / "versions"
    (versions / f"{first}.md").write_text(SOURCE.replace("a", "e"), encoding="utf-8")
    before = path.read_bytes(), (versions / "index.json").read_bytes()

    with pytest.raises(DocVersionGone):
        restore_doc_version(path, second, first)

    assert (path.read_bytes(), (versions / "index.json").read_bytes()) == before


def test_a_damaged_copy_of_the_open_version_is_kept_again(tmp_path: Path) -> None:
    path = _doc(tmp_path)
    version = remember_doc_version(path, "seen")
    copy = tmp_path / "plan.doc" / "versions" / f"{version}.md"
    copy.write_bytes(b"half")
    assert remember_doc_version(path, "seen") == version
    assert copy.read_bytes() == path.read_bytes()


@pytest.mark.parametrize("kept", [0, 1, 20])
@pytest.mark.parametrize("refused", ["snapshot", "index.json"])
def test_a_version_that_cannot_be_kept_leaves_the_history_as_it_was(
    refused: str, kept: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _doc(tmp_path)
    for n in range(kept):
        path.write_text(SOURCE + f"\nseen {n}\n", encoding="utf-8")
        remember_doc_version(path, "seen")
    versions = tmp_path / "plan.doc" / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    held = {p.name: p.read_bytes() for p in versions.iterdir()}
    path.write_text(SOURCE + "\nOne more.\n", encoding="utf-8")
    replace = _file_locks.replace_with_retry

    def full(src: Path, dst: Path, **kwargs: Any) -> None:
        if (dst.name == "index.json") == (refused == "index.json"):
            raise OSError("no space left")
        replace(src, dst, **kwargs)

    monkeypatch.setattr(_file_locks, "replace_with_retry", full)
    with pytest.raises(OSError):
        remember_doc_version(path, "seen")
    monkeypatch.undo()
    assert {p.name: p.read_bytes() for p in versions.iterdir()} == held
    remember_doc_version(path, "seen")
    assert len(list(versions.glob("*.md"))) == min(kept + 1, 20)


def test_a_failed_index_keeps_a_copy_that_was_already_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interrupted block save leaves a copy that the list does not name."""
    path = _doc(tmp_path)
    remember_doc_version(path, "seen")
    path.write_text(SOURCE + "\nStaged.\n", encoding="utf-8")
    versions = tmp_path / "plan.doc" / "versions"
    staged = versions / f"{version_of(path.read_bytes())}.md"
    staged.write_bytes(path.read_bytes())

    def full(src: Path, dst: Path, **kwargs: Any) -> None:
        raise OSError("no space left")

    monkeypatch.setattr(_file_locks, "replace_with_retry", full)
    with pytest.raises(OSError):
        remember_doc_version(path, "seen")
    assert staged.read_bytes() == path.read_bytes()


def test_the_persons_saves_are_one_step_and_only_twenty_versions_are_kept(tmp_path: Path) -> None:
    path = _doc(tmp_path)
    remember_doc_version(path, "seen")
    for n in range(3):
        path.write_text(SOURCE + f"\nedit {n}\n", encoding="utf-8")
        remember_doc_version(path, "you")
    folder = tmp_path / "plan.doc" / "versions"
    assert len(list(folder.glob("*.md"))) == 2

    for n in range(30):
        path.write_text(SOURCE + f"\nseen {n}\n", encoding="utf-8")
        remember_doc_version(path, "seen")
    assert len(list(folder.glob("*.md"))) == 20


def test_what_the_person_changed_is_told_once_and_an_undone_edit_is_not_told(
    tmp_path: Path,
) -> None:
    state = tmp_path / "state"
    path = _doc(tmp_path)
    assert doc_edits_since_told(path, state) is None

    remember_doc_before_edit(path, state)
    save_doc_edits(
        path,
        read_doc_file(path)["version"],
        [
            {
                "op": "replace",
                "index": 1,
                "expected": "First paragraph.",
                "text": "First, reworded.",
            },
            {"op": "insert", "after": 2, "text": "A new closing paragraph."},
            {"op": "delete", "index": 0, "expected": "# Plan"},
        ],
    )
    told = doc_edits_since_told(path, state)

    assert told is not None
    assert any("First paragraph." in c and "First, reworded." in c for c in told["changed"])
    assert any("A new closing paragraph." in a for a in told["added"])
    assert any("# Plan" in r for r in told["removed"])
    assert doc_edits_since_told(path, state) is None

    remember_doc_before_edit(path, state)
    version = read_doc_file(path)["version"]
    save_doc_edits(path, version, [{"op": "insert", "after": 0, "text": "Temporary."}])
    save_doc_edits(
        path,
        read_doc_file(path)["version"],
        [{"op": "delete", "index": 1, "expected": "Temporary."}],
    )
    assert doc_edits_since_told(path, state) is None


def test_block_save_retries_a_transient_windows_lock_on_the_body(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    from types import SimpleNamespace

    from coscribe import state_files

    path = _doc(tmp_path)
    replace = os.replace
    attempts = 0

    def locked_once(src: Path, dst: Path) -> None:
        nonlocal attempts
        if dst == path:
            attempts += 1
            if attempts == 1:
                raise PermissionError("scanner has the document open")
        replace(src, dst)

    monkeypatch.setattr(state_files, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(os, "replace", locked_once)
    edit = {"op": "replace", "index": 0, "expected": "# Plan", "text": "# Final"}
    saved = save_doc_edits(path, read_doc_file(path)["version"], [edit])

    assert attempts == 2
    assert saved == read_doc_file(path)
    assert saved["blocks"][0]["text"] == "# Final"


def test_a_doc_that_cannot_be_read_now_is_compared_at_a_later_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug 247: the state from before the person's edits was removed before the Doc was read."""
    path, state = _doc(tmp_path), tmp_path / "state"
    remember_doc_before_edit(path, state)
    path.write_text(path.read_text(encoding="utf-8") + "\nMine.\n", encoding="utf-8")
    read_text = Path.read_text

    def busy(self: Path, *args: Any, **kwargs: Any) -> str:
        if self == path:
            raise PermissionError("a sync client has the document open")
        return read_text(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", busy)
        with pytest.raises(PermissionError):
            doc_edits_since_told(path, state)
    told = doc_edits_since_told(path, state)
    assert told is not None
    assert told["added"] == ["paragraph: Mine."]


@pytest.mark.parametrize("damage", ["{", "[]", '{"lines": 3}'])
def test_a_damaged_record_of_a_doc_does_not_stop_later_notes(tmp_path: Path, damage: str) -> None:
    path, state = _doc(tmp_path), tmp_path / "state"
    remember_doc_before_edit(path, state)
    record = next(state.rglob("*.json"))
    record.write_text(damage, encoding="utf-8")
    assert doc_edits_since_told(path, state) is None
    remember_doc_before_edit(path, state)
    path.write_text(path.read_text(encoding="utf-8") + "\nMine.\n", encoding="utf-8")
    assert doc_edits_since_told(path, state) is not None


def _alias_edit(text: str) -> list[dict[str, Any]]:
    return [{"op": "replace", "index": 0, "expected": "First.", "text": text}]


def _save_before_replace(path: Path, version: str, ready: Any, release: Any) -> None:
    from unittest.mock import patch

    from coscribe.tools import _document_commit, save_doc_edits

    replace = _document_commit.replace_with_retry

    def publish(source: Path, target: Path) -> None:
        if target == path:
            ready.set()
            assert release.wait(60), "second writer never returned"
        replace(source, target)

    with patch.object(_document_commit, "replace_with_retry", publish):
        save_doc_edits(path, version, _alias_edit("Winner."))


def _assert_one_save(path: Path, alias: Path) -> None:
    import multiprocessing

    from coscribe.tools import DocFileChanged, read_doc_file, save_doc_edits

    assert str(path) != str(alias) and alias.samefile(path)
    original = path.read_bytes()
    version = read_doc_file(path)["version"]
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    writer = context.Process(target=_save_before_replace, args=(path, version, ready, release))
    writer.start()
    try:
        # Past the last version check, with the old body and staged history still live.
        assert ready.wait(60)
        with pytest.raises(DocFileChanged):
            save_doc_edits(alias, version, _alias_edit("Loser."))
        assert path.read_bytes() == original
    finally:
        release.set()
        writer.join(60)
        if writer.is_alive():
            writer.kill()
            writer.join()
    assert writer.exitcode == 0
    assert path.read_bytes() == original.replace(b"First.", b"Winner.")
    folder = path.with_suffix(".doc") / "versions"
    saved = read_doc_file(path)["version"]
    assert (folder / f"{version}.md").read_bytes() == original
    assert (folder / f"{saved}.md").read_bytes() == path.read_bytes()
    assert [r["version"] for r in json.loads((folder / "index.json").read_bytes())] == [
        version,
        saved,
    ]


@pytest.mark.skipif(sys.platform != "linux", reason="Windows exercises a real junction")
def test_doc_save_conflicts_through_a_directory_symlink(tmp_path: Path) -> None:
    folder = tmp_path / "reports"
    folder.mkdir()
    path = folder / "plan.md"
    path.write_bytes(b"---\ncoscribe: doc\n---\n\nFirst.\n")
    link = tmp_path / "alternate"
    link.symlink_to(folder, target_is_directory=True)
    _assert_one_save(path, link / path.name)
    assert read_doc_file(link / path.name)["blocks"][0]["text"] == "Winner."
