"""Receipts and refusal controls for PDF edits and whole replacements."""

from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools.office.pdf import PdfToolkit, edit


def _pdf(path: Path, titles: list[str]) -> None:
    page = Canvas(str(path), invariant=1)
    for n, title in enumerate(titles, 1):
        page.drawString(72, 701, title)
        page.drawString(72, 800, "Document")
        page.drawString(72, 22, f"Article {n}")
        page.showPage()
    page.save()


@pytest.mark.parametrize(
    "ops",
    [
        [{"op": "move", "pages": "3", "to": 2, "renumber": False}],
        [{"op": "keep", "pages": "1,3"}],
        [{"op": "delete", "pages": "2", "renumber": False}],
        [{"op": "insert", "from": "one.pdf", "at": 2}],
        [{"op": "insert", "from": "one.pdf"}, {"op": "copy_header"}],
        [{"op": "properties", "title": "Revised"}],
        [{"op": "running_text", "pages": "2-3", "text": "Article {n}", "first": 10}],
    ],
    ids=["move", "keep", "delete", "insert", "copy_header", "properties", "running_text"],
)
def test_pdf_edit_refuses_extra_cover_change(
    tmp_path: Path, ops: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    book = tmp_path / "book.pdf"
    _pdf(book, ["Cover", "Second", "Third"])
    _pdf(tmp_path / "one.pdf", ["Extra"])
    original = book.read_bytes()
    tools = PdfToolkit(tmp_path)
    report = tools.modify_pdf(book.name, ops, save_as="checked.pdf")
    receipt = report["receipt"]
    assert receipt["requested"] and not receipt["collateral"]
    assert book.read_bytes() == original
    copy = tmp_path / "checked.pdf"
    saved = copy.read_bytes()
    assert "Cover" in PdfReader(copy).pages[0].extract_text()
    render = edit.apply_edits

    def collateral(source: BytesIO, stage: Path, *args: Any) -> dict[str, Any]:
        result = render(source, stage, *args)
        writer = PdfWriter(clone_from=PdfReader(BytesIO(stage.read_bytes())))
        if ops[0]["op"] == "running_text":
            result["running_text"][0]["changed"].append(1)
            del writer.pages[0]["/Contents"]
        else:
            writer.pages[0].rotate(90)
        writer.write(stage)
        return result

    monkeypatch.setattr(edit, "apply_edits", collateral)
    with pytest.raises(ValueError, match="collateral.*page 1"):
        tools.modify_pdf(book.name, ops, save_as=copy.name)
    assert book.read_bytes() == original
    assert copy.read_bytes() == saved
    if ops[0]["op"] != "keep":
        with pytest.raises(ValueError, match="collateral.*page 1"):
            tools.modify_pdf(book.name, ops)
        assert book.read_bytes() == original


def test_footer_does_not_authorize_body_edits_on_the_same_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pypdf.generic import TextStringObject

    from .test_pdf_running_text import _tools

    book, copy = tmp_path / "book.pdf", tmp_path / "checked.pdf"
    _pdf(book, ["Warehouse A", "Warehouse B"])
    original = book.read_bytes()
    modify = _tools(tmp_path)["EditPdf"]
    ops = [{"op": "running_text", "pages": "2", "text": "Article {n}", "first": 10}]
    clean = modify(path=book.name, ops=ops, save_as=copy.name)
    saved = copy.read_bytes()
    assert clean["receipt"]["requested"] == ["page 2"]
    assert not clean["receipt"]["unverified"] and not clean["receipt"]["collateral"]
    assert PdfReader(copy).pages[1].extract_text().splitlines() == [
        "Warehouse B",
        "Document",
        "Article 11",
    ]
    render = edit.apply_edits

    def damaged(source: BytesIO, stage: Path, *args: Any) -> dict[str, Any]:
        result = render(source, stage, *args)
        writer = PdfWriter(clone_from=PdfReader(BytesIO(stage.read_bytes())))
        page = writer.pages[1]
        stream = page.get_contents()
        assert stream is not None
        for operands, operator in stream.operations:
            if operator == b"Tj" and operands[0] == "Warehouse B":
                operands[0] = TextStringObject("Different warehouse")
        page.replace_contents(stream)
        writer.write(stage)
        assert PdfReader(stage).pages[1].extract_text().splitlines() == [
            "Different warehouse",
            "Document",
            "Article 11",
        ]
        return result

    monkeypatch.setattr(edit, "apply_edits", damaged)
    for destination in (copy.name, ""):
        with pytest.raises(ValueError, match="collateral.*page 2"):
            modify(path=book.name, ops=ops, save_as=destination)
        assert book.read_bytes() == original and copy.read_bytes() == saved


def test_two_footers_distinguish_verified_order_from_a_hidden_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = tmp_path / "book.pdf"
    _pdf(book, ["Warehouse A", "Warehouse B"])
    original = book.read_bytes()
    tools = PdfToolkit(tmp_path)
    ops = [{"op": "running_text", "pages": "1-2", "text": "Article {n}", "first": 10}]

    def lines(name: str) -> list[list[str]]:
        return [page.extract_text().splitlines() for page in PdfReader(tmp_path / name).pages]

    clean = tools.modify_pdf(book.name, ops, save_as="clean.pdf")
    assert lines("clean.pdf") == [
        ["Warehouse A", "Document", "Article 10"],
        ["Warehouse B", "Document", "Article 11"],
    ]
    assert clean["receipt"]["requested"] == ["page 1", "page 2"]
    assert not clean["receipt"]["collateral"] and not clean["receipt"]["unverified"]
    assert "note" not in clean

    # Simulate an undeclared swap before the renderer updates both footers.
    render = edit.apply_edits

    def swapped(source: BytesIO, stage: Path, *args: Any) -> dict[str, Any]:
        writer = PdfWriter(clone_from=PdfReader(source))
        writer.root_object["/Pages"]["/Kids"].reverse()
        reordered = BytesIO()
        writer.write(reordered)
        return render(reordered, stage, *args)

    monkeypatch.setattr(edit, "apply_edits", swapped)
    uncertain = tools.modify_pdf(book.name, ops, save_as="uncertain.pdf")
    assert lines("uncertain.pdf") == [
        ["Warehouse B", "Document", "Article 10"],
        ["Warehouse A", "Document", "Article 11"],
    ]
    assert uncertain["receipt"]["unverified"] == ["page order"]
    assert "Page order was not verified" in uncertain["note"]
    assert book.read_bytes() == original


@pytest.mark.parametrize("save_as", ["", "copy.pdf"])
def test_external_save_during_pdf_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, save_as: str
) -> None:
    book = tmp_path / "book.pdf"
    _pdf(book, ["Old", "More"])
    tools = PdfToolkit(tmp_path)
    tools.read_pdf(book.name)
    render = edit.apply_edits
    external = tmp_path / "other.pdf"
    _pdf(external, ["Other"])

    def concurrent(*args: Any) -> dict[str, Any]:
        result = render(*args)
        book.write_bytes(external.read_bytes())
        return result

    monkeypatch.setattr(edit, "apply_edits", concurrent)
    with pytest.raises(ValueError, match="changed"):
        tools.modify_pdf(book.name, [{"op": "delete", "pages": "2"}], save_as)
    assert book.read_bytes() == external.read_bytes()
    assert not (tmp_path / "copy.pdf").exists()


def test_whole_pdf_replacement_binds_previous_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from reportlab.platypus import SimpleDocTemplate

    book = tmp_path / "book.pdf"
    tools = PdfToolkit(tmp_path)
    _pdf(book, ["Original", "Notes"])
    replaced: Any = tools.write_pdf(book.name, "Replacement")
    receipt = replaced["receipt"]
    assert receipt["requested"] == ["whole file replacement"]
    assert receipt["previous_pages"] == 2
    assert "Replacement" in PdfReader(book).pages[0].extract_text()
    external = tmp_path / "other.pdf"
    _pdf(external, ["Other"])
    build = SimpleDocTemplate.build

    def concurrent(*args: Any, **kwargs: Any) -> None:
        build(*args, **kwargs)
        book.write_bytes(external.read_bytes())

    monkeypatch.setattr(SimpleDocTemplate, "build", concurrent)
    with pytest.raises(ValueError, match="changed"):
        tools.write_pdf(book.name, "Mine")
    assert book.read_bytes() == external.read_bytes()


def test_replacement_refuses_unplanned_pdf_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = tmp_path / "book.pdf"
    _pdf(book, ["Original"])
    before = book.read_bytes()
    write = Path.write_bytes

    def damage(path: Path, data: bytes) -> int:
        if path.match(".coscribe-*.tmp"):
            writer = PdfWriter(clone_from=PdfReader(BytesIO(data)))
            writer.add_blank_page()
            extra = BytesIO()
            writer.write(extra)
            data = extra.getvalue()
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", damage)
    with pytest.raises(ValueError):
        PdfToolkit(tmp_path).write_pdf(book.name, "Replacement")
    assert book.read_bytes() == before
