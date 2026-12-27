"""A DOCX writer must prove which original text was changed and what survived the save."""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_docx import (
    EditRefused,
    ParagraphReplacement,
    StaleRevision,
    Target,
    compare,
    edit_copy,
    edit_document,
    editing,
    file_edit,
    inspect_document,
    inspect_file,
)
from coscribe_docx.package import Package, W
from test_word_inspection import _TREE, _p, _word


def _revision(data: bytes) -> str:
    return sha256(data).hexdigest()


def _parts(data: bytes) -> dict[str, bytes]:
    with ZipFile(BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _edit(data: bytes, *edits: ParagraphReplacement) -> bytes:
    return edit_document(data, _revision(data), edits).data


def test_only_the_addressed_repetition_and_nested_cell_change(tmp_path: Path) -> None:
    source, output = tmp_path / "source.docx", tmp_path / "copy.docx"
    data = _word(_p("Draft") + _TREE + _p("Draft"), main="chapter.xml")
    original = BytesIO(data)
    with ZipFile(original, "a") as arch:
        arch.writestr("customXml/item8.xml", b"<untouched/>")
    data = original.getvalue()
    source.write_bytes(data)
    page = inspect_file(source)
    assert page == inspect_document(data)
    ops = [
        ParagraphReplacement(8, "Draft", "Final"),
        ParagraphReplacement(6, "Inner", "R&D <2026>"),
    ]
    result = edit_copy(source, output, page.revision, ops)
    assert output.read_bytes() == result.data
    assert result == edit_document(data, page.revision, ops)
    assert result.revision == _revision(result.data)
    assert result.changed_members == ("word/chapter.xml",)
    assert result.receipt == {
        "requested": ["paragraph 6", "paragraph 8"],
        "allowed_consequences": [],
        "collateral": [],
    }
    before, after = _parts(data), _parts(result.data)
    assert before.keys() == after.keys()
    assert [name for name in before if before[name] != after[name]] == ["word/chapter.xml"]
    values = {p.paragraph: p.text for p in inspect_document(result.data).paragraphs}
    assert values[1] == "Draft" and values[6] == "R&D <2026>" and values[8] == "Final"
    assert source.read_bytes() == data
    assert _revision(source.read_bytes()) == page.revision


def test_mixed_runs_keep_the_format_of_unchanged_chinese_words() -> None:
    body = (
        '<w:p w14:paraId="0000ABCD"><w:r><w:rPr><w:b/></w:rPr><w:t>营收</w:t></w:r>'
        "<w:r><w:t>增长</w:t></w:r><w:r><w:rPr><w:i/></w:rPr><w:t>10%</w:t></w:r></w:p>"
    )
    data = _word(body)
    saved = _edit(data, ParagraphReplacement(1, "营收增长10%", "营收增长12%"))
    runs = list(Package(saved).document.iter(W + "r"))
    assert [r.find(W + "t").text for r in runs] == ["营收", "增长", "12%"]
    assert runs[0].find(W + "rPr/" + W + "b") is not None
    assert runs[1].find(W + "rPr") is None
    assert runs[2].find(W + "rPr/" + W + "i") is not None
    report = compare(data, saved, [Target(paragraph_id="0000ABCD")])
    assert report.requested == ["paragraph 1 text"]
    assert report.collateral == report.unverified == []


@pytest.mark.parametrize(
    "new", ["Extended text", "text extended", "te🙂xt", "ext", "", " a\tb\nc "]
)
def test_replacements_insertions_and_deletions_are_read_back(new: str) -> None:
    data = _word(_p("text") + _p("more"))
    result = _edit(data, ParagraphReplacement(1, "text", new))
    assert [p.text for p in inspect_document(result).paragraphs] == [new, "more"]


@pytest.mark.parametrize(
    ("body", "number", "old", "reason"),
    [
        (_p("First", "0000000A") + _p("Two", "0000000a"), 1, "First", "Ambiguous"),
        (_p("First", "bad"), 1, "First", "Invalid"),
        (_TREE, 3, "Text", "hidden"),
        (_p("One"), 2, "One", "Missing"),
        (_p("One"), 1, "one", "Original text"),
        (_p("a</w:t><w:softHyphen/><w:t>b"), 1, "ab", "unsupported"),
        (_p('a</w:t><w:br w:type="page"/><w:t>b'), 1, "a\nb", "page or column"),
        (
            '<w:p><w:ins w:id="1" w:author="A"><w:r><w:t>One</w:t></w:r></w:ins></w:p>',
            1,
            "One",
            "revisions",
        ),
        (
            '<w:p><w:fldSimple w:instr="AUTHOR"><w:r><w:t>One</w:t></w:r></w:fldSimple></w:p>',
            1,
            "One",
            "field",
        ),
        (
            "<w:p><w:sdt><w:sdtContent><w:r><w:t>One</w:t></w:r></w:sdtContent></w:sdt></w:p>",
            1,
            "One",
            "control",
        ),
        ("<w:sdt><w:sdtContent>" + _p("One") + "</w:sdtContent></w:sdt>", 1, "One", "control"),
        (
            '<w:p><w:r><w:fldChar w:fldCharType="begin"/><w:instrText>TOC</w:instrText>'
            '<w:fldChar w:fldCharType="separate"/></w:r></w:p>'
            + _p("One")
            + '<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>',
            2,
            "One",
            "field",
        ),
    ],
)
def test_unsupported_or_unbound_paragraph_has_a_reason(
    body: str, number: int, old: str, reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        _edit(_word(body), ParagraphReplacement(number, old, "Updated"))


@pytest.mark.parametrize(
    "settings",
    [
        '<w:documentProtection w:edit="readOnly" w:enforcement="on"/>',
        "<w:writeProtection/>",
        '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        '<mc:Fallback><w:documentProtection w:enforcement="1"/></mc:Fallback>'
        "</mc:AlternateContent>",
        "<w:trackRevisions/>",
    ],
)
def test_read_only_packages_never_publish(tmp_path: Path, settings: str) -> None:
    data = _word(_p("Old"), settings=settings)
    source = tmp_path / "source.docx"
    source.write_bytes(data)
    with pytest.raises(EditRefused, match="protected|tracked changes"):
        edit_copy(
            source, tmp_path / "out.docx", _revision(data), [ParagraphReplacement(1, "Old", "New")]
        )
    assert list(tmp_path.iterdir()) == [source] and source.read_bytes() == data


@pytest.mark.parametrize(
    "kind",
    [
        "application/vnd.openxmlformats-package.digital-signature-xmlsignature+xml",
        "application/vnd.ms-office.vbaProject",
    ],
)
def test_signed_and_macro_parts_do_not_rely_on_the_filename(kind: str) -> None:
    parts = _parts(_word(_p("Old")))
    part = f'<Override PartName="/custom/item9.bin" ContentType="{kind}"/>'
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", part.encode() + b"</Types>"
    )
    parts["custom/item9.bin"] = b"private content"
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for name, content in parts.items():
            z.writestr(name, content)
    with pytest.raises(EditRefused, match="Signed or macro-enabled"):
        _edit(data.getvalue(), ParagraphReplacement(1, "Old", "New"))


def test_wrong_version_duplicate_targets_and_late_failure_leave_no_copy(tmp_path: Path) -> None:
    source = tmp_path / "in.docx"
    output = tmp_path / "out.docx"
    data = _word(_p("First") + _p("Second"))
    source.write_bytes(data)
    ok = ParagraphReplacement(1, "First", "New")
    with pytest.raises(StaleRevision, match="changed"):
        edit_copy(
            source, output, _revision(_word(_p("First") + _p("Second"), settings="<w:zoom/>")), [ok]
        )
    for operations, reason in [
        ([], "1 to 100"),
        ([ok] * 101, "1 to 100"),
        ([ok, ok], "Duplicate"),
        ([ok, ParagraphReplacement(2, "Other", "Next")], "paragraph 2"),
        ([ParagraphReplacement(True, "First", "Bad")], "one-based"),
        ([ParagraphReplacement(1, "First", "First")], "No change"),
        ([ParagraphReplacement(1, "First", "X" * 32_001)], "32000"),
        ([ParagraphReplacement(1, "First", "A\rB")], "newline"),
    ]:
        with pytest.raises(ValueError, match=reason):
            edit_copy(source, output, _revision(data), operations)
        assert list(tmp_path.iterdir()) == [source] and source.read_bytes() == data
    with pytest.raises(FileExistsError):
        edit_copy(source, source, _revision(data), [ok])
    output.write_bytes(b"already here")
    with pytest.raises(FileExistsError):
        edit_copy(source, output, _revision(data), [ok])
    assert output.read_bytes() == b"already here" and source.read_bytes() == data


@pytest.mark.parametrize(
    ("part", "old", "new", "reason"),
    [
        ("word/document.xml", b"Other", b"Disallowed", "paragraph 2"),
        ("word/document.xml", b"New", b"Wrong", "paragraph 1"),
        ("word/document.xml", b"<w:r>", b"<w:r><w:rPr><w:b/></w:rPr>", "paragraph"),
        ("word/document.xml", b"<w:body>", b"<!--unexpected--><w:body>", "document.xml"),
        ("word/options.xml", b"</w:settings>", b"<w:zoom/></w:settings>", "options.xml"),
    ],
)
def test_saved_bytes_not_the_writer_are_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, part: str, old: bytes, new: bytes, reason: str
) -> None:
    source, output = tmp_path / "s.docx", tmp_path / "edited.docx"
    data = _word(_p("Old") + _p("Other"))
    source.write_bytes(data)
    write = editing._write

    def tamper(original: bytes, main: str, body: bytes) -> bytes:
        parts = _parts(write(original, main, body))
        assert old in parts[part]
        parts[part] = parts[part].replace(old, new)
        out = BytesIO()
        with ZipFile(out, "w") as z:
            for name, value in parts.items():
                z.writestr(name, value)
        return out.getvalue()

    monkeypatch.setattr(editing, "_write", tamper)
    with pytest.raises(ValueError, match=reason):
        edit_copy(source, output, _revision(data), [ParagraphReplacement(1, "Old", "New")])
    assert source.read_bytes() == data and not output.exists()


def test_a_wrong_run_plan_cannot_validate_its_own_wrong_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from coscribe_docx_tracks import spans

    writer = spans.write

    def wrong(document, paragraph, changes, plan):
        return writer(document, paragraph, [changes[0]._replace(text="Wrong")], plan)

    monkeypatch.setattr(spans, "write", wrong)
    with pytest.raises(ValueError, match="wrong result in paragraph 1"):
        _edit(_word(_p("Old")), ParagraphReplacement(1, "Old", "New"))


@pytest.mark.parametrize(
    "fault", ["source", "output", "stage", "source_after_link", "another_writer"]
)
def test_publication_detects_races_without_replacing_someone_elses_file(
    fault: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output = tmp_path / "source.docx", tmp_path / "output.docx"
    data = _word(_p("Old"))
    source.write_bytes(data)
    link = file_edit.os.link
    write = Path.write_bytes

    def stage(path, payload):
        if path.name == "copy.docx":
            if fault == "source":
                write(source, b"other source")
            if fault == "stage":
                payload = b"not checked"
        return write(path, payload)

    def publish(path, target):
        if fault == "output":
            write(target, b"other output")
        link(path, target)
        if fault in {"source_after_link", "another_writer"}:
            write(source, b"other source")
            if fault == "another_writer":
                output.unlink()
                write(output, b"other output")

    monkeypatch.setattr(Path, "write_bytes", stage)
    monkeypatch.setattr(file_edit.os, "link", publish)
    with pytest.raises((ValueError, FileExistsError)):
        edit_copy(source, output, _revision(data), [ParagraphReplacement(1, "Old", "New")])
    if fault in {"output", "another_writer"}:
        assert output.read_bytes() == b"other output"
    else:
        assert not output.exists()
    assert source.read_bytes() == (data if fault in {"output", "stage"} else b"other source")
    assert not any(p.is_dir() for p in tmp_path.iterdir())


def test_same_length_replacement_preserves_mixed_styles_and_comments() -> None:
    markup = (
        "<!--kept--><w:p><w:r><w:rPr><w:i/></w:rPr><w:t>AB</w:t></w:r>"
        "<w:r><w:t>CD</w:t></w:r></w:p>"
    )
    data = _word(markup)
    result = _edit(data, ParagraphReplacement(1, "ABCD", "PQRS"))
    assert b"<!--kept-->" in _parts(result)["word/document.xml"]
    xml = Package(result).document
    runs = list(xml.iter(W + "r"))
    assert runs[0].find(W + "rPr/" + W + "i") is not None
    assert [r.find(W + "t").text for r in runs] == ["PQ", "RS"]
    with pytest.raises(ValueError, match="Ambiguous formatting"):
        _edit(data, ParagraphReplacement(1, "ABCD", "XYZ"))


def test_document_level_comments_and_processing_instructions_survive() -> None:
    original = _word(_p("Text"))
    body = _parts(original)["word/document.xml"]
    decorated = b"<!--before-->" + body + b"<?preserve this?>"
    data = editing._write(original, "word/document.xml", decorated)
    result = _edit(data, ParagraphReplacement(1, "Text", "Updated"))
    updated = _parts(result)["word/document.xml"]
    assert b"<!--before-->" in updated and updated.endswith(b"<?preserve this?>")


def test_the_destination_is_verified_and_a_concurrent_replacement_is_left_alone(
    tmp_path: Path,
) -> None:
    data = _word(_p("Old"))
    source, target = tmp_path / "s.docx", tmp_path / "d.docx"
    source.write_bytes(data)

    def interfere(src, output, staged, revision, digest):
        file_edit._publish(src, output, staged, revision, digest)
        output.unlink()
        output.write_bytes(b"written by someone else")

    with pytest.raises(ValueError, match="published"):
        edit_copy(
            source,
            target,
            _revision(data),
            [ParagraphReplacement(1, "Old", "New")],
            publish=interfere,
        )
    assert source.read_bytes() == data
    assert target.read_bytes() == b"written by someone else"


def test_a_copy_rejects_an_existing_schema_error_before_any_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    border = '<w:pBdr><w:top w:val="single" w:sz="4" w:color="FF000000"/></w:pBdr>'
    data = _word(_p("Price").replace("<w:p>", f"<w:p><w:pPr>{border}</w:pPr>"))
    source, output = tmp_path / "source.docx", tmp_path / "output.docx"
    source.write_bytes(data)
    page = inspect_file(source)
    assert page.paragraphs[0].text == "Price"

    def unexpected(*args: object) -> None:
        pytest.fail("An invalid original reached the run writer.")

    monkeypatch.setattr(editing, "_replace", unexpected)
    with pytest.raises(EditRefused, match="original Word file.*schema.*1 format error") as error:
        edit_copy(source, output, page.revision, [ParagraphReplacement(1, "Price", "Cost")])
    assert "FF000000" not in str(error.value)
    assert source.read_bytes() == data and not output.exists()


def test_a_schema_error_in_the_saved_document_is_a_separate_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe_docx_tracks import _ooxml
    from lxml import etree

    data = _word(_p("Old"))
    source, output = tmp_path / "source.docx", tmp_path / "output.docx"
    source.write_bytes(data)
    validate = _ooxml.ooxml_errors

    def fault_in_saved_view(root: Any, schema: Path) -> list[str]:
        if root.findtext(".//" + W + "t") == "New":
            etree.SubElement(root, W + "b")
        return validate(root, schema)

    monkeypatch.setattr(_ooxml, "ooxml_errors", fault_in_saved_view)
    with pytest.raises(EditRefused, match="edited Word copy.*schema"):
        edit_copy(source, output, _revision(data), [ParagraphReplacement(1, "Old", "New")])
    assert source.read_bytes() == data and not output.exists()


def test_parallel_edits_keep_their_own_schema_results() -> None:
    from concurrent.futures import ThreadPoolExecutor

    border = '<w:pBdr><w:top w:val="single" w:sz="4" w:color="FF000000"/></w:pBdr>'
    valid = _word(_p("Price"))
    invalid = _word(_p("Price").replace("<w:p>", f"<w:p><w:pPr>{border}</w:pPr>"))

    def edit(source: bytes) -> str:
        try:
            saved = _edit(source, ParagraphReplacement(1, "Price", "Cost"))
        except EditRefused as exc:
            assert "original Word file" in str(exc) and "1 format error" in str(exc)
            return "refused"
        assert inspect_document(saved).paragraphs[0].text == "Cost"
        return "saved"

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(edit, [valid, invalid] * 32)) == ["saved", "refused"] * 32
