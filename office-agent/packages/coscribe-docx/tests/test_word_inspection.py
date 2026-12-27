"""A Word inspection uses the same places and identities as a subsequent verification."""

from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest
from coscribe_docx import (
    MAX_PARAGRAPHS,
    ParagraphLocation,
    Target,
    compare,
    inspect_document,
    snapshot,
)
from coscribe_docx.package import LINKS, W14_NS, W_NS

_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_TREE = """<w:tbl><w:tblPr/><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>
<w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge w:val="restart"/></w:tcPr>
<w:p><w:r><w:t>First</w:t></w:r></w:p></w:tc>
<w:tc><w:p><w:r><w:t>Third</w:t></w:r></w:p></w:tc></w:tr>
<w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge/></w:tcPr><w:p/></w:tc>
<w:tc><w:p/><w:tbl><w:tblPr/><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:tc>
<w:p><w:r><w:t>Inner</w:t></w:r></w:p></w:tc></w:tr></w:tbl><w:p/></w:tc></w:tr></w:tbl>"""


def _word(body: str, *, settings: str = "", main: str = "document.xml") -> bytes:
    data = BytesIO()
    with ZipFile(data, "w") as z:
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            'relationships+xml"/>'
            f'<Override PartName="/word/{main}" ContentType="{_TYPE}.document.main+xml"/>'
            f'<Override PartName="/word/options.xml" ContentType="{_TYPE}.settings+xml"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{_REL}"><Relationship Id="r1" Type="{LINKS}/officeDocument" '
            f'Target="word/{main}"/></Relationships>',
        )
        z.writestr(
            f"word/{main}",
            f'<w:document xmlns:w="{W_NS}" xmlns:w14="{W14_NS}" '
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            f'mc:Ignorable="w14"><w:body>{body}<w:sectPr/></w:body></w:document>',
        )
        z.writestr(
            f"word/_rels/{main}.rels",
            f'<Relationships xmlns="{_REL}"><!--settings-->'
            f'<Relationship Id="r2" Type="{LINKS}/settings" '
            'Target="options.xml"/></Relationships>',
        )
        z.writestr("word/options.xml", f'<w:settings xmlns:w="{W_NS}">{settings}</w:settings>')
    return data.getvalue()


def _p(text: str, identity: str = "") -> str:
    attr = f' w14:paraId="{identity}"' if identity else ""
    return f'<w:p{attr}><w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def test_native_indexes_survive_paging_and_merged_cells() -> None:
    text = _p(" 词</w:t><w:tab/><w:t>A</w:t><w:br/><w:t>B", "00000003")
    data = _word(text + _TREE + _p("End"))
    first = inspect_document(data, limit=3)
    assert first.revision == sha256(data).hexdigest()
    assert first.reason is None
    assert first.paragraphs == (
        ParagraphLocation(1, "paragraph 1", "00000003", " 词\tA\nB", None),
        ParagraphLocation(2, "table 1, row 1, column 1, paragraph 1", None, "First", None),
        ParagraphLocation(3, "table 1, row 1, column 3, paragraph 1", None, "Third", None),
    )
    assert first.next_offset == 3
    more = inspect_document(data, offset=3)
    assert more.revision == first.revision and more.next_offset is None
    assert [(p.paragraph, p.text) for p in more.paragraphs] == [
        (5, ""),
        (6, "Inner"),
        (7, ""),
        (8, "End"),
    ]
    assert more.paragraphs[1].place == (
        "table 1, row 2, column 3, table 1, row 1, column 1, paragraph 1"
    )
    assert more.paragraphs[2].place.endswith("paragraph 2")
    assert more.paragraphs[-1].place == "paragraph 2"
    assert inspect_document(data, offset=7).paragraphs == ()
    candidate = _word(text + _TREE.replace("Inner", "New") + _p("Collateral"))
    report = compare(data, candidate, [Target(anchor=more.paragraphs[1].text)])
    assert report.requested == ["paragraph 6 text"]
    assert report.collateral == ["paragraph 8"]


@pytest.mark.parametrize(
    ("markup", "separator", "other"),
    [
        ('<w:br w:type="page"/>', "\n", ""),
        ('<w:br w:type="column"/>', "\n", ""),
        ("<w:softHyphen/>", "", "\u00ad"),
        ("<w:noBreakHyphen/>", "\u2011", "-"),
        ("<w:cr/>", "\n", ""),
        ("<w:tab/>", "\t", " "),
    ],
)
def test_an_inspected_anchor_selects_the_same_paragraph_in_comparison(
    markup: str, separator: str, other: str
) -> None:
    source = _word(_p(f"A</w:t>{markup}<w:t>B") + _p(f"A{other}B"))
    copy = _word(_p(f"A</w:t>{markup}<w:t>C") + _p(f"A{other}B"))
    first, distractor = inspect_document(source).paragraphs
    report = compare(source, copy, [Target(anchor=first.text)])
    assert report.requested == ["paragraph 1 text"]
    assert report.collateral == report.unverified == report.unchanged == []
    assert first.text == f"A{separator}B" and distractor.text == f"A{other}B"


def test_a_discretionary_hyphen_cannot_disambiguate_otherwise_identical_text() -> None:
    source = _word(_p("A</w:t><w:softHyphen/><w:t>B") + _p("AB"))
    first, second = inspect_document(source).paragraphs
    assert first.text == second.text == "AB"
    result = compare(source, source, [Target(anchor=first.text)])
    assert result.unverified == ["Missing or ambiguous paragraph at target 1"]


@pytest.mark.parametrize("decoy", [False, True])
def test_comparison_follows_the_same_main_relationship_as_inspection(decoy: bool) -> None:
    def file(first: str, second: str) -> bytes:
        data = BytesIO(_word(_p(first, "00000001") + _p(second), main="chapter.xml"))
        if decoy:
            with ZipFile(data, "a") as package:
                package.writestr(
                    "word/document.xml",
                    package.read("word/chapter.xml").replace(first.encode(), b"Decoy"),
                )
        return data.getvalue()

    source = file("First", "Second")
    edited = file("Changed", "Second")
    first = inspect_document(source).paragraphs[0]
    assert first.text == "First" and first.reason is None
    for target in (Target(anchor=first.text), Target(paragraph_id=first.paragraph_id)):
        report = compare(source, edited, [target])
        assert report.requested == ["paragraph 1 text"]
        assert report.collateral == report.unverified == []
    assert snapshot(source) == snapshot(source, "word/chapter.xml")
    result = compare(source, file("Changed", "Other"), [Target(anchor=first.text)])
    assert "paragraph 2" in result.collateral


def test_a_redirected_main_part_cannot_inherit_the_inspected_scope() -> None:
    source = _word(_p("Original"))
    changed = _word(_p("Replacement"), main="chapter.xml")
    target = Target(anchor=inspect_document(source).paragraphs[0].text)
    with pytest.raises(ValueError, match="document relationship"):
        compare(source, changed, [target])


@pytest.mark.parametrize("second", ["0000000A", "0000000a"])
def test_hex_ids_must_be_unique_in_both_files(second: str) -> None:
    target = Target(paragraph_id="0000000A")
    original = _word(_p("First", "0000000A") + _p("Second", "0000000B"))
    duplicate = _word(_p("New", "0000000A") + _p("Second", second))
    assert compare(original, duplicate, [target]).unverified
    assert compare(duplicate, duplicate, [target]).unverified


def test_never_return_partial_anchors_or_an_unbounded_page() -> None:
    data = _word(_p("x") * (MAX_PARAGRAPHS + 1))
    assert len(inspect_document(data).paragraphs) == MAX_PARAGRAPHS
    assert inspect_document(data).next_offset == MAX_PARAGRAPHS
    data = _word(_p("x" * 32_000) + _p("a") + _p("y" * 32_001) + _p("b"))
    assert inspect_document(data).next_offset == 1
    page = inspect_document(data, offset=1)
    assert [p.text for p in page.paragraphs] == ["a", None, "b"]
    assert "partial" in str(page.paragraphs[1].reason)
    assert page.next_offset is None
    for limit in (True, 0, -1, MAX_PARAGRAPHS + 1):
        with pytest.raises(ValueError, match="limit"):
            inspect_document(data, limit=limit)
    with pytest.raises(ValueError, match="offset"):
        inspect_document(data, offset=-1)


def test_revision_covers_other_parts_and_inspection_names_read_only_content() -> None:
    body = _p("same", "0000000a") + _p("same", "0000000A") + _p("invalid", "a")
    body += f"<w:sdt><w:sdtContent>{_p('controlled')}</w:sdtContent></w:sdt>"
    page = inspect_document(_word(body, main="chapter.xml"))
    assert [p.paragraph for p in page.paragraphs] == [1, 2, 3, 4]
    assert all("Ambiguous" in str(p.reason) for p in page.paragraphs[:2])
    assert page.paragraphs[2].paragraph_id is None and "Invalid" in str(page.paragraphs[2].reason)
    assert "control" in str(page.paragraphs[3].reason)
    protected = '<w:documentProtection w:enforcement="1" w:edit="readOnly"/>'
    other = inspect_document(_word(body, settings=protected, main="chapter.xml"))
    assert other.revision != page.revision and "protected" in str(other.reason)
    assert inspect_document(_word(body, settings='<w:trackRevisions w:val="0"/>')).reason is None
    assert "tracked" in str(inspect_document(_word(body, settings="<w:trackRevisions/>")).reason)


def test_refuse_unreadable_and_ambiguous_packages() -> None:
    with pytest.raises(ValueError, match="Word package"):
        inspect_document(b"not a zip")
    data = BytesIO(_word("<w:p/>"))
    with ZipFile(data, "a") as z:
        z.writestr("WORD/document.xml", b"other")
    with pytest.raises(ValueError, match="Duplicate"):
        inspect_document(data.getvalue())


@pytest.mark.parametrize(
    ("part", "old", "new", "reason"),
    [
        ("[Content_Types].xml", "document.main+xml", "template.main+xml", "content type"),
        (
            "_rels/.rels",
            'Target="word/document.xml"',
            'TargetMode="External" Target="word/document.xml"',
            "document relationship",
        ),
        (
            "_rels/.rels",
            "</Relationships>",
            f'<Relationship Id="r3" Type="{LINKS}/officeDocument" TargetMode="External" '
            'Target="another.docx"/></Relationships>',
            "document relationship",
        ),
        (
            "word/_rels/document.xml.rels",
            'Target="options.xml"',
            'TargetMode="External" Target="options.xml"',
            "settings relationship",
        ),
    ],
)
def test_no_edit_anchor_for_a_mismatched_type_or_ambiguous_link(
    part: str, old: str, new: str, reason: str
) -> None:
    changed = BytesIO()
    with ZipFile(BytesIO(_word(_p("Hello")))) as original, ZipFile(changed, "w") as wrong:
        for name in original.namelist():
            data = original.read(name)
            wrong.writestr(name, data.replace(old.encode(), new.encode()) if part == name else data)
    with pytest.raises(ValueError, match=reason):
        inspect_document(changed.getvalue())


def test_inspecting_one_page_does_not_expand_the_entire_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from coscribe_docx import inspection

    row = f"<w:tr><w:tc>{_p('cell')}</w:tc></w:tr>"
    data = _word(f"<w:tbl>{row * 500}</w:tbl>")
    read = inspection.anchor_parts
    seen = []

    def count(element):
        seen.append(element)
        return read(element)

    monkeypatch.setattr(inspection, "anchor_parts", count)
    page = inspect_document(data, offset=450, limit=2)
    assert [p.paragraph for p in page.paragraphs] == [451, 452]
    assert page.next_offset == 452
    assert len(seen) == 3
