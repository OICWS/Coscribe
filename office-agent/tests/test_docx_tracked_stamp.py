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
from coscribe.tools.office.docx._tracked import other_changes, revisions, settle
from coscribe.tools.office.docx._xml import _TrackedDocxHost

from .test_docx_review_tool import _change, _file, _mark, _p, _r, _row, _table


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


def _drawn_twice(first: str, second: str) -> str:
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    wps = 'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
    return _p(
        f'<w:r><mc:AlternateContent {mc} {wps}><mc:Choice Requires="wps"><w:drawing>'
        f"<wps:txbx><w:txbxContent>{first}</w:txbxContent></wps:txbx></w:drawing></mc:Choice>"
        f"<mc:Fallback><w:pict><w:txbxContent>{second}</w:txbxContent></w:pict></mc:Fallback>"
        "</mc:AlternateContent></w:r>"
    )


def _format_change(name: str, author: str) -> str:
    inner = name.removesuffix("Change")
    return f'<w:{name} w:id="8" w:author="{author}"><w:{inner}/></w:{name}>'


def test_a_change_only_in_the_older_drawing_is_named(tmp_path: Path) -> None:
    look = f"<w:rPr>{_format_change('rPrChange', 'Ana')}</w:rPr>"
    plain = "<w:r><w:t>Box</w:t></w:r>"
    second = _p(plain.replace("<w:r>", f"<w:r>{look}") + _change("insert", "new", 6))
    package = Package(_file(tmp_path / "r.docx", _drawn_twice(_p(plain), second)).read_bytes())
    assert other_changes(package) == {("", "formatting"): 1}
    found = revisions(package)
    assert [(r.id, r.original) for r in found] == [("6", None)]
    assert settle(package, found, accept=False) == (1, [])


def test_a_change_settled_in_one_of_two_drawings_is_not_done(tmp_path: Path) -> None:
    ended = _p(_r("A"), f"<w:rPr>{_mark('insert')}</w:rPr>")
    first = ended + _p(_r("B"))
    second = ended.replace('w:id="5"', 'w:id="7"') + _p(_r("B"), '<w:jc w:val="center"/>')
    path = _file(tmp_path / "r.docx", _drawn_twice(first, second))
    package = Package(path.read_bytes())
    found = revisions(package)
    assert [r.id for r in found] == ["5", "5"]
    count, left = settle(package, found, accept=False)
    assert count == 0 and [why for _, why in left] == ["the next paragraph has another format"]


_FORMATTED_RUN = f"<w:r><w:rPr>{_format_change('rPrChange', 'Ben')}</w:rPr><w:t>Pier</w:t></w:r>"
_MOVED_RUN = f'<w:moveFrom w:id="8" w:author="Ben">{_r("Pier")}</w:moveFrom>'
_BEN = {
    "tcPrChange": _p(_r("Pier")),
    "pPrChange": _p(_r("Pier"), _format_change("pPrChange", "Ben")),
    "rPrChange": _p(_FORMATTED_RUN),
    "moveFrom": _p(_MOVED_RUN),
}


@pytest.mark.parametrize("author", ["Ana", ""])
@pytest.mark.parametrize(
    ("of", "inside"),
    [
        *(("row", kind) for kind in _BEN),
        ("text", "rPrChange"),
        ("text", "moveFrom"),
        ("end", "pPrChange"),
    ],
)
def test_removing_a_change_keeps_what_someone_else_marked_in_it(
    tmp_path: Path, of: str, author: str, inside: str
) -> None:
    cell = _format_change("tcPrChange", "Ben") if inside == "tcPrChange" else ""
    if of == "row":
        row = (
            f"<w:tr><w:trPr>{_mark('delete')}</w:trPr><w:tc><w:tcPr>{cell}</w:tcPr>"
            f"{_BEN[inside]}</w:tc></w:tr>"
        )
        body = _table(row, _row("Dock"))
    elif of == "text":
        held = _FORMATTED_RUN if inside == "rPrChange" else _MOVED_RUN
        held = held.replace("<w:t", "<w:delText").replace("</w:t>", "</w:delText>")
        body = _p(f'<w:del w:id="5" w:author="Ana">{held}</w:del>')
    else:
        body = _p("", f"<w:rPr>{_mark('delete')}</w:rPr>{_format_change('pPrChange', 'Ben')}")
    path = _file(tmp_path / "r.docx", body + _p(_r("Last")))
    tools = {t.__name__: t for t in build_document_tools(tmp_path)}
    result = tools["AcceptTrackedChanges"](path="r.docx", author=author)
    saved = Package(path.read_bytes())
    # Everyone's changes were accepted, so formatting goes with what it stands on.
    gone = not author and inside != "moveFrom"
    assert result["accepted"] == gone
    assert sum(other_changes(saved).values()) == (not gone)
    assert ("not_settled" in result) == (not gone)
