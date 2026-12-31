import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from coscribe.runtime import SAVED_STEP, current_agent, get_tool_metadata
from coscribe.tools.files import build_file_tools


def _tools_by_name(root: Path) -> dict[str, object]:
    return {tool.__name__: tool for tool in build_file_tools(root)}  # type: ignore[attr-defined]


def test_write_then_list_then_read(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="notes/todo.txt", content="buy milk")

    listed = tools["Glob"](path=".", pattern="*.txt", recursive=True)
    assert listed == {"files": ["notes/todo.txt"], "truncated": False, "total_count": 1}

    content = tools["Read"](path="notes/todo.txt")
    assert content == "buy milk"


def test_write_file_on_a_new_file_reports_all_lines_added(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    result = tools["Write"](path="a.txt", content="one\ntwo\nthree\n")

    assert result["lines_added"] == 3
    assert result["lines_removed"] == 0


def test_write_file_overwriting_reports_a_real_line_diff(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="one\ntwo\nthree\n")

    result = tools["Write"](path="a.txt", content="one\nTWO\nthree\nfour\n")

    assert result["lines_added"] == 2
    assert result["lines_removed"] == 1


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("Write", {"content": "second session"}),
        ("Edit", {"old_text": "shared", "new_text": "second session"}),
        ("MultiEdit", {"edits": [{"old_text": "shared", "new_text": "second session"}]}),
    ],
)
def test_text_tools_refuse_a_write_based_on_another_sessions_old_revision(
    tmp_path: Path, tool: str, arguments: dict[str, str]
) -> None:
    first = _tools_by_name(tmp_path)
    second = _tools_by_name(tmp_path)
    first["Write"](path="notes.txt", content="shared")
    assert second["Read"](path="notes.txt") == "shared"
    first["Write"](path="notes.txt", content="shared with an update")

    with pytest.raises(ValueError, match="changed since this conversation"):
        second[tool](path="notes.txt", **arguments)

    assert second["Read"](path="notes.txt") == "shared with an update"
    second[tool](path="notes.txt", **arguments)
    assert first["Read"](path="notes.txt").startswith("second session")


def test_read_file_head_returns_only_the_first_n_lines(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="one\ntwo\nthree\nfour\n")

    assert tools["Read"](path="a.txt", head=2) == "one\ntwo\n"


def test_read_file_tail_returns_only_the_last_n_lines(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="one\ntwo\nthree\nfour\n")

    assert tools["Read"](path="a.txt", tail=2) == "three\nfour\n"


def test_read_file_head_larger_than_file_returns_whole_file(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="one\ntwo\n")

    assert tools["Read"](path="a.txt", head=100) == "one\ntwo\n"


def test_read_file_rejects_both_head_and_tail(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="one\ntwo\n")

    with pytest.raises(ValueError, match="cannot both be given"):
        tools["Read"](path="a.txt", head=1, tail=1)


def test_get_file_info_reports_size_and_modified_time_for_a_file(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello")

    info = tools["FileInfo"](path="a.txt")

    assert info["path"] == "a.txt"
    assert info["is_directory"] is False
    assert info["size_bytes"] == 5
    # A real, parseable ISO 8601 timestamp -- not asserting an exact value
    # since the file was just created at "now."
    from datetime import datetime

    datetime.fromisoformat(str(info["modified"]))


def test_get_file_info_reports_a_directory_with_no_size(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    (tmp_path / "adir").mkdir()

    info = tools["FileInfo"](path="adir")

    assert info["path"] == "adir"
    assert info["is_directory"] is True
    assert info["size_bytes"] is None


def test_get_file_info_on_missing_path_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    with pytest.raises(ValueError, match="does not exist"):
        tools["FileInfo"](path="missing.txt")


def test_list_files_truncates_past_200_but_reports_the_real_total(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    for i in range(210):
        tools["Write"](path=f"file_{i:03d}.txt", content="x")

    result = tools["Glob"](path=".", pattern="*.txt")

    assert len(result["files"]) == 200
    assert result["truncated"] is True
    assert result["total_count"] == 210


def test_list_files_not_truncated_stays_false_with_accurate_count(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="x")
    tools["Write"](path="b.txt", content="x")

    os.utime(tmp_path / "a.txt", (1, 1))

    result = tools["Glob"](path=".", pattern="*.txt")

    assert result == {"files": ["b.txt", "a.txt"], "truncated": False, "total_count": 2}


def test_glob_lists_newest_first_with_folders_and_stays_in_scope(tmp_path: Path) -> None:
    root = tmp_path / "work"
    tools = _tools_by_name(root)
    for name, when in (("old.md", 100), ("reports/new.md", 300), ("reports/mid.md", 200)):
        tools["Write"](path=name, content="x")
        os.utime(root / name, (when, when))
    os.utime(root / "reports", (50, 50))
    (tmp_path / "secret.md").write_text("x")
    (root / "link.md").symlink_to(tmp_path / "secret.md")

    assert tools["Glob"](pattern="*.md")["files"] == ["reports/new.md", "reports/mid.md", "old.md"]
    assert tools["Glob"](folders=True, recursive=False)["files"] == ["old.md", "reports/"]
    assert tools["Glob"](pattern="../*.md")["files"] == []


def test_search_files_finds_substring_with_line_number(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="first\nsecond target line\nthird")

    result = tools["Grep"](query="target", path=".", pattern="*.txt")

    assert result == {
        "matches": [{"path": "a.txt", "line": 2, "text": "second target line"}],
        "truncated": False,
        "files_searched": 1,
    }


def test_search_files_truncates_past_100_matches_and_says_so(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="\n".join(["target"] * 150))

    result = tools["Grep"](query="target", path=".", pattern="*.txt")

    assert len(result["matches"]) == 100
    assert result["truncated"] is True


def test_search_files_literal_query_does_not_treat_regex_metacharacters_specially(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="a.b\naxb\n")

    result = tools["Grep"](query="a.b", path=".", pattern="*.txt")

    # "." is a literal dot here, not "any character" -- "axb" must not match.
    assert result["matches"] == [{"path": "a.txt", "line": 1, "text": "a.b"}]


def test_search_files_regex_finds_pattern_matches(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="port: 8080\nport: abc\nport: 22\n")

    result = tools["Grep"](query=r"port: \d+", path=".", pattern="*.txt", regex=True)

    assert result == {
        "matches": [
            {"path": "a.txt", "line": 1, "text": "port: 8080"},
            {"path": "a.txt", "line": 3, "text": "port: 22"},
        ],
        "truncated": False,
        "files_searched": 1,
    }


def test_search_files_regex_supports_alternation_and_inline_case_insensitivity(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="TODO: fix this\nFIXME later\nnothing here\n")

    result = tools["Grep"](
        query=r"(?i)todo|fixme", path=".", pattern="*.txt", regex=True
    )

    assert [m["line"] for m in result["matches"]] == [1, 2]


def test_search_files_invalid_regex_raises_clear_error(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello")

    with pytest.raises(ValueError, match="Invalid regex"):
        tools["Grep"](query="(unclosed", path=".", pattern="*.txt", regex=True)


def test_write_file_does_not_overwrite_when_disabled(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="original")

    with pytest.raises(FileExistsError):
        tools["Write"](path="a.txt", content="replacement", overwrite=False)

    assert tools["Read"](path="a.txt") == "original"


def test_edit_file_replaces_a_unique_substring(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello world\nsecond line\n")

    result = tools["Edit"](path="a.txt", old_text="world", new_text="there")

    assert result == {"path": "a.txt", "replacements": 1, "lines_added": 1, "lines_removed": 1}
    assert tools["Read"](path="a.txt") == "hello there\nsecond line\n"


def test_edit_file_only_touches_the_matched_text(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="line one\nline two\nline three\n")

    tools["Edit"](path="a.txt", old_text="line two", new_text="LINE TWO")

    assert tools["Read"](path="a.txt") == "line one\nLINE TWO\nline three\n"


def test_edit_file_rejects_ambiguous_match_without_replace_all(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="foo\nfoo\nfoo\n")

    with pytest.raises(ValueError, match="appears 3 times"):
        tools["Edit"](path="a.txt", old_text="foo", new_text="bar")

    assert tools["Read"](path="a.txt") == "foo\nfoo\nfoo\n"


def test_edit_file_replace_all_replaces_every_occurrence(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="foo\nfoo\nfoo\n")

    result = tools["Edit"](
        path="a.txt", old_text="foo", new_text="bar", replace_all=True
    )

    assert result == {"path": "a.txt", "replacements": 3, "lines_added": 3, "lines_removed": 3}
    assert tools["Read"](path="a.txt") == "bar\nbar\nbar\n"


def test_edit_file_rejects_text_not_found(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello world\n")

    with pytest.raises(ValueError, match="not found"):
        tools["Edit"](path="a.txt", old_text="goodbye", new_text="hi")


def test_edit_file_rejects_empty_old_text(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello world\n")

    with pytest.raises(ValueError, match="cannot be empty"):
        tools["Edit"](path="a.txt", old_text="", new_text="hi")


def test_edit_file_rejects_identical_old_and_new_text(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello world\n")

    with pytest.raises(ValueError, match="identical"):
        tools["Edit"](path="a.txt", old_text="world", new_text="world")


def test_edit_file_on_missing_file_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    with pytest.raises(ValueError, match="does not exist"):
        tools["Edit"](path="missing.txt", old_text="a", new_text="b")


def test_edit_file_rejects_a_directory(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    (tmp_path / "adir").mkdir()

    with pytest.raises(ValueError, match="not a file"):
        tools["Edit"](path="adir", old_text="a", new_text="b")


def test_edit_file_batch_applies_all_edits_in_order(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello world\nsecond line\n")

    result = tools["MultiEdit"](
        path="a.txt",
        edits=[
            {"old_text": "world", "new_text": "there"},
            {"old_text": "second line", "new_text": "SECOND LINE"},
        ],
    )

    assert result == {
        "path": "a.txt",
        "edits_applied": 2,
        "lines_added": 2,
        "lines_removed": 2,
    }
    assert tools["Read"](path="a.txt") == "hello there\nSECOND LINE\n"


def test_edit_file_batch_later_edit_can_match_text_an_earlier_edit_introduced(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="foo\n")

    result = tools["MultiEdit"](path="a.txt", edits=[
            {"old_text": "foo", "new_text": "bar"},
            {"old_text": "bar", "new_text": "baz"},
        ],
    )

    assert result == {
        "path": "a.txt",
        "edits_applied": 2,
        "lines_added": 1,
        "lines_removed": 1,
    }
    assert tools["Read"](path="a.txt") == "baz\n"


def test_edit_file_batch_is_atomic_a_bad_edit_leaves_the_file_untouched(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello world\n")

    with pytest.raises(ValueError, match="not found"):
        tools["MultiEdit"](
            path="a.txt",
            edits=[
                {"old_text": "world", "new_text": "there"},
                {"old_text": "does-not-exist", "new_text": "x"},
            ],
        )

    assert tools["Read"](path="a.txt") == "hello world\n"


def test_edit_file_batch_replaces_every_occurrence_only_where_an_edit_asks(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="foo\nfoo\n")

    with pytest.raises(ValueError, match="appears 2 times"):
        tools["MultiEdit"](path="a.txt", edits=[{"old_text": "foo", "new_text": "bar"}])
    assert tools["Read"](path="a.txt") == "foo\nfoo\n"

    edits = [{"old_text": "foo", "new_text": "bar", "replace_all": True}]
    tools["MultiEdit"](path="a.txt", edits=edits)
    assert tools["Read"](path="a.txt") == "bar\nbar\n"


def test_edit_file_batch_rejects_no_edits_or_an_edit_without_old_text(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello world\n")

    with pytest.raises(ValueError, match="at least one"):
        tools["MultiEdit"](path="a.txt", edits=[])
    with pytest.raises(ValueError, match="edit 0 has no old_text"):
        tools["MultiEdit"](path="a.txt", edits=[{"new_text": "x"}])
    with pytest.raises(ValueError, match="edit 0 has no new_text"):
        tools["MultiEdit"](path="a.txt", edits=[{"old_text": "hello"}])
    assert tools["Read"](path="a.txt") == "hello world\n"
    tools["MultiEdit"](path="a.txt", edits=[{"old_text": "hello ", "new_text": ""}])
    assert tools["Read"](path="a.txt") == "world\n"


def test_edit_file_batch_rejects_identical_old_and_new_text(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hello world\n")

    with pytest.raises(ValueError, match="identical"):
        tools["MultiEdit"](path="a.txt", edits=[{"old_text": "world", "new_text": "world"}])


def test_edit_file_batch_on_missing_file_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    with pytest.raises(ValueError, match="does not exist"):
        tools["MultiEdit"](path="missing.txt", edits=[{"old_text": "a", "new_text": "b"}])


def test_path_cannot_escape_workspace_root(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    with pytest.raises(PermissionError):
        tools["Read"](path="../outside.txt")


@pytest.fixture
def recycled(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Stands in for the Recycle Bin, which a test machine may not have for its temp folder."""
    import send2trash

    sent: list[Path] = []

    def fake_send2trash(path: str) -> None:
        sent.append(Path(path))
        Path(path).unlink()

    monkeypatch.setattr(send2trash, "send2trash", fake_send2trash)
    return sent


def test_delete_file_sends_it_to_the_recycle_bin(tmp_path: Path, recycled: list[Path]) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="gone soon")

    result = tools["DeleteFile"](path="a.txt")

    assert result == {"path": "a.txt", "deleted": True, "recycle_bin": True}
    assert recycled == [(tmp_path / "a.txt").resolve()]
    assert not (tmp_path / "a.txt").exists()
    tools["Write"](path="a.txt", content="recreated")


def _with_folders(tmp_path: Path) -> tuple[dict[str, object], Path, Path]:
    writable = tmp_path / "shared"
    deletable = tmp_path / "scratch"
    for folder in (writable, deletable):
        folder.mkdir()
        (folder / "a.txt").write_text("hi")
    tools = {
        tool.__name__: tool  # type: ignore[attr-defined]
        for tool in build_file_tools(
            tmp_path / "workspace", extra_writable=[writable], extra_deletable=[deletable]
        )
    }
    return tools, writable, deletable


def test_a_read_and_write_folder_refuses_deletes_and_renames(tmp_path: Path) -> None:
    tools, writable, _ = _with_folders(tmp_path)

    tools["Write"](path=str(writable / "b.txt"), content="new")
    with pytest.raises(PermissionError, match="Read, write and delete"):
        tools["DeleteFile"](path=str(writable / "a.txt"))
    with pytest.raises(PermissionError, match="Read, write and delete"):
        tools["MoveFile"](source=str(writable / "a.txt"), destination=str(writable / "c.txt"))
    assert (writable / "a.txt").exists()


def test_a_read_write_and_delete_folder_allows_both(tmp_path: Path, recycled: list[Path]) -> None:
    tools, writable, deletable = _with_folders(tmp_path)

    tools["MoveFile"](source=str(deletable / "a.txt"), destination=str(writable / "moved.txt"))
    (deletable / "b.txt").write_text("bye")
    tools["DeleteFile"](path=str(deletable / "b.txt"))

    assert (writable / "moved.txt").read_text() == "hi"
    assert recycled == [(deletable / "b.txt").resolve()]


@pytest.mark.parametrize(
    "name",
    [
        "~$deck.pptx",
        "sub/~$report.docx",
        "sub\\~$data.xlsx",
        "sub/~$report.docx/.",
        "sub/~$report.docx/",
        "sub/x/../~$report.docx",
    ],
)
def test_an_office_lock_file_is_never_deleted_or_moved(
    tmp_path: Path, recycled: list[Path], name: str
) -> None:
    tools = _tools_by_name(tmp_path)
    lock = (tmp_path / name.replace("\\", "/")).resolve()
    (tmp_path / "sub" / "x").mkdir(parents=True, exist_ok=True)
    lock.write_text("owner")

    with pytest.raises(PermissionError, match="ask the user to close it"):
        tools["DeleteFile"](path=name)
    with pytest.raises(PermissionError, match="Don't delete, move or replace it"):
        tools["MoveFile"](source=name, destination="kept.txt")
    (tmp_path / "temp.txt").write_text("new")
    with pytest.raises(PermissionError, match="replace it"):
        tools["MoveFile"](source="temp.txt", destination=name, overwrite=True)
    with pytest.raises(PermissionError, match="replace it"):
        tools["CopyFile"](source="temp.txt", destination=name, overwrite=True)

    assert lock.read_text() == "owner" and recycled == []
    assert (tmp_path / "temp.txt").exists()


def test_a_folder_holding_an_office_lock_file_is_not_moved(
    tmp_path: Path, recycled: list[Path]
) -> None:
    tools = _tools_by_name(tmp_path)
    lock = tmp_path / "reports" / "q4" / "~$report.docx"
    lock.parent.mkdir(parents=True)
    lock.write_text("owner")

    with pytest.raises(PermissionError, match="q4/~\\$report.docx is a lock file"):
        tools["MoveFile"](source="reports", destination="archived")

    assert lock.read_text() == "owner" and not (tmp_path / "archived").exists()


def test_a_folder_outside_the_workspace_is_refused_before_it_is_searched(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    private = tmp_path / "private"
    private.mkdir()
    (private / "~$secret.docx").write_text("owner")
    tools = _tools_by_name(workspace)

    with pytest.raises(PermissionError) as refused:
        tools["MoveFile"](source=str(private), destination="moved")

    assert "secret" not in str(refused.value)
    assert (private / "~$secret.docx").exists()


def test_a_folder_move_stops_if_a_subfolder_cannot_be_checked_for_locks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = _tools_by_name(tmp_path)
    folder = tmp_path.resolve() / "reports" / "private"
    folder.mkdir(parents=True)
    lock = folder / "~$budget.xlsx"
    lock.write_text("owner")
    scan = os.scandir

    def restricted_scan(path: Any) -> Any:
        if path == str(folder):
            raise PermissionError("cannot list the subfolder")
        return scan(path)

    monkeypatch.setattr(os, "scandir", restricted_scan)
    with pytest.raises(PermissionError, match="check for Office lock files"):
        tools["MoveFile"](source="reports", destination="archived")

    assert lock.read_text() == "owner" and not (tmp_path / "archived").exists()


def test_delete_file_on_missing_file_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    with pytest.raises(ValueError, match="does not exist"):
        tools["DeleteFile"](path="missing.txt")


def test_delete_file_rejects_a_directory(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    directory = tmp_path / "adir"
    directory.mkdir()
    note = directory / "keep.txt"
    note.write_bytes(b"keep")

    with pytest.raises(ValueError, match="only removes a single file") as error:
        tools["DeleteFile"](path="adir")
    assert "RunPython" not in str(error.value)
    assert "Recycle Bin" in str(error.value)
    assert "cannot delete folders" in str(error.value)
    assert "Do not retry with a script or command" in str(error.value)
    assert "File Explorer" in str(error.value)
    assert note.read_bytes() == b"keep"


def test_move_file_renames_within_the_same_directory(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="old.txt", content="hi")

    result = tools["MoveFile"](source="old.txt", destination="new.txt")

    assert result == {"source": "old.txt", "destination": "new.txt"}
    assert not (tmp_path / "old.txt").exists()
    assert (tmp_path / "new.txt").read_text() == "hi"


def test_move_file_relocates_across_directories_creating_parents(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hi")

    tools["MoveFile"](source="a.txt", destination="archive/2025/a.txt")

    assert not (tmp_path / "a.txt").exists()
    assert (tmp_path / "archive" / "2025" / "a.txt").read_text() == "hi"


def test_move_file_moves_a_whole_directory(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="olddir/a.txt", content="hi")

    tools["MoveFile"](source="olddir", destination="newdir")

    assert not (tmp_path / "olddir").exists()
    assert (tmp_path / "newdir" / "a.txt").read_text() == "hi"


def test_move_file_without_overwrite_rejects_existing_destination(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="1")
    tools["Write"](path="b.txt", content="2")

    with pytest.raises(FileExistsError):
        tools["MoveFile"](source="a.txt", destination="b.txt")


def test_move_file_with_overwrite_replaces_existing_file(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="new")
    tools["Write"](path="b.txt", content="old")

    tools["MoveFile"](source="a.txt", destination="b.txt", overwrite=True)

    assert (tmp_path / "b.txt").read_text() == "new"
    tools["Edit"](path="b.txt", old_text="new", new_text="updated")
    tools["Write"](path="a.txt", content="recreated")


def test_failed_overwrite_move_preserves_both_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = _tools_by_name(tmp_path)
    source, destination = tmp_path / "a.bin", tmp_path / "b.bin"
    source.write_bytes(b"new contents")
    destination.write_bytes(b"old contents")

    def interrupted(src: str, dst: str) -> None:
        Path(dst).write_bytes(Path(src).read_bytes()[:3])
        raise OSError("copy interrupted")

    monkeypatch.setattr(shutil, "move", interrupted)
    with pytest.raises(OSError, match="copy interrupted"):
        tools["MoveFile"](source="a.bin", destination="b.bin", overwrite=True)

    assert source.read_bytes() == b"new contents"
    assert destination.read_bytes() == b"old contents"


def test_move_file_rejects_an_existing_directory_destination_even_with_overwrite(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    (tmp_path / "a.txt").write_bytes(b"hi")
    (tmp_path / "adir").mkdir()

    with pytest.raises(ValueError, match="won't merge into or replace") as error:
        tools["MoveFile"](source="a.txt", destination="adir", overwrite=True)
    assert "RunPython" not in str(error.value)
    assert (tmp_path / "a.txt").read_text() == "hi"
    assert not list((tmp_path / "adir").iterdir())


def test_move_file_on_missing_source_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    with pytest.raises(ValueError, match="does not exist"):
        tools["MoveFile"](source="missing.txt", destination="dest.txt")


def test_copy_file_leaves_source_in_place(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="hi")

    tools["Write"](path="b.txt", content="old")
    result = tools["CopyFile"](source="a.txt", destination="b.txt", overwrite=True)

    assert (result["source"], result["destination"]) == ("a.txt", "b.txt")
    assert (tmp_path / "a.txt").read_text() == "hi"
    assert (tmp_path / "b.txt").read_text() == "hi"
    tools["Edit"](path="b.txt", old_text="hi", new_text="updated")


def test_copy_file_preserves_binary_content_byte_for_byte(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    binary_bytes = bytes(range(256))
    (tmp_path / "image.bin").write_bytes(binary_bytes)

    tools["CopyFile"](source="image.bin", destination="copy.bin")

    assert (tmp_path / "copy.bin").read_bytes() == binary_bytes


def test_copy_file_without_overwrite_rejects_existing_destination(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="1")
    tools["Write"](path="b.txt", content="2")

    with pytest.raises(FileExistsError):
        tools["CopyFile"](source="a.txt", destination="b.txt")


def test_copy_file_rejects_a_directory_source(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    (tmp_path / "adir").mkdir()

    with pytest.raises(ValueError, match="RunPython"):
        tools["CopyFile"](source="adir", destination="bdir")


def test_read_only_tools_are_low_risk_write_requires_approval(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    for name in ("Glob", "Read", "Grep", "FileInfo"):
        metadata = get_tool_metadata(tools[name])
        assert metadata.risk_category == "READ"
        assert metadata.requires_approval is False

    for name in ("Write", "Edit", "DeleteFile", "MoveFile", "CopyFile"):
        write_metadata = get_tool_metadata(tools[name])
        assert write_metadata.risk_category == "WRITE_LOCAL"
        assert write_metadata.requires_approval is True


def test_extra_readable_dir_allows_read_but_not_write(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    (downloads / "report.txt").write_text("quarterly numbers")
    workspace = tmp_path / "workspace"

    tools = {
        tool.__name__: tool
        for tool in build_file_tools(workspace, extra_readable=[downloads])  # type: ignore[attr-defined]
    }

    assert tools["Read"](path=str(downloads / "report.txt")) == "quarterly numbers"
    assert tools["Glob"](path=str(downloads))["files"] == ["report.txt"]

    with pytest.raises(PermissionError):
        tools["Write"](path=str(downloads / "report.txt"), content="tampered")


def test_extra_writable_dir_allows_read_and_write(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    workspace = tmp_path / "workspace"

    tools = {
        tool.__name__: tool
        for tool in build_file_tools(workspace, extra_writable=[shared])  # type: ignore[attr-defined]
    }

    tools["Write"](path=str(shared / "out.txt"), content="hello")
    assert tools["Read"](path=str(shared / "out.txt")) == "hello"


def test_copy_file_can_read_from_extra_readable_dir_into_the_workspace(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    (downloads / "report.txt").write_text("quarterly numbers")
    workspace = tmp_path / "workspace"

    tools = {
        tool.__name__: tool
        for tool in build_file_tools(workspace, extra_readable=[downloads])  # type: ignore[attr-defined]
    }

    tools["CopyFile"](source=str(downloads / "report.txt"), destination="report.txt")

    assert (workspace / "report.txt").read_text() == "quarterly numbers"


def test_copy_file_into_a_read_only_extra_dir_is_rejected(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    workspace = tmp_path / "workspace"

    tools = {
        tool.__name__: tool
        for tool in build_file_tools(workspace, extra_readable=[downloads])  # type: ignore[attr-defined]
    }
    tools["Write"](path="a.txt", content="hi")

    with pytest.raises(PermissionError):
        tools["CopyFile"](source="a.txt", destination=str(downloads / "a.txt"))


def test_path_outside_extra_dirs_still_rejected(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "secret.txt").write_text("nope")
    workspace = tmp_path / "workspace"

    tools = {
        tool.__name__: tool
        for tool in build_file_tools(workspace, extra_readable=[downloads])  # type: ignore[attr-defined]
    }

    with pytest.raises(PermissionError):
        tools["Read"](path=str(elsewhere / "secret.txt"))


def test_read_file_cuts_a_huge_file_with_a_note_and_pages_with_start_line(tmp_path: Path) -> None:
    """Real risk: a 5 MB CSV came back whole, over a million tokens, and the
    conversation's next model call failed on its length."""
    from coscribe.tools._output_truncation import MAX_READ_CHARS

    lines = [f"row {i},{'x' * 40}" for i in range(5000)]
    (tmp_path / "big.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    tools = {t.__name__: t for t in build_file_tools(tmp_path)}

    text = tools["Read"](path="big.csv")
    assert len(text) < MAX_READ_CHARS + 400
    assert "Showing the first" in text and "start_line" in text
    assert text.startswith("row 0,")

    page = tools["Read"](path="big.csv", start_line=4001, head=3)
    assert page == "".join(f"{line}\n" for line in lines[4000:4003])
    assert tools["Read"](path="big.csv", tail=2) == "".join(f"{line}\n" for line in lines[-2:])


def test_read_file_leaves_an_ordinary_file_alone(tmp_path: Path) -> None:
    (tmp_path / "small.txt").write_text("a\nb\n", encoding="utf-8")
    tools = {t.__name__: t for t in build_file_tools(tmp_path)}

    assert tools["Read"](path="small.txt") == "a\nb\n"


def test_read_file_on_a_binary_file_says_what_read_can_show(tmp_path: Path) -> None:
    (tmp_path / "data.bin").write_bytes(b"PK\x03\x04\x91\x92 not utf-8")
    tools = _tools_by_name(tmp_path)

    with pytest.raises(ValueError, match="neither text nor a Word, Excel, PowerPoint or PDF"):
        tools["Read"](path="data.bin", tail=60)


def test_read_file_reads_a_gbk_csv_and_says_which_encoding(tmp_path: Path) -> None:
    """Chinese-locale Excel saves "CSV (逗号分隔)" as GBK; Read used to
    call it "not a text file"."""
    gbk = "客户编号,客户名称\r\nC001,瑞精机电有限公司\r\n".encode("gbk")
    (tmp_path / "客户.csv").write_bytes(gbk)
    tools = _tools_by_name(tmp_path)

    text = tools["Read"](path="客户.csv")

    assert "GB18030" in text and "encoding='gb18030'" in text
    assert text.endswith("客户编号,客户名称\nC001,瑞精机电有限公司\n")
    assert tools["Read"](path="客户.csv", tail=1).endswith("C001,瑞精机电有限公司\n")


def test_read_file_still_refuses_real_binary_files(tmp_path: Path) -> None:
    (tmp_path / "blob.bin").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\xff\xfe")
    (tmp_path / "doc.pdf").write_bytes(b"%PDF-1.7\n\xb5\xb6\xb7\xb8")
    tools = _tools_by_name(tmp_path)

    for name in ("blob.bin", "doc.pdf"):
        with pytest.raises(ValueError, match="Read can't show it"):
            tools["Read"](path=name)


def test_search_files_finds_text_in_a_gbk_file(tmp_path: Path) -> None:
    (tmp_path / "customers.csv").write_bytes("C001,瑞精机电有限公司\n".encode("gbk"))
    tools = _tools_by_name(tmp_path)

    result = tools["Grep"](query="瑞精机电")

    assert [m["path"] for m in result["matches"]] == ["customers.csv"]  # type: ignore[index]


def test_edit_file_keeps_a_gbk_file_in_gbk(tmp_path: Path) -> None:
    target = tmp_path / "rates.csv"
    target.write_bytes("月份,汇率\r\n2026-07,7.18\r\n".encode("gbk"))
    tools = _tools_by_name(tmp_path)
    tools["Read"](path="rates.csv")

    tools["Edit"](path="rates.csv", old_text="2026-07,7.18\n", new_text="2026-07,7.20\n")
    tools["MultiEdit"](path="rates.csv", edits=[{"old_text": "月份", "new_text": "月"}])

    assert target.read_bytes().decode("gbk").replace("\r\n", "\n") == "月,汇率\n2026-07,7.20\n"


def test_glob_reads_double_star_as_any_number_of_folders(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    for name in ("top.txt", "reports/a.txt", "reports/deep/b.txt", "reports/deep/more/c.txt"):
        tools["Write"](path=name, content="x")

    def listed(**kwargs: object) -> list[str]:
        return sorted(tools["Glob"](**kwargs)["files"])

    assert listed(pattern="**/*.txt") == [
        "reports/a.txt", "reports/deep/b.txt", "reports/deep/more/c.txt", "top.txt",
    ]  # fmt: skip
    assert listed(pattern="reports/**/*.txt") == [
        "reports/a.txt", "reports/deep/b.txt", "reports/deep/more/c.txt",
    ]  # fmt: skip
    assert listed(pattern="reports/*.txt", recursive=False) == ["reports/a.txt"]
    assert listed(pattern="deep/[ab].txt") == ["reports/deep/b.txt"]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("Write", {"content": "replaced"}),
        ("Edit", {"old_text": "kept", "new_text": "replaced"}),
        ("MultiEdit", {"edits": [{"old_text": "kept", "new_text": "replaced"}]}),
    ],
)
def test_a_file_this_conversation_has_not_read_is_not_changed(
    tmp_path: Path, tool: str, arguments: dict[str, Any]
) -> None:
    (tmp_path / "notes.txt").write_text("kept", encoding="utf-8")
    tools = _tools_by_name(tmp_path)

    with pytest.raises(ValueError, match="Read notes.txt before changing it"):
        tools[tool](path="notes.txt", **arguments)
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "kept"

    tools["Read"](path="notes.txt", head=1)
    tools[tool](path="notes.txt", **arguments)
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "replaced"


def test_a_saved_workflow_step_may_change_a_file_no_model_read(tmp_path: Path) -> None:
    (tmp_path / "report.md").write_text("last run", encoding="utf-8")
    tools = _tools_by_name(tmp_path)

    token = current_agent.set(SAVED_STEP)
    try:
        tools["Write"](path="report.md", content="this run")
    finally:
        current_agent.reset(token)

    assert (tmp_path / "report.md").read_text(encoding="utf-8") == "this run"


def test_a_moved_or_copied_file_stays_read_at_its_new_place(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["Write"](path="a.txt", content="draft")
    tools["CopyFile"](source="a.txt", destination="copy.txt")
    tools["MoveFile"](source="a.txt", destination="moved.txt")

    tools["Edit"](path="copy.txt", old_text="draft", new_text="copy")
    tools["Edit"](path="moved.txt", old_text="draft", new_text="moved")

    tools["Write"](path="folder/a.txt", content="inside")
    tools["MoveFile"](source="folder", destination="renamed")
    tools["Edit"](path="renamed/a.txt", old_text="inside", new_text="moved with its folder")

    (tmp_path / "unread.txt").write_text("other", encoding="utf-8")
    tools["MoveFile"](source="unread.txt", destination="moved.txt", overwrite=True)
    with pytest.raises(ValueError, match="before changing it"):
        tools["Edit"](path="moved.txt", old_text="other", new_text="x")


@pytest.mark.parametrize("path", ["sales.html", "sales.dashboard/data/q1.json"])
def test_dashboard_writers_share_revisions_and_publish_whole_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    first, second = _tools_by_name(tmp_path), _tools_by_name(tmp_path)
    first["Write"](path=path, content="old")
    second["Read"](path=path)
    first["Write"](path=path, content="current")
    with pytest.raises(ValueError, match="changed since"):
        second["Write"](path=path, content="stale")

    def fail(*args: object) -> None:
        raise OSError("publish failed")

    from coscribe.tools import _file_locks

    monkeypatch.setattr(_file_locks, "replace_with_retry", fail)
    with pytest.raises(OSError, match="publish failed"):
        first["Write"](path=path, content="interrupted")
    assert (tmp_path / path).read_bytes() == b"current"


def _kept_folder(root: Path) -> Path:
    settings = root / ".coscribe" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text("{}", encoding="utf-8")
    return settings


@pytest.mark.parametrize(
    "source, destination",
    [
        (".coscribe", "elsewhere"),
        (".coscribe", ".coscribe-old"),
        ("./docs/../.coscribe/", "docs/kept"),
        ("absolute", "elsewhere"),
    ],
)
def test_a_folders_own_settings_folder_is_not_moved_or_renamed(
    tmp_path: Path, source: str, destination: str
) -> None:
    settings = _kept_folder(tmp_path)
    (tmp_path / "docs").mkdir()
    tools = _tools_by_name(tmp_path)
    source = str(settings.parent) if source == "absolute" else source

    with pytest.raises(PermissionError, match="only the user moves or renames it"):
        tools["MoveFile"](source=source, destination=destination)

    assert settings.is_file() and not (tmp_path / destination).exists()


def test_a_linked_settings_folder_is_not_moved_through_its_name(tmp_path: Path) -> None:
    kept = tmp_path / "kept"
    kept.mkdir()
    try:
        (tmp_path / ".coscribe").symlink_to(kept, target_is_directory=True)
    except OSError:
        pytest.skip("this account can't make links")

    with pytest.raises(PermissionError, match="only the user moves or renames it"):
        _tools_by_name(tmp_path)["MoveFile"](source=".coscribe", destination="elsewhere")

    assert kept.is_dir()


@pytest.mark.skipif(os.name != "nt", reason="names ignore case on Windows only")
def test_a_folders_own_settings_folder_is_known_in_any_case(tmp_path: Path) -> None:
    settings = _kept_folder(tmp_path)

    with pytest.raises(PermissionError, match="only the user moves or renames it"):
        _tools_by_name(tmp_path)["MoveFile"](source=".COSCRIBE", destination="elsewhere")

    assert settings.is_file()


def test_what_a_settings_folder_holds_besides_settings_can_still_be_moved(tmp_path: Path) -> None:
    settings = _kept_folder(tmp_path)
    skill = settings.parent / "skills" / "old" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("text", encoding="utf-8")
    tools = _tools_by_name(tmp_path)

    tools["MoveFile"](source=".coscribe/skills/old", destination=".coscribe/skills/new")
    tools["Write"](path=".coscribe/skills/more/SKILL.md", content="text")

    assert (tmp_path / ".coscribe" / "skills" / "new" / "SKILL.md").is_file()
    assert (tmp_path / ".coscribe" / "skills" / "more" / "SKILL.md").is_file()


@pytest.mark.parametrize("source", [".", "docs/..", "absolute", "above"])
def test_the_workspace_folder_is_not_moved_or_renamed(tmp_path: Path, source: str) -> None:
    shared = tmp_path / "shared"
    workspace = shared / "workspace"
    settings = _kept_folder(workspace)
    (workspace / "docs").mkdir()
    other = tmp_path / "other"
    other.mkdir()
    tools = {
        tool.__name__: tool  # type: ignore[attr-defined]
        for tool in build_file_tools(workspace, extra_deletable=[shared, other])
    }
    named = {"absolute": str(workspace), "above": str(shared)}

    with pytest.raises(PermissionError, match="holds the workspace folder"):
        tools["MoveFile"](source=named.get(source, source), destination=str(other / "moved"))

    assert settings.is_file() and not list(other.iterdir())
    # What is in it, and folders beside it, still move.
    tools["MoveFile"](source="docs", destination=str(other / "docs"))
    (shared / "beside").mkdir()
    tools["MoveFile"](source=str(shared / "beside"), destination=str(other / "beside"))
    assert sorted(p.name for p in other.iterdir()) == ["beside", "docs"]
