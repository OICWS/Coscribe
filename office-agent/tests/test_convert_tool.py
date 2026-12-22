"""ConvertFile: legacy formats up to OOXML, and PDF export."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import pytest
from docx import Document

from coscribe.runtime import get_tool_metadata
from coscribe.tools import _office_com
from coscribe.tools.convert import build_convert_tools


def _convert(root: Path):  # type: ignore[no-untyped-def]
    tool, _check, _compare = build_convert_tools(root, state_dir=None)
    return tool


def _fake_office(monkeypatch: pytest.MonkeyPatch, program: str | None = "Word.Application") -> None:
    def convert_(source: Path, target: Path, to_format: str, timeout: float) -> str | None:
        if program is not None:
            target.write_bytes(b"%PDF fake" if to_format == "pdf" else b"converted")
        return program

    monkeypatch.setattr(_office_com, "convert", convert_)


def test_the_tool_writes_files_so_it_is_gated() -> None:
    tool, check, _compare = build_convert_tools(Path("."), state_dir=None)
    metadata = get_tool_metadata(tool)

    assert check.__name__ == "CheckDocument"

    assert metadata.risk_category == "WRITE_LOCAL"
    assert metadata.requires_approval is True


def test_unsupported_source_and_target_are_refused_with_the_options(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    Document().save(str(tmp_path / "a.docx"))
    convert = _convert(tmp_path)

    with pytest.raises(ValueError, match="isn't a type"):
        convert(path="notes.txt", to_format="pdf")
    with pytest.raises(ValueError, match="can become: pdf"):
        convert(path="a.docx", to_format="xlsx")
    with pytest.raises(ValueError, match="does not exist"):
        convert(path="missing.doc", to_format="docx")


def test_an_existing_output_is_never_replaced(tmp_path: Path) -> None:
    Document().save(str(tmp_path / "a.docx"))
    (tmp_path / "a.pdf").write_bytes(b"keep me")
    convert = _convert(tmp_path)

    with pytest.raises(FileExistsError, match="already exists"):
        convert(path="a.docx", to_format="pdf")
    assert (tmp_path / "a.pdf").read_bytes() == b"keep me"


def test_an_output_created_during_conversion_is_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.xls").write_bytes(b"legacy")
    destination = tmp_path / "a.xlsx"

    def convert(source: Path, target: Path, to_format: str, timeout: float) -> str:
        target.write_bytes(b"converted")
        destination.write_bytes(b"another writer")
        return "Excel.Application"

    monkeypatch.setattr(_office_com, "convert", convert)
    with pytest.raises(FileExistsError):
        _convert(tmp_path)(path="a.xls", to_format="xlsx")

    assert destination.read_bytes() == b"another writer"
    assert not list(tmp_path.glob("coscribe_convert_*"))


def test_without_an_office_program_it_says_one_is_needed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    Document().save(str(tmp_path / "a.docx"))
    _fake_office(monkeypatch, program=None)

    with pytest.raises(ValueError, match="needs Microsoft Office"):
        _convert(tmp_path)(path="a.docx", to_format="pdf")


def test_a_legacy_file_becomes_ooxml_next_to_it_and_the_original_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_office(monkeypatch, "Excel.Application")
    (tmp_path / "old.xls").write_bytes(b"legacy")

    result = _convert(tmp_path)(path="old.xls", to_format="xlsx")

    assert result["path"] == "old.xlsx" and result["converted_by"] == "Excel.Application"
    assert (tmp_path / "old.xlsx").read_bytes() == b"converted"
    assert result["receipt"] == {
        "source_sha256": sha256((tmp_path / "old.xls").read_bytes()).hexdigest(),
        "output_sha256": sha256((tmp_path / "old.xlsx").read_bytes()).hexdigest(),
    }
    assert (tmp_path / "old.xls").exists()


def test_a_docx_exports_to_a_pdf_at_the_chosen_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_office(monkeypatch)
    Document().save(str(tmp_path / "a.docx"))

    result = _convert(tmp_path)(path="a.docx", to_format="pdf", output_path="out/合同.pdf")

    assert result["path"] == "out/合同.pdf"
    assert (tmp_path / "out" / "合同.pdf").read_bytes().startswith(b"%PDF")


def test_without_office_or_wps_the_libreoffice_this_computer_has_converts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import convert as convert_module

    Document().save(str(tmp_path / "a.docx"))
    _fake_office(monkeypatch, program=None)
    asked: list[tuple[Path, str]] = []

    def libreoffice(state_dir: Path, source: Path, target: Path, fmt: str, timeout: float) -> str:
        asked.append((state_dir, fmt))
        target.write_bytes(b"%PDF from LibreOffice")
        return "LibreOffice"

    monkeypatch.setattr(convert_module, "convert_with_libreoffice", libreoffice)
    tool, _check, _compare = build_convert_tools(tmp_path, state_dir=tmp_path / "state")

    result = tool(path="a.docx", to_format="pdf")

    assert result["converted_by"] == "LibreOffice" and asked == [(tmp_path / "state", "pdf")]
    assert (tmp_path / "a.pdf").read_bytes() == b"%PDF from LibreOffice"


def test_conversion_rechecks_source_before_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "a.xls"
    source.write_bytes(b"old")

    def convert(source: Path, target: Path, to_format: str, timeout: float) -> str:
        target.write_bytes(b"stale")
        source.write_bytes(b"new")
        return "Excel"

    monkeypatch.setattr(_office_com, "convert", convert)
    with pytest.raises(ValueError, match="revision conflict"):
        _convert(tmp_path)(path="a.xls", to_format="xlsx")
    assert source.read_bytes() == b"new"
    assert not (tmp_path / "a.xlsx").exists()


def test_conversion_publish_failure_leaves_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    source = tmp_path / "a.xls"
    source.write_bytes(b"old")
    _fake_office(monkeypatch)

    def fail(*args: object) -> None:
        raise OSError("publish failed")

    monkeypatch.setattr(Path, "rename" if os.name == "nt" else "hardlink_to", fail)
    with pytest.raises(OSError, match="publish failed"):
        _convert(tmp_path)(path="a.xls", to_format="xlsx")
    assert source.read_bytes() == b"old"
    assert not (tmp_path / "a.xlsx").exists()
