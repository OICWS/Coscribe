"""Standalone DOCX controls without the writer or python-docx."""

from io import BytesIO
from zipfile import ZipFile

from coscribe_docx import Target, compare


def _document(text: str, *, bold: bool = False, header: str = "Cover") -> bytes:
    data = BytesIO()
    style = "<w:rPr><w:b/></w:rPr>" if bold else ""
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with ZipFile(data, "w") as package:
        package.writestr(
            "word/document.xml",
            f"""<w:document {ns} xmlns:r="{rel}"
                xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">
              <w:body>
                <w:p w14:paraId="00000001"><w:r>{style}<w:t>{text}</w:t></w:r></w:p>
                <w:p><w:r><w:t>Second</w:t></w:r></w:p>
                <w:sectPr><w:headerReference w:type="default" r:id="r1"/></w:sectPr>
              </w:body>
            </w:document>""",
        )
        package.writestr(
            "word/_rels/document.xml.rels",
            f'<Relationships><Relationship Id="r1" Type="{rel}/header" '
            'Target="header1.xml"/></Relationships>',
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
