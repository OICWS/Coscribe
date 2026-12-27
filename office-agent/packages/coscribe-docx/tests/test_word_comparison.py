"""Standalone DOCX controls without the writer or python-docx."""

from io import BytesIO
from zipfile import ZipFile

import pytest
from coscribe_docx import Target, compare


def _document(
    text: str, *, bold: bool = False, bold_tail: str | None = None, header: str = "Cover"
) -> bytes:
    style = "<w:rPr><w:b/></w:rPr>" if bold else ""
    runs = f"<w:r>{style}<w:t>{text}</w:t></w:r>"
    if bold_tail is not None:
        runs += f"<w:r><w:rPr><w:b/></w:rPr><w:t>{bold_tail}</w:t></w:r>"
    return _package(runs, header=header)


def _package(runs: str, *, header: str = "Cover") -> bytes:
    data = BytesIO()
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with ZipFile(data, "w") as package:
        package.writestr(
            "word/document.xml",
            f"""<w:document {ns} xmlns:r="{rel}"
                xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">
              <w:body>
                <w:p w14:paraId="00000001">{runs}</w:p>
                <w:p><w:r><w:t>Second</w:t></w:r></w:p>
                <w:sectPr><w:headerReference w:type="default" r:id="r1"/></w:sectPr>
              </w:body>
            </w:document>""",
        )
        package.writestr(
            "word/_rels/document.xml.rels",
            f'<Relationships><Relationship Id="r1" Type="{rel}/header" '
            'Target="header1.xml"/>'
            f'<Relationship Id="r2" Type="{rel}/hyperlink" TargetMode="External" '
            'Target="https://example.org/report"/></Relationships>',
        )
        package.writestr("word/header1.xml", f"<w:hdr {ns}><w:p>{header}</w:p></w:hdr>")
    return data.getvalue()


def test_text_scope_preserves_run_formatting_and_related_parts() -> None:
    report = compare(
        _document("Draft"),
        _document("Final", bold=True, header="Other"),
        [Target(paragraph_id="00000001")],
    )
    assert report.requested == ["paragraph 1 text"]
    assert report.collateral == ["header section 1 default", "paragraph 1"]
    assert report.unverified == report.allowed == []


def test_text_edit_cannot_hide_a_character_losing_bold() -> None:
    original = _document("a", bold_tail="bc")
    target = Target(anchor="abc")
    report = compare(original, _document("ab", bold_tail="c!"), [target])
    assert report.requested == ["paragraph 1 text"]
    assert report.collateral == ["paragraph 1"]

    # Inserting text can shift the run boundary without restyling any original text.
    clean = compare(original, _document("a?", bold_tail="bc!"), [target])
    assert clean.requested == ["paragraph 1 text"]
    assert clean.collateral == clean.unverified == []


def _run(text: str) -> str:
    return f"<w:r><w:t>{text}</w:t></w:r>"


@pytest.mark.parametrize(
    "wrapper",
    [
        '<w:hyperlink r:id="r2">{}</w:hyperlink>',
        '<w:fldSimple w:instr="AUTHOR">{}</w:fldSimple>',
        '<w:r><w:fldChar w:fldCharType="begin"/><w:instrText>AUTHOR</w:instrText>'
        '<w:fldChar w:fldCharType="separate"/></w:r>{}'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>',
        "<w:sdt><w:sdtContent>{}</w:sdtContent></w:sdt>",
        '<w:smartTag w:uri="urn:test" w:element="item">{}</w:smartTag>',
        '<w:ins w:id="1" w:author="A">{}</w:ins>',
        '<w:del w:id="2" w:author="A">{}</w:del>',
    ],
)
def test_text_edit_cannot_hide_leaving_a_wrapper(wrapper: str) -> None:
    original = _package(_run("a") + wrapper.format(_run("bc")))
    candidate = _package(_run("ab") + wrapper.format(_run("c!")))
    report = compare(original, candidate, [Target(anchor="abc")])
    assert report.requested == ["paragraph 1 text"]
    assert report.collateral == ["paragraph 1"]
    assert report.unverified == []


def test_adjacent_links_keep_their_anchors_inside_a_content_control() -> None:
    def linked(first: str, second: str) -> bytes:
        return _package(
            "<w:sdt><w:sdtContent>"
            f'<w:hyperlink w:anchor="first">{_run(first)}</w:hyperlink>'
            f'<w:hyperlink w:anchor="second">{_run(second)}</w:hyperlink>'
            "</w:sdtContent></w:sdt>"
        )

    original = linked("a", "bc")
    target = Target(anchor="abc")
    assert compare(original, linked("ab", "c!"), [target]).collateral == ["paragraph 1"]
    clean = compare(original, linked("a?", "bc!"), [target])
    assert clean.collateral == clean.unverified == []


def test_unknown_wrapper_keeps_unverified_and_known_damage_together() -> None:
    wrapper = "<w:customXml>{}</w:customXml>"
    original = _package(wrapper.format(_run("Draft")))
    candidate = _package(wrapper.format(_run("Final")), header="Other")
    report = compare(original, candidate, [Target(anchor="Draft")])
    assert report.requested == ["paragraph 1 text"]
    assert report.unverified == ["Unverified run formatting in paragraph 1"]
    assert report.collateral == ["header section 1 default"]


def test_repeated_characters_can_stay_in_their_original_runs() -> None:
    report = compare(
        _document("a", bold_tail="a"),
        _document("aa", bold_tail="a!"),
        [Target(anchor="aa")],
    )
    assert report.requested == ["paragraph 1 text"]
    assert report.collateral == report.unverified == []


def test_large_mixed_edit_reports_uncertainty_alongside_known_damage() -> None:
    original = _document("a" * 1000, bold_tail="bc")
    candidate = _document("x" * 1000, bold_tail="c!", header="Changed")
    report = compare(original, candidate, [Target(paragraph_id="00000001")])
    assert report.requested == ["paragraph 1 text"]
    assert report.collateral == ["header section 1 default"]
    assert report.unverified == ["Unverified run formatting in paragraph 1"]


def test_ambiguous_anchor_keeps_independent_changes_visible() -> None:
    report = compare(_document("Second"), _document("Replaced"), [Target(anchor="Second")])
    assert report.requested == []
    assert report.unverified == ["Missing or ambiguous paragraph at target 1"]
    assert report.collateral == ["paragraph 1"]


def test_original_anchor_and_unchanged_target() -> None:
    report = compare(
        _document("Draft"),
        _document("Final"),
        [Target(anchor="Draft"), Target(anchor="Second")],
    )
    assert report.requested == ["paragraph 1 text"]
    assert report.unchanged == ["paragraph 2 text"]
    assert report.collateral == report.unverified == []


_SEPARATED = {"\t": "<w:tab/>", "\n": "<w:br/>", "\u2011": "<w:noBreakHyphen/>"}


@pytest.mark.parametrize("separator", _SEPARATED)
def test_an_anchor_has_the_tab_or_break_between_the_words(separator: str) -> None:
    def runs(city: str) -> str:
        return f"<w:r><w:t>New</w:t>{_SEPARATED[separator]}<w:t>{city}</w:t></w:r>"

    original, saved = _package(runs("York")), _package(runs("Jersey"))

    exact = compare(original, saved, [Target(anchor=f"New{separator}York")])
    assert (exact.requested, exact.collateral, exact.unverified) == (["paragraph 1 text"], [], [])

    joined = compare(original, saved, [Target(anchor="NewYork")])
    assert joined.requested == []
    assert joined.collateral == ["paragraph 1"]
    assert joined.unverified == ["Missing or ambiguous paragraph at target 1"]


@pytest.mark.parametrize("between", ["<w:tab/>", "<w:br/>", "<w:drawing/>"])
def test_text_cannot_pass_a_tab_or_a_picture_unnoticed(between: str) -> None:
    def runs(left: str, right: str) -> str:
        return f"<w:r><w:t>{left}</w:t>{between}<w:t>{right}</w:t></w:r>"

    target = Target(paragraph_id="00000001")
    moved = compare(_package(runs("Paid", "40 due")), _package(runs("Paid 40", " due")), [target])
    assert moved.collateral == ["paragraph 1"]
    changed = compare(_package(runs("Paid", "40 due")), _package(runs("Paid", "50 due")), [target])
    assert changed.collateral == []
