"""Text edits must not remove the inline objects printed beside a Word amount."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml.ns import qn
from lxml import etree
from PIL import Image

from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.docx._package import Package
from coscribe.tools.office.docx._tracked import revisions, settle
from coscribe.tools.office.docx._xml import _TrackedDocxHost


def _stamp():
    out = BytesIO()
    Image.new("RGB", (12, 8), "green").save(out, "PNG")
    out.seek(0)
    return out


def _invoice(layout):
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph._p.set(qn("w14:paraId"), "1A23BC45")
    paragraph.add_run("Claim: ")
    run = paragraph.add_run()
    run.bold = True
    if layout == "before":
        run.add_picture(_stamp())
        run.add_tab()
    run.add_text("EUR 900")
    if layout in {"after", "separate"}:
        side = paragraph.add_run() if layout == "separate" else run
        side.add_break()
        side.add_picture(_stamp())
    run.add_text(" payable")
    doc.add_paragraph("Keep account 700.")._p.set(qn("w14:paraId"), "4E56FA78")
    return doc


def _saved(doc):
    data = BytesIO()
    doc.save(data)
    return data.getvalue()


def _native(data):
    doc = Document(BytesIO(data))
    with ZipFile(BytesIO(data)) as package:
        media = {n: package.read(n) for n in package.namelist() if n.startswith("word/media/")}
    first, second = doc.paragraphs
    significant = []
    for el in first._p.iter():
        if el.tag == qn("w:t"):
            significant.extend(el.text or "")
        elif el.tag in {qn("w:tab"), qn("w:br"), qn("w:drawing")}:
            significant.append(etree.QName(el).localname)
    objects = []
    for el in first._p.iter(qn("w:drawing")):
        rid = next(el.iter(qn("a:blip"))).get(qn("r:embed"))
        image = doc.part.related_parts[rid]
        props = el.getparent().find(qn("w:rPr"))
        objects.append(
            (
                etree.tostring(el, method="c14n"),
                etree.tostring(props, method="c14n") if props is not None else None,
                image.partname,
                image.blob,
            )
        )
    return "|".join(significant), objects, media, etree.tostring(second._p, method="c14n")


@pytest.mark.parametrize("layout", ["before", "after", "separate"])
@pytest.mark.parametrize("replace", [True, False])
@pytest.mark.parametrize("tracked", [True, False])
def test_edit_leaves_stamp_outside_the_revision(layout, replace, tracked):
    doc = _invoice(layout)
    original, objects, media, neighbor = _native(_saved(doc))
    assert len(objects) == len(media) == 1
    host = _TrackedDocxHost(doc)
    if replace:
        host.replace_text("1A23BC45", find="900", replace="90", tracked=tracked)
    else:
        host.delete_text("1A23BC45", "900", tracked=tracked)
    edited = _saved(doc)
    expected = original.replace("9|0|0|", "9|0|" if replace else "")
    assert _native(edited) == (expected, objects, media, neighbor)
    if tracked:
        for accept in (True, False):
            review = Package(edited)
            assert settle(review, revisions(review), accept)[1] == []
            assert _native(review.to_bytes()) == (
                expected if accept else original,
                objects,
                media,
                neighbor,
            )


def test_cannot_track_text_on_both_sides_of_a_stamp(tmp_path: Path):
    doc = Document()
    run = doc.add_paragraph().add_run("12")
    run.add_picture(_stamp())
    run.add_text("34")
    path = tmp_path / "invoice.docx"
    original = _saved(doc)
    path.write_bytes(original)
    tools = {tool.__name__: tool for tool in build_document_tools(tmp_path)}  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="non-text"):
        tools["ReplaceDocumentText"](path=path.name, find="1234", replace="5678")
    assert path.read_bytes() == original


@pytest.mark.parametrize("tracked", [False, True])
@pytest.mark.parametrize("layout", ["across_runs", "field", "format_revision"])
def test_unsupported_mixed_run_is_unchanged(tmp_path, tracked, layout):
    from docx.oxml import OxmlElement

    doc = Document()
    p = doc.add_paragraph()
    run = p.add_run("90")
    run.add_picture(_stamp())
    if layout == "across_runs":
        p.add_run("0")
        find = "900"
    else:
        find = "90"
        if layout == "field":
            for kind in ("begin", "end"):
                marker = OxmlElement("w:fldChar")
                marker.set(qn("w:fldCharType"), kind)
                run._r.append(marker)
        else:
            revision = OxmlElement("w:rPrChange")
            revision.set(qn("w:id"), "72")
            revision.set(qn("w:author"), "Finance")
            revision.append(OxmlElement("w:rPr"))
            run._r.get_or_add_rPr().append(revision)
    path = tmp_path / "form.docx"
    doc.save(path)
    original = path.read_bytes()
    tools = {t.__name__: t for t in build_document_tools(tmp_path)}  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="non-text"):
        tools["DeleteDocumentText"](path=path.name, text=find, track_changes=tracked)
    assert path.read_bytes() == original


def test_registered_stamp_edit_reopens_after_rejection(tmp_path: Path):
    path = tmp_path / "invoice.docx"
    original = _saved(_invoice("after"))
    path.write_bytes(original)
    tools = {t.__name__: t for t in build_document_tools(tmp_path)}  # type: ignore[attr-defined]
    old, objects, media, neighbor = _native(original)
    receipt = tools["ReplaceDocumentText"](path=path.name, find="900", replace="90")
    assert receipt["receipt"]["collateral"] == []
    assert _native(path.read_bytes()) == (old.replace("9|0|0|", "9|0|"), objects, media, neighbor)
    tools["RejectTrackedChanges"](path=path.name)
    assert _native(path.read_bytes()) == _native(original)
