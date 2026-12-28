"""A Word paragraph edit can backfill a missing ID but cannot alter shared definitions (#1549)."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.document import Document as WordDocument
from docx.enum.section import WD_SECTION
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from lxml import etree
from PIL import Image

from coscribe.tools.office import docx
from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.docx import DocxToolkit, build_docx_tools

from .openxml import validate


def _logo(color: str) -> bytes:
    stream = BytesIO()
    Image.new("RGB", (8, 8), color).save(stream, format="PNG")
    return stream.getvalue()


@pytest.fixture
def report(tmp_path: Path) -> Path:
    path = tmp_path / "report.docx"
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Cover"
    doc.sections[0].footer.paragraphs[0].text = "Internal"
    doc.add_paragraph("Quarterly report")
    doc.add_paragraph("Status: draft")
    section = doc.add_section()
    section.header.is_linked_to_previous = False
    header = section.header.paragraphs[0]
    link = OxmlElement("w:hyperlink")
    rid = header.part.relate_to("https://example.org/report", RT.HYPERLINK, is_external=True)
    link.set(qn("r:id"), rid)
    link.append(header.add_run("Findings")._r)
    header._p.append(link)
    section.footer.paragraphs[0].add_run().add_picture(BytesIO(_logo("red")))
    doc.add_paragraph("Review the results", style="List Number")
    doc.add_section()
    doc.add_paragraph("Appendix")
    # Word assigns IDs to paragraphs. Leave just one missing so the receipt must
    # distinguish that automatic backfill from the requested change in paragraph 2.
    for index, paragraph in enumerate(doc.paragraphs, 1):
        if index != 1:
            paragraph._p.set(qn("w14:paraId"), f"{index:08X}")
    doc.save(path)
    return path


def _edit(path: Path) -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_docx_tools(DocxToolkit(path.parent))}
    return tools["ReplaceDocumentText"](
        path=path.name, find="draft", replace="approved", track_changes=False
    )


def _number_definition(doc: WordDocument) -> Any:
    # Follow the list style to the definition in use rather than changing a spare one.
    num_id = doc.styles["List Number"].element.xpath("w:pPr/w:numPr/w:numId/@w:val")[0]
    numbering = doc.part.numbering_part.element
    abstract = numbering.xpath(f'w:num[@w:numId="{num_id}"]/w:abstractNumId/@w:val')[0]
    return numbering.xpath(f'w:abstractNum[@w:abstractNumId="{abstract}"]')[0]


def test_word_receipt_separates_the_requested_text_from_a_generated_id(report: Path) -> None:
    result = _edit(report)
    saved = Document(report)
    assert [p.text for p in saved.paragraphs] == [
        "Quarterly report",
        "Status: approved",
        "",
        "Review the results",
        "",
        "Appendix",
    ]
    assert saved.paragraphs[0]._p.get(qn("w14:paraId"))
    assert saved.paragraphs[1]._p.get(qn("w14:paraId")) == "00000002"
    assert [s.header.paragraphs[0].text for s in saved.sections] == [
        "Cover",
        "Findings",
        "Findings",
    ]
    assert saved.sections[2].header.is_linked_to_previous
    assert saved.sections[2].footer.is_linked_to_previous
    assert saved.sections[2].footer.paragraphs[0].text == "Internal"
    assert saved.sections[2].header.paragraphs[0].hyperlinks[0].url == "https://example.org/report"
    assert saved.sections[2].footer.part.part_related_by(RT.IMAGE).blob == _logo("red")
    assert saved.styles["Normal"].font.bold is None
    assert _number_definition(saved).find(".//" + qn("w:start")).get(qn("w:val")) == "1"
    assert result["receipt"] == {
        "requested": ["paragraph 2"],
        "allowed_consequences": ["paragraph ID 1"],
        "collateral": [],
    }


@pytest.mark.parametrize(
    "fault,detail",
    [
        ("other_header", "header section 2"),
        ("redirect", "header section 2"),
        ("logo", "footer section 1"),
        ("shared_style", "style Normal"),
        ("numbering", "numbering"),
        ("lost_inheritance", "header section 3"),
    ],
)
def test_word_refuses_one_extra_change_before_publication(
    report: Path, monkeypatch: pytest.MonkeyPatch, fault: str, detail: str
) -> None:
    original = report.read_bytes()
    if fault == "numbering":
        definition = _number_definition(Document(BytesIO(original)))
        detail += " " + definition.get(qn("w:abstractNumId"))
    save = WordDocument.save

    def altered_package(document: WordDocument, target: Any) -> None:
        # Alter only the serialized candidate, leaving the editor's in-memory tree intact.
        stream = BytesIO()
        save(document, stream)
        candidate = Document(stream)
        assert candidate.paragraphs[1].text == "Status: approved"
        if fault == "other_header":
            candidate.sections[1].header.paragraphs[0].text = "Unrelated rewrite"
        elif fault == "redirect":
            # The appendix inherits both stories. Neither story XML changes.
            header_part = candidate.sections[2].header.part
            link = next(r for r in header_part.rels.values() if r.reltype == RT.HYPERLINK)
            link._target = "https://example.org/other"
        elif fault == "logo":
            candidate.sections[2].footer.part.part_related_by(RT.IMAGE)._blob = _logo("blue")
        elif fault == "shared_style":
            candidate.styles["Normal"].font.bold = True
        elif fault == "numbering":
            _number_definition(candidate).find(".//" + qn("w:start")).set(qn("w:val"), "9")
        else:
            header = candidate.sections[2].header
            assert header.is_linked_to_previous
            # The rendered words are identical, but later edits would stop propagating.
            inherited = header.paragraphs[0].text
            header.is_linked_to_previous = False
            header.paragraphs[0].text = inherited
        save(candidate, target)

    with monkeypatch.context() as patch:
        patch.setattr(WordDocument, "save", altered_package)
        with pytest.raises(ValueError, match="collateral") as refused:
            _edit(report)
    assert detail in str(refused.value)
    assert report.read_bytes() == original
    assert list(report.parent.iterdir()) == [report]
    assert _edit(report)["receipt"]["requested"] == ["paragraph 2"]
    assert Document(report).paragraphs[1].text == "Status: approved"


@pytest.fixture
def checklist(tmp_path: Path) -> Path:
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Warehouse operations — controlled copy"
    doc.add_heading("Receiving shift", level=1)
    doc.add_paragraph("Notify receiving at 07:00.")
    doc.add_table(rows=2, cols=2).cell(1, 1).text = "07:00"
    doc.add_section(WD_SECTION.NEW_PAGE).left_margin = Inches(1.32)
    doc.add_heading("Dispatch shift", level=1)
    doc.add_paragraph("Notify dispatch at 07:00.")
    path = tmp_path / "shift-checklist.docx"
    doc.save(path)
    return path


def _replace_time(
    path: Path, find: str = "07:00", *, track_changes: bool = False, **context: Any
) -> None:
    tools = {tool.__name__: tool for tool in build_document_tools(path.parent)}
    tools["ReplaceDocumentText"](
        path=path.name, find=find, replace="08:30", track_changes=track_changes, **context
    )


@pytest.mark.parametrize(
    ("prefix", "ignore_case", "tracked"),
    [
        ("", False, False),
        ("Straße. ", False, False),
        ("Straße. ", True, False),
        ("Straße. ", True, True),
    ],
)
def test_replace_time_across_paragraphs_and_table(
    checklist: Path, prefix: str, ignore_case: bool, tracked: bool
) -> None:
    if prefix:
        doc = Document(checklist)
        doc.paragraphs[1].text = prefix + "Notify receiving at 07:00."
        doc.save(checklist)
    original = checklist.read_bytes()
    copy = checklist.with_name("review-copy.docx")
    copy.write_bytes(original)
    _replace_time(
        copy, context_before="receiving at ", ignore_case=ignore_case, track_changes=tracked
    )

    saved = Document(copy)
    # python-docx Paragraph.text omits tracked insertions. Read the accepted view
    # from the reopened XML and check the actual change spans independently.
    assert ["".join(p._p.xpath(".//w:t/text()")) for p in saved.paragraphs] == [
        "Receiving shift",
        prefix + "Notify receiving at 08:30.",
        "",
        "Dispatch shift",
        "Notify dispatch at 07:00.",
    ]
    assert saved.element.xpath(".//w:del/w:r/w:delText/text()") == (["07:00"] if tracked else [])
    assert saved.element.xpath(".//w:ins/w:r/w:t/text()") == (["08:30"] if tracked else [])
    assert len(saved.tables) == 1
    assert [[c.text for c in row.cells] for row in saved.tables[0].rows] == [
        ["", ""],
        ["", "07:00"],
    ]
    assert [s.header.paragraphs[0].text for s in saved.sections] == [
        "Warehouse operations — controlled copy"
    ] * 2
    assert [s._sectPr.xml for s in saved.sections] == [
        s._sectPr.xml for s in Document(checklist).sections
    ]
    assert checklist.read_bytes() == original


@pytest.mark.parametrize("before", ["", "at ", "unloading at "])
def test_replace_refuses_unresolved_times(checklist: Path, before: str) -> None:
    original = checklist.read_bytes()
    with pytest.raises(ValueError, match="different paragraphs|ambiguous"):
        _replace_time(checklist, context_before=before)
    assert checklist.read_bytes() == original


def test_replace_keeps_unique_fallback_and_missing_text_error(checklist: Path) -> None:
    original = checklist.read_bytes()
    with pytest.raises(ValueError, match="not found"):
        _replace_time(checklist, find="19:00", context_before="receiving at ")
    assert checklist.read_bytes() == original
    _replace_time(checklist, find="Notify receiving at 07:00.", context_before="stale")
    assert Document(checklist).paragraphs[1].text == "08:30"


@pytest.mark.parametrize("before", ["", "receiving at "])
def test_replace_counts_each_hit_even_in_one_paragraph(checklist: Path, before: str) -> None:
    doc = Document(checklist)
    doc.paragraphs[1].text = "Notify receiving at 07:00 and receiving at 07:00."
    doc.tables[0].cell(1, 1).text = ""
    doc.save(checklist)
    original = checklist.read_bytes()
    with pytest.raises(ValueError, match="ambiguous"):
        _replace_time(checklist, context_before=before)
    assert checklist.read_bytes() == original


@pytest.mark.parametrize("before", ["", "AT "])
def test_replace_uses_context_after_across_runs(checklist: Path, before: str) -> None:
    doc = Document(checklist)
    doc.paragraphs[1].add_run(" Check goods.")
    doc.save(checklist)
    _replace_time(checklist, context_before=before, context_after=". check", ignore_case=True)
    saved = Document(checklist)
    assert saved.paragraphs[1].text == "Notify receiving at 08:30. Check goods."
    assert saved.paragraphs[-1].text == "Notify dispatch at 07:00."


def test_replace_refuses_conflicting_sides(checklist: Path) -> None:
    doc = Document(checklist)
    doc.paragraphs[-1].add_run(" Send goods.")
    doc.save(checklist)
    original = checklist.read_bytes()
    with pytest.raises(ValueError, match="different paragraphs|ambiguous"):
        _replace_time(checklist, context_before="receiving at ", context_after=". Send")
    assert checklist.read_bytes() == original


@pytest.mark.parametrize("tracked", [False, True])
def test_casefold_keeps_ambiguous_times_unchanged(checklist: Path, tracked: bool) -> None:
    doc = Document(checklist)
    doc.paragraphs[1].text = "Straße. Notify receiving at 07:00."
    doc.save(checklist)
    original = checklist.read_bytes()
    with pytest.raises(ValueError, match="ambiguous"):
        _replace_time(checklist, context_before="AT ", ignore_case=True, track_changes=tracked)
    assert checklist.read_bytes() == original


def test_casefold_matches_only_whole_source_characters(checklist: Path) -> None:
    doc = Document(checklist)
    doc.paragraphs[1].text = "Straße. Notify receiving at 07:00."
    doc.save(checklist)
    original = checklist.read_bytes()
    for fragment in ("STRAS", "SE."):
        with pytest.raises(ValueError, match="splits a case-folded character"):
            _replace_time(checklist, find=fragment, ignore_case=True)
        assert checklist.read_bytes() == original
    _replace_time(checklist, find="STRASSE", ignore_case=True)
    assert Document(checklist).paragraphs[1].text == "08:30. Notify receiving at 07:00."


def _inspection_sample(path: Path) -> None:
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Header"
    p = doc.add_paragraph("Offer\t")
    p.add_run("£15").bold = True
    table = doc.add_table(rows=2, cols=3)
    table.cell(0, 0).merge(table.cell(1, 1)).text = "Merged"
    cell = table.cell(1, 2)
    cell.text = "Offer\t£15"
    cell.add_table(rows=1, cols=1).cell(0, 0).text = "Inner"
    doc.add_paragraph("End")
    doc.save(str(path))


def test_scoped_inspection_preserves_the_source(tmp_path: Path) -> None:
    path = tmp_path / "sample.docx"
    _inspection_sample(path)
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)
    first = docx.inspect_docx(toolkit, path.name, limit=2)
    from coscribe_docx import inspect_document

    assert first.revision == sha256(original).hexdigest()
    assert first.next_offset == 2
    second = docx.inspect_docx(toolkit, path.name, offset=first.next_offset)
    items = first.paragraphs + second.paragraphs
    assert items == inspect_document(original).paragraphs
    assert [p.text for p in items] == ["Offer\t£15", "Merged", "", "Offer\t£15", "Inner", "", "End"]
    assert items[4].place == "table 1, row 2, column 3, table 1, row 1, column 1, paragraph 1"
    assert path.read_bytes() == original
    assert [p.name for p in tmp_path.glob("*.docx")] == [path.name]
    with pytest.raises(PermissionError):
        docx.inspect_docx(DocxToolkit(tmp_path / "elsewhere"), str(path))
    wrong = tmp_path / "renamed.docm"
    wrong.write_bytes(original)
    with pytest.raises(ValueError, match="docx"):
        docx.inspect_docx(toolkit, wrong.name)


def _box(path: Path) -> None:
    doc = Document()
    holder = doc.add_paragraph("Outside")
    box = OxmlElement("w:pict")
    text = OxmlElement("w:txbxContent")
    text.append(doc.add_paragraph("Inside")._p)
    vml = "{urn:schemas-microsoft-com:vml}"
    shape = etree.SubElement(box, vml + "shape", id="Box1", style="width:80pt;height:30pt")
    etree.SubElement(shape, vml + "textbox").append(text)
    holder.add_run()._r.append(box)
    doc.save(str(path))


def test_inspection_keeps_text_box_anchors_separate(tmp_path: Path) -> None:
    path = tmp_path / "box.docx"
    _box(path)
    outer, inner = docx.inspect_docx(DocxToolkit(tmp_path), path.name).paragraphs
    assert outer.text == "Outside" and inner.text == "Inside"
    assert inner.place == "paragraph 1, text box 1, paragraph 1"


def test_inspected_word_structure_follows_the_schema(tmp_path: Path) -> None:
    path = tmp_path / "native.docx"
    _inspection_sample(path)
    assert docx.inspect_docx(DocxToolkit(tmp_path), path.name).reason is None
    box = tmp_path / "box.docx"
    _box(box)
    assert not any(validate([path, box]))


def test_copy_edits_only_the_inspected_values_and_preserves_formatting(tmp_path: Path) -> None:
    from coscribe_docx import ParagraphReplacement, edit_document, inspect_document

    path = tmp_path / "source.docx"
    _inspection_sample(path)
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)
    page = docx.inspect_docx(toolkit, path.name)
    repeated = [item for item in page.paragraphs if item.text == "Offer\t£15"]
    assert len(repeated) == 2
    nested = next(item for item in page.paragraphs if item.text == "Inner")
    replacements = [
        ParagraphReplacement(repeated[0].paragraph, "Offer\t£15", "Offer\t£16"),
        ParagraphReplacement(nested.paragraph, "Inner", "Nested value"),
    ]
    output = tmp_path / "edited.docx"
    result = docx.edit_docx_copy(toolkit, path.name, output.name, page.revision, replacements)
    assert result == edit_document(original, page.revision, replacements)
    assert output.read_bytes() == result.data
    assert result.revision == sha256(output.read_bytes()).hexdigest()
    assert result.changed_members == ("word/document.xml",)
    assert result.receipt == {
        "requested": ["paragraph 1", f"paragraph {nested.paragraph}"],
        "allowed_consequences": [],
        "collateral": [],
    }
    reopened = Document(output)
    assert reopened.paragraphs[0].runs[-1].bold
    assert reopened.paragraphs[0].text == "Offer\t£16"
    assert reopened.tables[0].cell(1, 2).paragraphs[0].text == "Offer\t£15"
    assert reopened.tables[0].cell(1, 2).tables[0].cell(0, 0).text == "Nested value"
    assert reopened.sections[0].header.paragraphs[0].text == "Header"
    assert docx.inspect_docx(toolkit, output.name) == inspect_document(result.data)
    assert path.read_bytes() == original
    assert not any(validate([path, output]))


def test_copy_respects_separate_read_and_write_grants_and_rechecks_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe_docx import ParagraphReplacement

    from coscribe.tools.office.docx import toolkit as host

    source = tmp_path / "outside" / "report.docx"
    source.parent.mkdir()
    _inspection_sample(source)
    root = tmp_path / "workspace"
    root.mkdir()
    toolkit = DocxToolkit(root, extra_readable=[source.parent])
    page = docx.inspect_docx(toolkit, str(source))
    original = source.read_bytes()
    op = [ParagraphReplacement(1, "Offer\t£15", "Offer\t£18")]

    def save(path: str, rev: str = page.revision) -> None:
        docx.edit_docx_copy(toolkit, str(source), path, rev, op)

    with pytest.raises(PermissionError):
        save(str(source.with_name("no-access.docx")))
    with pytest.raises(PermissionError):
        docx.edit_docx_copy(DocxToolkit(root), str(source), "copy.docx", page.revision, op)
    with pytest.raises(ValueError, match="changed"):
        save("copy.docx", "0" * 64)
    assert source.read_bytes() == original
    assert not list(root.glob("*.docx"))
    save("first.docx")
    first = (root / "first.docx").read_bytes()
    with pytest.raises(FileExistsError, match="File already exists"):
        save("first.docx")
    assert source.read_bytes() == original and (root / "first.docx").read_bytes() == first

    publish = host.publish_copy

    def change_before_link(*args: Any) -> None:
        source.write_bytes(b"written by another editor")
        publish(*args)

    monkeypatch.setattr(host, "publish_copy", change_before_link)
    with pytest.raises(ValueError, match="changed"):
        save("second.docx")
    assert source.read_bytes() == b"written by another editor"
    assert not (root / "second.docx").exists()


def test_only_verified_copies_require_a_clean_original(tmp_path: Path) -> None:
    from coscribe_docx import EditRefused, ParagraphReplacement

    from .test_ooxml_validate import _faulty_document

    source = tmp_path / "budget.docx"
    _faulty_document().save(source)
    original = source.read_bytes()
    toolkit = DocxToolkit(tmp_path)
    page = docx.inspect_docx(toolkit, source.name)
    old, new = "The budget is due in May.", "The budget is due in July."
    with pytest.raises(EditRefused, match="original Word file.*schema.*2 format errors"):
        docx.edit_docx_copy(
            toolkit, source.name, "copy.docx", page.revision, [ParagraphReplacement(1, old, new)]
        )
    assert not (tmp_path / "copy.docx").exists()
    working = tmp_path / "working.docx"
    working.write_bytes(original)
    tools = {tool.__name__: tool for tool in build_docx_tools(toolkit)}
    tools["ReplaceDocumentText"](path=working.name, find="May", replace="July", track_changes=False)
    assert Document(working).paragraphs[0].text == new
    assert source.read_bytes() == original
    existing, retained = validate([source, working])
    assert existing.total() == 2 and retained == existing


@pytest.mark.parametrize("held", ["source.docx", "copy.docx"])
def test_a_copy_reserves_both_paths_before_editing(tmp_path: Path, held: str) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from coscribe_docx import ParagraphReplacement

    from coscribe.tools._document_commit import ReservationBusy, reserve_files

    source = tmp_path / "source.docx"
    _inspection_sample(source)
    original = source.read_bytes()
    toolkit = DocxToolkit(tmp_path)
    with ThreadPoolExecutor(max_workers=1) as pool, reserve_files(tmp_path / held):
        operation = pool.submit(
            docx.edit_docx_copy,
            toolkit,
            source.name,
            "copy.docx",
            sha256(original).hexdigest(),
            [ParagraphReplacement(1, "Offer\t£15", "Offer\t£18")],
        )
        with pytest.raises(ReservationBusy):
            operation.result(timeout=10)
    assert source.read_bytes() == original and not (tmp_path / "copy.docx").exists()


def test_form_copy_checks_both_grants_reservations_and_the_source_at_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from coscribe_docx import FormAnswer, fill_form, inspect_form

    from coscribe.tools._document_commit import ReservationBusy, reserve_files
    from coscribe.tools.office.docx import toolkit as host

    from .openxml.word import registration_form

    root = tmp_path / "workspace"
    root.mkdir()
    source = tmp_path / "outside" / "form.docx"
    source.parent.mkdir()
    registration_form(source)
    data = source.read_bytes()
    toolkit = DocxToolkit(root, extra_readable=[source.parent])
    with pytest.raises(PermissionError):
        docx.inspect_docx_form(DocxToolkit(root), str(source))
    page = docx.inspect_docx_form(toolkit, str(source), limit=2)
    assert page == inspect_form(data, limit=2)
    assert page.next_offset == 2
    assert docx.inspect_docx_form(toolkit, str(source), offset=2, limit=1) == inspect_form(
        data, offset=2, limit=1
    )
    answer = [FormAnswer("Contact", False, True, "f1")]

    def fill(path: str) -> Any:
        return docx.fill_docx_form_copy(toolkit, str(source), path, page.revision, answer)

    with pytest.raises(PermissionError):
        fill(str(source.with_name("outside.docx")))
    for held in (source, root / "answer.docx"):
        with ThreadPoolExecutor(max_workers=1) as pool, reserve_files(held):
            blocked = pool.submit(fill, "answer.docx")
            with pytest.raises(ReservationBusy):
                blocked.result(timeout=10)
    assert source.read_bytes() == data and not (root / "answer.docx").exists()
    received = fill("answer.docx")
    assert received == fill_form(data, page.revision, answer)
    with pytest.raises(FileExistsError):
        fill("answer.docx")
    assert (root / "answer.docx").read_bytes() == received.data
    assert source.read_bytes() == data
    publish = host.publish_copy

    def change_before_publication(*args: Any) -> None:
        source.write_bytes(b"saved by somebody else")
        publish(*args)

    monkeypatch.setattr(host, "publish_copy", change_before_publication)
    with pytest.raises(ValueError, match="changed"):
        fill("later.docx")
    assert source.read_bytes() == b"saved by somebody else"
    assert not (root / "later.docx").exists()


@pytest.mark.parametrize("form", [False, True])
def test_copy_requires_an_existing_parent_and_a_fresh_name_before_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, form: bool
) -> None:
    from coscribe_docx import FormAnswer, ParagraphReplacement, edit_copy, fill_copy

    from coscribe.tools.office.docx import toolkit as host

    from .openxml.word import registration_form

    source = tmp_path / "form.docx"
    registration_form(source)
    original = source.read_bytes()
    revision = sha256(original).hexdigest()
    toolkit = DocxToolkit(tmp_path)
    answers = [FormAnswer("Contact", False, True, "f1")]
    changes = [ParagraphReplacement(1, "Open day", "Welcome")]
    missing = tmp_path / "missing" / "copy.docx"
    with pytest.raises(ValueError, match="output directory") as standalone:
        if form:
            fill_copy(source, missing, revision, answers)
        else:
            edit_copy(source, missing, revision, changes)

    def unexpected(*args: Any, **kwargs: Any) -> None:
        pytest.fail("The app passed an ineligible destination to the copy writer.")

    monkeypatch.setattr(host, "fill_copy" if form else "edit_copy", unexpected)

    def save(path: Path) -> None:
        if form:
            docx.fill_docx_form_copy(toolkit, source.name, str(path), revision, answers)
        else:
            docx.edit_docx_copy(toolkit, source.name, str(path), revision, changes)

    with pytest.raises(FileExistsError) as occupied:
        save(source)
    assert str(occupied.value) == f"File already exists: {source}"
    with pytest.raises(ValueError) as directory:
        save(tmp_path)
    assert str(directory.value) == f"Path is a directory: {tmp_path}"
    with pytest.raises(ValueError) as app:
        save(missing)
    assert str(app.value) == str(standalone.value)
    assert not missing.parent.exists() and source.read_bytes() == original


def test_registered_editor_keeps_the_full_name_of_the_inspected_part(tmp_path: Path) -> None:
    from zipfile import ZipFile

    doc = Document()
    doc.add_paragraph("Status: draft")
    base = BytesIO()
    doc.save(base)
    path = tmp_path / "report.docx"
    with ZipFile(base) as src, ZipFile(path, "w") as dst:
        for name in src.namelist():
            value = src.read(name)
            if name in {"[Content_Types].xml", "_rels/.rels"}:
                value = value.replace(b"word/", b"Xword/")
            dst.writestr("X" + name if name.startswith("word/") else name, value)
    result = _edit(path)
    assert result["receipt"]["requested"] == ["paragraph 1"]
    assert Document(path).paragraphs[0].text == "Status: approved"
    assert (
        docx.inspect_docx(DocxToolkit(tmp_path), path.name).paragraphs[0].text == "Status: approved"
    )
    assert not any(validate([path]))
