"""What has no Word field of its own is still compared, by content and not by how it was written."""

from __future__ import annotations

from io import BytesIO
from zipfile import ZipFile

import pytest
from coscribe_docx import compare

_NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"'
)
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RELS = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
_BODY = "<w:p><w:r><w:t>Text</w:t></w:r></w:p>"


def _document(body: str = _BODY, settings: str = "", root: str = "", **parts: str) -> bytes:
    files = {
        "_rels/.rels": f'{_RELS}<Relationship Id="r1" Type="{_REL}/officeDocument" '
        'Target="word/document.xml"/></Relationships>',
        "word/document.xml": f"<w:document {_NS} {root}><w:body>{body}</w:body></w:document>",
        "word/_rels/document.xml.rels": f'{_RELS}<Relationship Id="r1" Type="{_REL}/settings" '
        'Target="settings.xml"/></Relationships>',
        "word/settings.xml": f"<w:settings {_NS}>{settings}</w:settings>",
        **{name.replace("__", "/").replace("_dot_", "."): text for name, text in parts.items()},
    }
    out = BytesIO()
    with ZipFile(out, "w") as package:
        for name, text in files.items():
            package.writestr(name, text)
    return out.getvalue()


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("<w:trackRevisions/>", '<w:trackRevisions w:val="true"/>'),
        ('<w:rsids><w:rsid w:val="00A1"/></w:rsids>', ""),
        ("", '<w:proofState w:spelling="clean"/>'),
    ],
)
def test_other_ways_to_write_the_same_settings_are_not_changes(before: str, after: str) -> None:
    report = compare(_document(settings=before), _document(settings=after))
    assert report.collateral == report.unverified == []


def test_a_setting_is_reported_by_its_name() -> None:
    report = compare(_document(settings='<w:zoom w:percent="90"/>'), _document(settings=""))
    assert report.collateral == ["setting zoom"]


def test_a_bookmark_cut_in_two_is_reported() -> None:
    start = '<w:bookmarkStart w:id="4" w:name="scope"/>'
    end = '<w:bookmarkEnd w:id="4"/>'
    whole = f"<w:p>{start}</w:p>{_BODY}<w:p>{end}</w:p>"
    cut = f"<w:p>{start}</w:p>{_BODY}<w:p/>"
    assert "split bookmark scope" in compare(_document(whole), _document(cut)).collateral
    # Taking away what was broken before is not a new break.
    assert not any("split" in key for key in compare(_document(cut), _document()).collateral)
    assert compare(_document(cut), _document(cut)).collateral == []


def test_a_lost_mark_that_lets_word_open_the_file_is_reported() -> None:
    body = '<w:p w14:paraId="00000001"><w:r><w:t>Text</w:t></w:r></w:p>'
    marked = _document(body, root='mc:Ignorable="w14"')
    assert compare(marked, _document(body)).collateral == ["markup word/document.xml"]
    assert compare(_document(body), marked).collateral == []


def test_a_part_nothing_links_to_is_told_apart_from_a_linked_one() -> None:
    notes = {"word__notes_dot_xml": "<notes/>"}
    assert compare(_document(**notes), _document()).collateral == ["unlinked part word/notes.xml"]
    changed = {"word__notes_dot_xml": "<notes>x</notes>"}
    assert compare(_document(**notes), _document(**changed)).collateral == ["word/notes.xml"]


def test_what_only_a_leftover_part_links_to_is_left_over_too() -> None:
    parts = {
        "customXml/item9.xml": "<data/>",
        "customXml/_rels/item9.xml.rels": f'{_RELS}<Relationship Id="r1" '
        f'Type="{_REL}/customXmlProps" Target="itemProps9.xml"/></Relationships>',
        "customXml/itemProps9.xml": "<props/>",
    }
    assert sorted(compare(_document(**parts), _document()).collateral) == sorted(
        f"unlinked part {name}" for name in parts
    )
    parts["word/_rels/document.xml.rels"] = (
        f'{_RELS}<Relationship Id="r1" Type="{_REL}/settings" Target="settings.xml"/>'
        f'<Relationship Id="r2" Type="{_REL}/customXml" Target="/customXml/item9.xml"/>'
        "</Relationships>"
    )
    lost = compare(_document(**parts), _document()).collateral
    assert "customXml/itemProps9.xml" in lost and not any("unlinked" in key for key in lost)


def test_a_part_that_changes_its_type_is_reported() -> None:
    def typed(kind: str) -> bytes:
        types = "http://schemas.openxmlformats.org/package/2006/content-types"
        return _document(
            **{
                "[Content_Types]_dot_xml": f'<Types xmlns="{types}">'
                f'<Override PartName="/word/settings.xml" ContentType="{kind}"/></Types>'
            }
        )

    report = compare(typed("application/a"), typed("application/b"))
    assert report.collateral == ["content type word/settings.xml"]
