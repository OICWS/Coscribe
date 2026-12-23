"""Every Word text edit finds its place through one map of the paragraph's characters, leaves
everything beside that place alone, and is refused when the saved paragraph says otherwise."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from lxml import etree

from coscribe.tools.office.docx import DocxToolkit

_FIELD = '<w:r><w:fldChar w:fldCharType="{}"/></w:r>'
_VALUE = (
    _FIELD.format("begin")
    + "<w:r><w:instrText> DOCPROPERTY Title </w:instrText></w:r>"
    + _FIELD.format("separate")
    + "<w:r><w:t>4857</w:t></w:r>"
    + _FIELD.format("end")
)
_SIMPLE = '<w:fldSimple w:instr=" PAGE "><w:r><w:t>4857</w:t></w:r></w:fldSimple>'
_CONTROL = (
    '<w:sdt><w:sdtPr><w:tag w:val="client"/></w:sdtPr>'
    "<w:sdtContent><w:r><w:t>4857</w:t></w:r></w:sdtContent></w:sdt>"
)
_PENDING = '<w:ins w:id="71" w:author="Finance" w:date="2026-01-02T00:00:00Z">{}</w:ins>'
_BOLD = "<w:rPr><w:b/></w:rPr>"

# Each holds "Due 40" once, and an amount the edit must not touch.
CONTENT = {
    "one text": "<w:r><w:t>Due 40, paid 15.</w:t></w:r>",
    "several texts": "<w:r><w:t>Due 4</w:t><w:t>0, pai</w:t><w:t>d 15.</w:t></w:r>",
    "tab": f"<w:r>{_BOLD}<w:t>Due 40</w:t><w:tab/><w:t>Paid 15.</w:t></w:r>",
    "tab before": "<w:r><w:tab/><w:t>Due 40</w:t></w:r><w:r><w:t> Paid 15.</w:t></w:r>",
    "break": "<w:r><w:t>Paid 15.</w:t><w:br/><w:t>Due 40, net</w:t></w:r>",
    "hyphen": "<w:r><w:t>INV</w:t><w:noBreakHyphen/><w:t>15 Due 40, net</w:t></w:r>",
    "picture": "<w:r><w:t>Paid 15. Due 40</w:t><w:pict/><w:t>, net</w:t></w:r>",
    "picture before": "<w:r><w:pict/><w:t>Due 40, paid 15.</w:t></w:r>",
    "symbol": '<w:r><w:t>Due 40</w:t><w:sym w:font="Wingdings" w:char="F0FC"/></w:r>',
    "field after": f"<w:r><w:t>Due 40</w:t></w:r>{_VALUE}<w:r><w:t>, paid 15.</w:t></w:r>",
    "field before": f"{_VALUE}<w:r><w:t>Due 40, paid 15.</w:t></w:r>",
    "simple field": f"<w:r><w:t>Paid 15. Due 40</w:t></w:r>{_SIMPLE}<w:r><w:t>.</w:t></w:r>",
    "content control": f"{_CONTROL}<w:r><w:t>Due 40, paid 15.</w:t></w:r>",
    "link": '<w:hyperlink w:anchor="terms"><w:r><w:t>Due 40, paid 15.</w:t></w:r></w:hyperlink>',
    "smart tag": '<w:smartTag w:element="x"><w:r><w:t>Due 40, paid 15.</w:t></w:r></w:smartTag>',
    "two looks": f"<w:r>{_BOLD}<w:t>Due 4</w:t></w:r><w:r><w:t>0, paid 15.</w:t></w:r>",
    "bookmark": '<w:r><w:t>Due 4</w:t></w:r><w:bookmarkStart w:id="8" w:name="k"/>'
    '<w:r><w:t>0, paid 15.</w:t></w:r><w:bookmarkEnd w:id="8"/>',
    "deleted text": '<w:r><w:t>Due 4</w:t></w:r><w:del w:id="9" w:author="Finance"><w:r>'
    "<w:delText>7</w:delText></w:r></w:del><w:r><w:t>0, paid 15.</w:t></w:r>",
    "pending insertion": "<w:r><w:t>Terms. </w:t></w:r>"
    + _PENDING.format("<w:r><w:t>Due 40, paid 15.</w:t></w:r>"),
}

Edit = Callable[[DocxToolkit], Any]
OPERATIONS: dict[str, tuple[str, Edit]] = {}
for _tracked in (True, False):
    _how = "tracked" if _tracked else "direct"
    OPERATIONS |= {
        f"insert {_how}": (
            "40.75",
            lambda t, k=_tracked: t.insert_docx_text("a.docx", ".75", "Due 40", track_changes=k),
        ),
        f"insert a line {_how}": (
            "40\nEUR\tnet",
            lambda t, k=_tracked: t.insert_docx_text(
                "a.docx", "\r\nEUR\tnet", "Due 40", track_changes=k
            ),
        ),
        f"delete {_how}": (
            "",
            lambda t, k=_tracked: t.delete_docx_text("a.docx", "40", track_changes=k),
        ),
        f"replace {_how}": (
            "3.5",
            lambda t, k=_tracked: t.replace_docx_text(
                "a.docx", "Due 40", "Due 3.5", track_changes=k
            ),
        ),
        f"replace with two lines {_how}": (
            "3\n5",
            lambda t, k=_tracked: t.replace_docx_text("a.docx", "40", "3\n5", track_changes=k),
        ),
    }
OPERATIONS |= {
    "Edit": (
        "3.5",
        lambda t: t.edit_docx_text("a.docx", [{"old_text": "Due 40", "new_text": "Due 3.5"}]),
    ),
    "Edit with two lines": (
        "3\n5",
        lambda t: t.edit_docx_text("a.docx", [{"old_text": "40", "new_text": "3\n5"}]),
    ),
    "MultiEdit": (
        "3.55",
        lambda t: t.edit_docx_text(
            "a.docx",
            [
                {"old_text": "Due 40", "new_text": "Due 3.5"},
                {"old_text": "3.5", "new_text": "3.55"},
            ],
        ),
    ),
}


def _write(root: Path, content: str) -> Path:
    document = Document()
    document.element.body.insert(0, parse_xml(f"<w:p {nsdecls('w')}>{content}</w:p>"))
    document.add_paragraph("Neighbour 15.")
    path = root / "a.docx"
    document.save(str(path))
    return path


def _markup(element: Any) -> bytes:
    return etree.tostring(element, method="c14n", exclusive=True, with_tail=False)


def _content(path: Path) -> list[tuple[str, bytes]]:
    """Each character and object of the first paragraph in the file's own order. Written apart
    from the map under test."""
    paragraph = Document(str(path)).element.body[0]
    shown = {qn("w:tab"): "\t", qn("w:br"): "\n"}
    plumbing = {qn(f"w:{n}") for n in ("p", "r", "rPr", "b", "rStyle", "ins", "sdtContent")}
    wrappers = {qn("w:hyperlink"), qn("w:smartTag")}
    out: list[tuple[str, bytes]] = []
    for element in paragraph.iter():
        if element.tag in plumbing:
            continue
        run = next(element.iterancestors(qn("w:r")), None)
        look = run.find(qn("w:rPr")) if run is not None else None
        style = _markup(look) if look is not None else b""
        if element.tag == qn("w:t"):
            out += [(ch, style) for ch in element.text or ""]
        elif element.tag in shown:
            out.append((shown[element.tag], style))
        elif element.tag in wrappers:
            out.append(("", repr((element.tag, *element.attrib.items())).encode()))
        else:
            out.append(("", _markup(element)))
    return out


def _text(content: list[tuple[str, bytes]]) -> str:
    return "".join(ch for ch, _ in content)


def _expected(before: list[tuple[str, bytes]], new: str) -> tuple[str, list[tuple[str, bytes]]]:
    """The text to expect, and everything but the "40" that must be as it was."""
    letters = [i for i, (ch, _) in enumerate(before) if ch]
    at = _text(before).index("40")
    gone = set(letters[at : at + 2]) if not new.startswith("40") else set()
    text = _text(before).replace("40", new)
    return text, [item for i, item in enumerate(before) if i not in gone]


def _without_new(
    after: list[tuple[str, bytes]], before_text: str, new: str
) -> list[tuple[str, bytes]]:
    added = new.removeprefix("40")
    at = before_text.index("40") + len(new) - len(added)
    letters = [i for i, (ch, _) in enumerate(after) if ch]
    mine = set(letters[at : at + len(added)])
    return [item for i, item in enumerate(after) if i not in mine]


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("content", CONTENT)
def test_an_edit_changes_the_named_text_and_nothing_beside_it(
    tmp_path: Path, content: str, operation: str
) -> None:
    path = _write(tmp_path, CONTENT[content])
    before, original = _content(path), path.read_bytes()
    new, edit = OPERATIONS[operation]
    toolkit = DocxToolkit(tmp_path)

    if content == "pending insertion" and "tracked" in operation and "insert" not in operation:
        with pytest.raises(ValueError, match="existing w:ins"):
            edit(toolkit)
        assert path.read_bytes() == original
        return
    result = edit(toolkit)

    assert result["receipt"]["collateral"] == []
    edited = path.read_bytes()
    text, rest = _expected(before, new)
    if operation.endswith("tracked"):
        toolkit.reject_docx_tracked_changes("a.docx", author="Coscribe")
        assert _content(path) == before
        path.write_bytes(edited)
        toolkit.accept_docx_tracked_changes("a.docx", author="Coscribe")
    after = _content(path)
    assert _text(after) == text
    assert _without_new(after, _text(before), new) == rest


@pytest.mark.parametrize("content", CONTENT)
def test_a_comment_marks_exactly_the_words_it_is_about(tmp_path: Path, content: str) -> None:
    path = _write(tmp_path, CONTENT[content])
    before = _content(path)

    DocxToolkit(tmp_path).edit_docx_review(
        "a.docx", [{"op": "comment", "on": "Due 40", "text": "Approved"}]
    )

    after = _content(path)
    marks = [i for i, (_, what) in enumerate(after) if b"<w:comment" in what[:12]]
    start, end, reference = marks
    assert _text(after[start:end]) == "Due 40"
    assert [item for i, item in enumerate(after) if i not in marks] == before
    assert DocxToolkit(tmp_path).read_docx_review("a.docx")["comments"][0]["anchor"] == "Due 40"


BETWEEN = {
    "tab": "<w:r><w:t>Order</w:t><w:tab/><w:t>received</w:t></w:r>",
    "break": "<w:r><w:t>Order</w:t><w:br/><w:t>received</w:t></w:r>",
    "field": f"<w:r><w:t>Order</w:t></w:r>{_VALUE}<w:r><w:t>received</w:t></w:r>",
    "simple field": f"<w:r><w:t>Order</w:t></w:r>{_SIMPLE}<w:r><w:t>received</w:t></w:r>",
    "content control": f"<w:r><w:t>Order</w:t></w:r>{_CONTROL}<w:r><w:t>received</w:t></w:r>",
}
_ACROSS: dict[str, Edit] = {
    "insert": lambda t: t.insert_docx_text("a.docx", "x", "Orderreceived"),
    "delete": lambda t: t.delete_docx_text("a.docx", "Orderreceived"),
    "replace": lambda t: t.replace_docx_text("a.docx", "Orderreceived", "x"),
    "Edit": lambda t: t.edit_docx_text("a.docx", [{"old_text": "Orderreceived", "new_text": "x"}]),
    "comment": lambda t: t.edit_docx_review(
        "a.docx", [{"op": "comment", "on": "Orderreceived", "text": "x"}]
    ),
}


@pytest.mark.parametrize("operation", _ACROSS)
@pytest.mark.parametrize("between", BETWEEN)
def test_words_that_do_not_stand_together_are_not_found_as_one(
    tmp_path: Path, between: str, operation: str
) -> None:
    """Bug 238."""
    path = _write(tmp_path, BETWEEN[between])
    original = path.read_bytes()

    with pytest.raises(ValueError, match="not found|appear 0 times"):
        _ACROSS[operation](DocxToolkit(tmp_path))

    assert path.read_bytes() == original


@pytest.mark.parametrize("track_changes", [True, False])
@pytest.mark.parametrize("between", ["field", "simple field", "content control"])
def test_the_value_of_a_field_is_not_edited_away(
    tmp_path: Path, between: str, track_changes: bool
) -> None:
    path = _write(tmp_path, BETWEEN[between])
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)

    with pytest.raises(ValueError, match="non-text|does not change"):
        toolkit.delete_docx_text("a.docx", "Order4857received", track_changes=track_changes)
    with pytest.raises(ValueError, match="non-text|does not change"):
        toolkit.edit_docx_text("a.docx", [{"old_text": "Order4857received", "new_text": "x"}])

    assert path.read_bytes() == original


def test_text_beside_a_field_is_edited_with_the_value_in_the_request(tmp_path: Path) -> None:
    path = _write(tmp_path, f"<w:r><w:t>Order </w:t></w:r>{_VALUE}<w:r><w:t> received</w:t></w:r>")
    toolkit = DocxToolkit(tmp_path)

    toolkit.replace_docx_text(
        "a.docx", "Order 4857 received", "Order 4857 confirmed", track_changes=False
    )

    after = _content(path)
    assert _text(after) == "Order 4857 confirmed"
    assert sum(b"fldChar" in what for _, what in after) == 3


@pytest.mark.parametrize("track_changes", [True, False])
@pytest.mark.parametrize("content", ["field after", "simple field", "content control"])
def test_text_inserted_after_a_field_stands_outside_it(
    tmp_path: Path, content: str, track_changes: bool
) -> None:
    path = _write(tmp_path, CONTENT[content])
    toolkit = DocxToolkit(tmp_path)

    toolkit.insert_docx_text("a.docx", " (est.)", "4857", track_changes=track_changes)

    paragraph = Document(str(path)).element.body[0]
    text = next(t for t in paragraph.iter(qn("w:t")) if t.text == " (est.)")
    assert not [a for a in text.iterancestors() if a.tag in (qn("w:sdt"), qn("w:fldSimple"))]
    before = [e.get(qn("w:fldCharType")) for e in text.xpath("preceding::w:fldChar")]
    assert before == (["begin", "separate", "end"] if content == "field after" else [])


def test_a_match_in_a_fields_value_does_not_make_the_text_ambiguous(tmp_path: Path) -> None:
    path = _write(tmp_path, f"<w:r><w:t>Ref 4857 is </w:t></w:r>{_SIMPLE}")

    DocxToolkit(tmp_path).replace_docx_text("a.docx", "4857", "12", track_changes=False)

    assert _text(_content(path)) == "Ref 12 is 4857"


def test_an_insertion_parts_another_pending_one_and_either_can_be_settled(tmp_path: Path) -> None:
    """Bug 351."""
    path = _write(
        tmp_path, _PENDING.format("<w:r><w:t>Release cap: 15 USD; reserve cap: 20 USD.</w:t></w:r>")
    )
    toolkit = DocxToolkit(tmp_path)
    toolkit.insert_docx_text("a.docx", "0", "Release cap: 15", " USD")
    both = path.read_bytes()

    toolkit.edit_docx_review("a.docx", [{"op": "accept", "change": "71"}])
    toolkit.reject_docx_tracked_changes("a.docx")
    assert _text(_content(path)) == "Release cap: 15 USD; reserve cap: 20 USD."

    path.write_bytes(both)
    toolkit.edit_docx_review("a.docx", [{"op": "comment", "on": "reserve cap", "text": "why?"}])
    toolkit.reject_docx_tracked_changes("a.docx", author="Finance")
    assert _text(_content(path)) == "0"


def test_a_line_break_or_tab_that_is_asked_for_replaces_a_space(tmp_path: Path) -> None:
    path = _write(tmp_path, "<w:r><w:t>12 Quay Road, Porto</w:t></w:r>")
    toolkit = DocxToolkit(tmp_path)

    toolkit.replace_docx_text("a.docx", "Road, Porto", "Road,\nPorto", track_changes=False)
    toolkit.edit_docx_text("a.docx", [{"old_text": "12 Quay", "new_text": "12\tQuay"}])

    assert _text(_content(path)) == "12\tQuay Road,\nPorto"


def test_quotes_the_request_does_not_change_stay_as_they_are(tmp_path: Path) -> None:
    path = _write(tmp_path, "<w:r><w:t>It’s due “today”</w:t></w:r>")

    DocxToolkit(tmp_path).replace_docx_text(
        "a.docx", 'It\'s due "today"', 'It\'s paid "today"', track_changes=False
    )

    assert _text(_content(path)) == "It’s paid “today”"


def _drop(name: str) -> Callable[[Any], None]:
    def damage(paragraph: Any) -> None:
        element = next(paragraph.iter(qn(name)))
        element.getparent().remove(element)

    return damage


def _retext(old: str, new: str) -> Callable[[Any], None]:
    def damage(paragraph: Any) -> None:
        text = next(t for t in paragraph.iter(qn("w:t"), qn("w:delText")) if old in t.text)
        text.text = text.text.replace(old, new)

    return damage


def _drop_bookmark(paragraph: Any) -> None:
    _drop("w:bookmarkStart")(paragraph)
    _drop("w:bookmarkEnd")(paragraph)


def _unbold(paragraph: Any) -> None:
    bold = next(paragraph.iter(qn("w:b")))
    bold.getparent().remove(bold)


def _move_tab(paragraph: Any) -> None:
    tab = next(paragraph.iter(qn("w:tab")))
    tab.getparent().addnext(parse_xml(f"<w:r {nsdecls('w')}><w:t/></w:r>"))
    tab.getparent().getnext().append(tab)


def _retarget(paragraph: Any) -> None:
    next(paragraph.iter(qn("w:hyperlink"))).set(qn("w:anchor"), "other")


_WHOLE = (
    f"<w:r>{_BOLD}<w:t>Due 40 </w:t><w:pict/><w:tab/><w:t>EUR</w:t><w:br/><w:t>net</w:t></w:r>"
    f'<w:bookmarkStart w:id="8" w:name="k"/><w:bookmarkEnd w:id="8"/>{_VALUE}'
    '<w:hyperlink w:anchor="terms"><w:r><w:t>terms</w:t></w:r></w:hyperlink>'
)
DAMAGE = {
    "tab lost": _drop("w:tab"),
    "break lost": _drop("w:br"),
    "picture lost": _drop("w:pict"),
    "field instruction lost": _drop("w:instrText"),
    "field mark lost": _drop("w:fldChar"),
    "bookmark lost": _drop_bookmark,
    "other text changed": _retext("terms", "term"),
    "text doubled": _retext("net", "netnet"),
    "formatting lost": _unbold,
    "tab moved": _move_tab,
    "link target changed": _retarget,
}
_DAMAGED = {
    name: OPERATIONS[name]
    for name in ("insert tracked", "insert direct", "delete tracked", "replace direct", "Edit")
}


@pytest.mark.parametrize("operation", _DAMAGED)
@pytest.mark.parametrize("damage", DAMAGE)
def test_damage_inside_the_named_paragraph_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str, operation: str
) -> None:
    path = _write(tmp_path, _WHOLE)
    original = path.read_bytes()
    save = DocxToolkit._save_edit

    def damaged(self: DocxToolkit, edit: Any) -> dict[str, object]:
        DAMAGE[damage](edit.document.element.body[0])
        return save(self, edit)

    monkeypatch.setattr(DocxToolkit, "_save_edit", damaged)

    with pytest.raises(ValueError, match="Word save refused in paragraph 1"):
        OPERATIONS[operation][1](DocxToolkit(tmp_path))

    assert path.read_bytes() == original


def test_a_tracked_deletion_that_loses_its_text_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, _WHOLE)
    original = path.read_bytes()
    save = DocxToolkit._save_edit

    def damaged(self: DocxToolkit, edit: Any) -> dict[str, object]:
        _retext("40", "4")(edit.document.element.body[0])
        return save(self, edit)

    monkeypatch.setattr(DocxToolkit, "_save_edit", damaged)

    with pytest.raises(ValueError, match="does not bring the original back"):
        DocxToolkit(tmp_path).delete_docx_text("a.docx", "40")

    assert path.read_bytes() == original


def _two_tables(root: Path, cells: tuple[str, str]) -> Path:
    document = Document()
    for texts in (cells, ("Invoice", "1050")):
        table = document.add_table(rows=1, cols=2)
        for cell, text in zip(table.rows[0].cells, texts, strict=True):
            cell.text = text
        document.add_paragraph()
    path = root / "a.docx"
    document.save(str(path))
    return path


def test_tables_are_joined_by_the_text_of_one_cell(tmp_path: Path) -> None:
    """Bug 326."""
    path = _two_tables(tmp_path, ("North", "East"))
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)

    with pytest.raises(ValueError, match="no table holds"):
        toolkit.edit_docx_structure("a.docx", [{"op": "join_tables", "table": "NorthEast"}])
    assert path.read_bytes() == original

    toolkit.edit_docx_structure("a.docx", [{"op": "join_tables", "table": "North"}])
    assert len(Document(str(path)).tables) == 1
