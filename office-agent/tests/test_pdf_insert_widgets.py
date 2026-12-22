"""Inserted pages must not deliver unregistered form controls."""

from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools import WorkspaceScope
from coscribe.tools.office.pdf import ApprovedInsert, PdfToolkit
from coscribe.tools.office.pdf.verified import PdfEdit


def _document(path: Path, pages: list[tuple[str, str]]) -> None:
    canvas = Canvas(str(path), invariant=1)
    for title, field in pages:
        canvas.drawString(40, 700, title)
        canvas.linkURL("https://example.org/terms", (40, 700, 160, 718))
        if field:
            canvas.acroForm.textfield(name=field, x=100, y=500, width=160, value="Initial")
        canvas.showPage()
    canvas.save()


def _prepare(
    root: Path, ops: list[dict[str, Any]], *, scheduled: bool = False, inplace: bool = False
) -> dict[str, Any]:
    target = "" if inplace else "copy.pdf"
    args = {"path": "book.pdf", "save_as": target, "ops": ops}
    scope = WorkspaceScope(root)
    source = BytesIO((root / "book.pdf").read_bytes())
    donor = BytesIO((root / "appendix.pdf").read_bytes())
    stage = root / "private-stage.pdf"
    if scheduled:
        approved = ApprovedInsert(
            lambda: scope, args, {"operation_id": "test/insert"}, lambda _: None
        )
        return approved.prepare({"source": source, "insert": donor}, stage)
    normal = PdfEdit(scope, "book.pdf", target, ops)
    return normal.prepare({"source": source, "insert:appendix.pdf": donor}, stage)


def _insert(pages: str) -> dict[str, Any]:
    return {"op": "insert", "from": "appendix.pdf", "pages": pages, "at": 2, "renumber": False}


@pytest.mark.parametrize("existing_field", ["", "account", "order_number"])
@pytest.mark.parametrize("scheduled", [False, True])
def test_form_page_is_refused_for_normal_and_scheduled_insertions(
    tmp_path: Path, existing_field: str, scheduled: bool
) -> None:
    _document(tmp_path / "book.pdf", [("Cover", existing_field)])
    _document(tmp_path / "appendix.pdf", [("Order form", "order_number"), ("Terms", "")])
    _document(tmp_path / "copy.pdf", [("Previous copy", "")])
    original = {p: p.read_bytes() for p in tmp_path.glob("*.pdf")}
    for inplace in (True, False):
        with pytest.raises(ValueError, match="inserted page has form controls"):
            _prepare(tmp_path, [_insert("1")], scheduled=scheduled, inplace=inplace)
        assert all(p.read_bytes() == data for p, data in original.items())


@pytest.mark.parametrize("discard_form", [False, True])
def test_unselected_or_later_removed_form_page_does_not_block_safe_insert(
    tmp_path: Path, discard_form: bool
) -> None:
    _document(tmp_path / "book.pdf", [("Account form", "account")])
    _document(tmp_path / "appendix.pdf", [("Order form", "order_number"), ("Terms", "")])
    ops = [_insert("1,2" if discard_form else "2")]
    if discard_form:
        ops.append({"op": "delete", "pages": "2", "renumber": False})
    report = _prepare(tmp_path, ops)
    assert not report["receipt"]["collateral"] and not report["receipt"]["unverified"]
    saved = PdfReader(tmp_path / "private-stage.pdf")
    assert set(saved.get_fields() or {}) == {"account"}
    assert [page.extract_text().strip() for page in saved.pages] == ["Account form", "Terms"]
    assert saved.pages[1].annotations[0].get_object()["/A"]["/URI"] == "https://example.org/terms"
    writer = PdfWriter(clone_from=saved)
    writer.update_page_form_field_values(writer.pages[0], {"account": "C-42"})
    filled = BytesIO()
    writer.write(filled)
    assert PdfReader(filled).get_fields()["account"]["/V"] == "C-42"


def test_form_refusal_preserves_published_inplace_and_save_as_files(tmp_path: Path) -> None:
    _document(tmp_path / "book.pdf", [("Cover", "")])
    _document(tmp_path / "appendix.pdf", [("Order form", "order_number")])
    _document(tmp_path / "copy.pdf", [("Previous delivery", "")])
    original = {p: p.read_bytes() for p in tmp_path.glob("*.pdf")}
    for target in ("", "copy.pdf"):
        with pytest.raises(ValueError, match="inserted page has form controls"):
            PdfToolkit(tmp_path).modify_pdf("book.pdf", [_insert("1")], save_as=target)
        assert all(p.read_bytes() == data for p, data in original.items())
