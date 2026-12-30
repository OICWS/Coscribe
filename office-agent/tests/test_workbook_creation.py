"""Publication of new and guarded workbook copies through the public tools."""

import os
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook

from coscribe.tools.office.xlsx import build, build_spreadsheet_tools

from .test_xlsx_blocks import _table, _with_sparklines

# Only a rebuild sends the edit of a cell to a copy.
pytestmark = pytest.mark.usefixtures("workbook_rebuild")


def _save(path: Path, tool: str) -> dict[str, Any]:
    tools = {item.__name__: item for item in build_spreadsheet_tools(path.parent)}
    if tool == "WriteCells":
        return tools[tool](
            path=path.name, blocks=[{"sheet": "Data", "at": "A5", "rows": [["Gym"]]}]
        )
    return tools[tool](path=path.name, ops=[{"op": "add_sheet", "name": "Extra"}])


@pytest.mark.parametrize("tool", ["WriteCells", "EditSpreadsheet"])
@pytest.mark.parametrize("guarded", [False, True])
def test_new_workbook_receipt_matches_the_saved_copy(
    tmp_path: Path, tool: str, guarded: bool
) -> None:
    path = tmp_path / "book.xlsx"
    if guarded:
        path = _with_sparklines(_table(path))
    original = path.read_bytes() if guarded else None
    report = _save(path, tool)
    output = tmp_path / report["path"]
    assert report["saved_as_copy"] == guarded
    receipt = report["receipt"]
    assert receipt["output_sha256"] == sha256(output.read_bytes()).hexdigest()
    # A cell edit puts the sparklines back into its copy. A structural edit names their loss.
    sparklines = "extension Data!{05C60535-1F16-4fd2-B633-F4F36F0B64E0}"
    assert receipt["collateral"] == ([sparklines] if guarded and tool != "WriteCells" else [])
    if original is not None:
        assert path.read_bytes() == original
        assert receipt["source_sha256"] == sha256(original).hexdigest()
        assert receipt["requested"] == (
            ["cell Data!A5"] if tool == "WriteCells" else ["sheet Extra"]
        )
    else:
        assert receipt["requested"] == ["create workbook book.xlsx"]
    book = load_workbook(output)
    if tool == "WriteCells":
        assert book["Data"]["A5"].value == "Gym"
    else:
        assert "Extra" in book.sheetnames


@pytest.mark.parametrize("race", ["new destination", "copy destination", "copy source"])
def test_creation_refuses_a_changed_input_or_an_occupied_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, race: str
) -> None:
    source = tmp_path / "book.xlsx"
    target = source
    if race.startswith("copy"):
        source = _with_sparklines(_table(source))
        target = source.with_name("sparkline (coscribe).xlsx")
    other = source if race == "copy source" else target
    before = {path: path.read_bytes() for path in tmp_path.iterdir()}
    report = build._report

    def intervene(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = report(*args, **kwargs)
        other.write_bytes(b"someone else's file")
        return result

    monkeypatch.setattr(build, "_report", intervene)
    with pytest.raises(ValueError, match="revision conflict"):
        _save(source, "WriteCells")
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == {
        **before,
        other: b"someone else's file",
    }


@pytest.mark.parametrize("fault", ["source disappeared", "candidate changed"])
def test_guarded_copy_needs_the_original_and_the_checked_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    source = _with_sparklines(_table(tmp_path / "book.xlsx"))
    before = {path: path.read_bytes() for path in tmp_path.iterdir()}
    publish = build._publish_new

    def intervene(path, target, temporary, base, edit):
        if fault == "source disappeared":
            source.unlink()
        else:
            temporary.write_bytes(b"not the verified workbook")
        return publish(path, target, temporary, base, edit)

    monkeypatch.setattr(build, "_publish_new", intervene)
    with pytest.raises(ValueError, match="revision conflict"):
        _save(source, "WriteCells")
    if fault == "source disappeared":
        del before[source]
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == before


@pytest.mark.parametrize("tool", ["WriteCells", "EditSpreadsheet", "ConvertFile"])
@pytest.mark.parametrize("operation", ["write", "replace"])
def test_source_change_at_exclusive_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str, operation: str
) -> None:
    """An unrelated writer acts just inside the last filesystem operation."""

    from .test_convert_tool import _convert, _fake_office

    source = _with_sparklines(_table(tmp_path / "book.xlsx"))
    target = source.with_name("sparkline (coscribe).xlsx")
    if tool == "ConvertFile":
        _fake_office(monkeypatch)
        target = source.with_suffix(".pdf")
    previous = source.read_bytes()
    newer = b"outside revision"
    incoming = tmp_path / "incoming.xlsx"
    if operation == "replace":
        incoming.write_bytes(newer)
    action = "rename" if os.name == "nt" else "hardlink_to"
    publish = getattr(Path, action)
    attempts = []

    def intervene(first: Path, second: Path) -> Any:
        if (second if os.name == "nt" else first) == target:
            attempts.append(operation)
            try:
                if operation == "replace":
                    incoming.replace(source)
                else:
                    source.write_bytes(newer)
            except PermissionError:
                if os.name != "nt":
                    raise
        return publish(first, second)

    def save() -> dict[str, Any]:
        if tool == "ConvertFile":
            return _convert(tmp_path)(path=source.name, to_format="pdf")
        return _save(source, tool)

    monkeypatch.setattr(Path, action, intervene)
    if os.name == "nt":
        receipt = save()["receipt"]
        assert source.read_bytes() == previous
        assert receipt["source_sha256"] == sha256(previous).hexdigest()
        assert receipt["output_sha256"] == sha256(target.read_bytes()).hexdigest()
        source.write_bytes(newer)  # the sharing restriction ends at publication
    else:
        with pytest.raises(ValueError, match="revision conflict"):
            save()
        assert not target.exists()
    assert attempts == [operation]
    assert source.read_bytes() == newer


@pytest.mark.skipif(os.name != "nt", reason="Windows mandatory file sharing")
def test_already_open_writer_blocks_copy_until_closed(tmp_path: Path) -> None:
    source = _with_sparklines(_table(tmp_path / "book.xlsx"))
    before = {path: path.read_bytes() for path in tmp_path.iterdir()}
    with source.open("r+b"), pytest.raises(ValueError, match="revision conflict"):
        _save(source, "WriteCells")
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == before
    assert _save(source, "WriteCells")["saved_as_copy"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX link publication")
@pytest.mark.parametrize("action", ["modify", "replace", "remove"])
def test_late_source_conflict_respects_an_outside_change_to_the_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    source = _with_sparklines(_table(tmp_path / "book.xlsx"))
    target = source.with_name("sparkline (coscribe).xlsx")
    link = Path.hardlink_to

    def intervene(path: Path, staged: Path) -> None:
        source.write_bytes(b"external source")
        link(path, staged)
        if action != "modify":
            path.unlink()
        if action != "remove":
            path.write_bytes(b"external output")

    monkeypatch.setattr(Path, "hardlink_to", intervene)
    with pytest.raises(ValueError, match="revision conflict"):
        _save(source, "WriteCells")
    assert source.read_bytes() == b"external source"
    if action == "remove":
        assert not target.exists()
    else:
        assert target.read_bytes() == b"external output"


@pytest.mark.skipif(os.name == "nt", reason="POSIX link publication")
@pytest.mark.parametrize("rollback", ["restore", "occupied", "blocked"])
def test_copy_rollback_does_not_unlink_a_last_moment_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rollback: str,
) -> None:
    source = _with_sparklines(_table(tmp_path / "book.xlsx"))
    target = source.with_name("sparkline (coscribe).xlsx")
    incoming = tmp_path / "incoming.xlsx"
    incoming.write_bytes(b"someone else's file")
    link, unlink, replace = Path.hardlink_to, Path.unlink, os.replace

    def intervene(path: Path, staged: Path) -> None:
        source.write_bytes(b"external source")
        link(path, staged)

    def before_unlink(path, *args, **kwargs):
        if path == target:
            replace(incoming, target)
        unlink(path, *args, **kwargs)

    def before_move(src, dst):
        if src == target:
            replace(incoming, target)
            if rollback == "blocked":
                raise PermissionError("cannot move the output")
        replace(src, dst)
        if src == target and rollback == "occupied":
            target.write_bytes(b"second writer")

    monkeypatch.setattr(Path, "hardlink_to", intervene)
    monkeypatch.setattr(Path, "unlink", before_unlink)
    monkeypatch.setattr(os, "replace", before_move)
    if rollback == "blocked":
        with pytest.raises(PermissionError, match="cannot move the output"):
            _save(source, "WriteCells")
    else:
        with pytest.raises(ValueError, match="revision conflict") as conflict:
            _save(source, "WriteCells")
    assert not incoming.exists()
    assert source.read_bytes() == b"external source"
    recovered = list(tmp_path.glob(".coscribe-recovery-*"))
    if rollback == "occupied":
        [held] = recovered
        assert held.name in str(conflict.value)
        assert held.read_bytes() == b"someone else's file"
        assert target.read_bytes() == b"second writer"
    else:
        assert not recovered
        assert target.read_bytes() == b"someone else's file"
