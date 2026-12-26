"""A preview and a check share the office program's work, never the checks themselves."""

from __future__ import annotations

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest
from docx import Document
from openpyxl import Workbook
from pptx import Presentation

from coscribe.runtime import current_agent
from coscribe.tools import (
    WorkspaceScope,
    _check_document,
    _office_com,
    build_convert_tools,
    build_document_tools,
    build_presentation_tools,
    libreoffice,
    render_single_page_preview,
)
from tests.test_page_check import _HALF, _pdf


@pytest.fixture
def runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    launcher = tmp_path / "office"
    launcher.write_bytes(b"version 1")
    calls: list[bytes] = []

    def convert(launcher: Path, source: Path, outdir: Path, *args: object) -> Path:
        path = _pdf(outdir / f"{source.stem}.pdf", [_HALF, []] if not calls else [_HALF])
        calls.append(path.read_bytes())
        return path

    monkeypatch.setattr(_office_com, "program_for", lambda _: None)
    monkeypatch.setattr(libreoffice, "find_libreoffice", lambda _: (launcher, "system"))
    monkeypatch.setattr(libreoffice, "_convert", convert)
    return calls


def test_word_write_preview_then_check_and_export(tmp_path: Path, runs: list[bytes]) -> None:
    state = tmp_path / "state"
    tools = build_document_tools(tmp_path, state_dir=state)
    write = next(tool for tool in tools if tool.__name__ == "WriteDocument")
    convert, check, _ = build_convert_tools(tmp_path, state_dir=state)
    with WorkspaceScope.track_extra_folders([]):
        result = write("draft.docx", "The first draft")
        assert result["preview_path"] and result["page_check"]["pages"] == 2
        report = check("draft.docx")
        assert report["checked"] == ["package", "review", "layout"]
        assert report["not_checked"] == {} and report["pages"] == 2
        assert report["findings"][0]["where"] == {"page": 2}
        assert "reuse_note" not in report
        export = convert("draft.docx", "pdf")
        assert export["receipt"]["output_sha256"] == hashlib.sha256(runs[0]).hexdigest()
        assert len(runs) == 1
        (tmp_path / "draft.pdf").write_bytes(b"somebody's replacement")
        with pytest.raises(FileExistsError):
            convert("draft.docx", "pdf")
        assert (tmp_path / "draft.pdf").read_bytes() == b"somebody's replacement"
        assert render_single_page_preview(tmp_path / "draft.docx", state, 2)[0]
        assert len(runs) == 1
    assert not list(state.rglob("*.pdf"))


def test_check_then_preview_workbook_and_change(tmp_path: Path, runs: list[bytes]) -> None:
    book = tmp_path / "book.xlsx"
    workbook = Workbook()
    workbook.active["A1"] = "Orders"
    workbook.save(book)
    with ZipFile(book, "a") as package:
        package.comment = b"A"
    state = tmp_path / "state"
    _, check, _ = build_convert_tools(tmp_path, state_dir=state)
    with (
        WorkspaceScope.track_extra_folders([]),
        patch("coscribe.tools._office_layout._stamp", return_value=(123,)),
    ):
        report = check(book.name)
        assert report["checked"] == ["package", "cells", "layout"]
        assert render_single_page_preview(book, state, 2)[0]
        assert len(runs) == 1
        before = book.stat()
        # A changed ZIP comment keeps both the size and modification time.
        book.write_bytes(book.read_bytes()[:-1] + b"B")
        os.utime(book, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert book.stat().st_size == before.st_size
        assert check(book.name)["pages"] == 1
        assert len(runs) == 2


def test_slide_ranges_share_the_full_pdf_and_still_check(tmp_path: Path, runs: list[bytes]) -> None:
    deck = Presentation()
    for i in range(2):
        deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = f"Group {i}"
    deck.save(tmp_path / "deck.pptx")
    state = tmp_path / "state"
    tools = build_presentation_tools(tmp_path, state_dir=state)
    preview = next(tool for tool in tools if tool.__name__ == "PreviewSlides")
    _, check, _ = build_convert_tools(tmp_path, state_dir=state)
    with WorkspaceScope.track_extra_folders([]):
        assert len(preview("deck.pptx", 1)["preview_paths"]) == 1
        assert len(preview("deck.pptx", 2)["preview_paths"]) == 2
        assert check("deck.pptx")["checked"] == ["package", "slides"]
        assert len(runs) == 1


@pytest.fixture
def word(tmp_path: Path) -> Path:
    doc = Document()
    doc.add_paragraph("Status")
    source = tmp_path / "memo.docx"
    doc.save(source)
    return source


def test_actor_turn_profile_engine_and_grant_changes(word: Path, runs: list[bytes]) -> None:
    root = word.parent
    state = root / "state"
    folders = [root]
    _, check, _ = build_convert_tools(root / "chat", state_dir=state, extra_readable=folders)

    def preview() -> None:
        assert render_single_page_preview(word, state, 1)[0]

    with WorkspaceScope.track_extra_folders(folders):
        preview()
        preview()
        assert len(runs) == 1
        token = current_agent.set("reviewer")
        try:
            preview()
            assert len(runs) == 2
        finally:
            current_agent.reset(token)
        preview()
        assert len(runs) == 2
        (root / "office").write_bytes(b"version 2")
        preview()
        assert len(runs) == 3
        settings = libreoffice.run_profile(state) / "user" / "registrymodifications.xcu"
        settings.parent.mkdir(parents=True)
        settings.write_bytes(b"first")
        preview()
        settings.write_bytes(b"other")
        preview()
        assert len(runs) == 5
        folders.append(root / "other")
        preview()
        assert len(runs) == 6
        folders.clear()
        with pytest.raises(PermissionError):
            check(str(word))
        assert len(runs) == 6
    with WorkspaceScope.track_extra_folders([root]):
        preview()
    preview()
    preview()
    assert len(runs) == 9


def test_sibling_workers_share_only_the_layout(word: Path, runs: list[bytes]) -> None:
    state = word.parent / "state"
    _, check, _ = build_convert_tools(word.parent, state_dir=state)
    with WorkspaceScope.track_extra_folders([]), ThreadPoolExecutor(max_workers=2) as workers:
        preview = workers.submit(copy_context().run, render_single_page_preview, word, state, 2)
        report = workers.submit(copy_context().run, check, word.name)
        assert preview.result()[0]
        assert report.result()["findings"][0]["where"] == {"page": 2}
        assert len(runs) == 1


def test_external_links_fields_and_formulae_convert_again(word: Path, runs: list[bytes]) -> None:
    book = word.with_suffix(".xlsx")
    workbook = Workbook()
    workbook.active["A1"] = "=NOW()"
    workbook.save(book)
    field = word.with_name("field.docx")
    field.write_bytes(word.read_bytes())
    with ZipFile(word, "a") as package:
        package.writestr(
            "word/_rels/header1.xml.rels",
            '<Relationships><Relationship TargetMode="External" Target="photo.png"/>'
            "</Relationships>",
        )
    with ZipFile(field, "a") as package:
        package.writestr("word/header1.xml", "<hdr><instrText>DATE</instrText></hdr>")
    with WorkspaceScope.track_extra_folders([]):
        for path in (word, book, field):
            for _ in range(2):
                assert render_single_page_preview(path, word.parent, 1)[0]
    assert len(runs) == 6


def test_partial_and_hidden_slide_conversions_are_separate(
    tmp_path: Path, runs: list[bytes]
) -> None:
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0])
    source = tmp_path / "slides.pptx"
    deck.save(source)
    with WorkspaceScope.track_extra_folders([]):
        assert render_single_page_preview(source, tmp_path, 1)[0]
        for page, hidden in [(1, False), (None, True)]:
            target = tmp_path / f"export-{page}.pdf"
            libreoffice.convert_with_libreoffice(
                tmp_path, source, target, "pdf", 60, page=page, include_hidden_slides=hidden
            )
            assert target.read_bytes() == runs[-1] != runs[0]
        assert render_single_page_preview(source, tmp_path, 2)[0]
        assert len(runs) == 3


def test_failed_conversions_and_failed_checks_can_retry(word: Path, runs: list[bytes]) -> None:
    _, check, _ = build_convert_tools(word.parent, state_dir=word.parent)
    bad = word.parent / "truncated.pdf"
    bad.write_bytes(b"%PDF-1.5\n%%EOF")
    with WorkspaceScope.track_extra_folders([]):
        with patch.object(libreoffice, "_convert", side_effect=OSError):
            assert "layout" in check(word.name)["not_checked"]
        with patch.object(libreoffice, "_convert", return_value=bad):
            assert "layout" in check(word.name)["not_checked"]
        with patch.object(_check_document, "counted_page_findings", side_effect=OSError):
            assert "layout" in check(word.name)["not_checked"]
        assert check(word.name)["pages"] == 2
        assert len(runs) == 1


def test_source_replaced_during_render_is_not_remembered(word: Path, runs: list[bytes]) -> None:
    original = libreoffice._convert

    def concurrent_save(*args: object) -> Path:
        made = original(*args)
        Document().save(word)
        return made

    with WorkspaceScope.track_extra_folders([]):
        with patch.object(libreoffice, "_convert", concurrent_save):
            assert render_single_page_preview(word, word.parent, 1)[0] is None
        assert render_single_page_preview(word, word.parent, 1)[0]
        assert len(runs) == 2


def test_oversized_layouts_are_not_kept(word: Path, runs: list[bytes]) -> None:
    with WorkspaceScope.track_extra_folders([]), patch("coscribe.tools._office_layout._MAX_PDF", 8):
        for _ in range(2):
            assert render_single_page_preview(word, word.parent, 1)[0]
    assert len(runs) == 2


def test_com_uses_the_selected_server_and_falls_back_only_when_absent(
    word: Path, runs: list[bytes]
) -> None:
    def save(prog: str, script: str, env: dict[str, str], timeout: float, reason: str) -> None:
        _pdf(Path(env["COSCRIBE_TARGET"]), [_HALF])

    _, check, _ = build_convert_tools(word.parent, state_dir=word.parent)
    with (
        WorkspaceScope.track_extra_folders([]),
        patch.object(_office_com, "run_job", side_effect=save) as jobs,
        patch.object(_office_com, "_server", return_value=word.parent / "office"),
        patch.object(_office_com, "program_for", return_value="Word.Application") as program,
    ):
        assert render_single_page_preview(word, word.parent, 1)[0]
        assert check(word.name)["pages"] == 1
        assert jobs.call_count == 1
        program.return_value = "KWps.Application"
        assert render_single_page_preview(word, word.parent, 1)[0]
        assert jobs.call_count == 2
        program.return_value = None
        assert render_single_page_preview(word, word.parent, 2)[0]
        assert len(runs) == 1


def test_com_registration_must_identify_an_executable(tmp_path: Path) -> None:
    server = tmp_path / "Office Files" / "WINWORD.EXE"
    registry = Mock()
    registry.QueryValue.side_effect = ["{id}", f'"{server}" /Automation', "{id}", "word", OSError]
    with patch.dict("sys.modules", winreg=registry), patch.object(_office_com, "sys") as system:
        system.platform = "win32"
        assert _office_com._server("Word.Application") == server
        assert _office_com._server("Word.Application") is None
        assert _office_com._server("Word.Application") is None


def test_turn_bounds_paths_and_rechecks_availability(word: Path, runs: list[bytes]) -> None:
    other = word.with_name("another.docx")
    other.write_bytes(word.read_bytes())
    with WorkspaceScope.track_extra_folders([]), patch("coscribe.tools._office_layout._SLOTS", 1):
        for path in (word, other, other, word):
            assert render_single_page_preview(path, word.parent, 1)[0]
        assert len(runs) == 3
        with patch.object(libreoffice, "find_libreoffice", return_value=None):
            _, check, _ = build_convert_tools(word.parent, state_dir=word.parent)
            assert "layout" in check(word.name)["not_checked"]
