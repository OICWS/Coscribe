"""The Word edits of the schema check, and the clean document they run on."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from hashlib import sha256
from pathlib import Path

from docx import Document
from docx.shared import Inches

from coscribe.tools.office.docx import DocxToolkit

from . import Call, Edit
from .stdio import local_session

NAME = "input.docx"

MARKDOWN = """# Harvest report
[TOC]
## Yields
The **north** field gave *more* than the south one.
- Wheat
- Barley
1. Cut
2. Dry

| Field | Tons |
| --- | --- |
| North | 12 |
| South | 9 |

### Notes
Rain came late.
"""
COMMENTED = MARKDOWN + "\nCheck this. {{comment: Is it so?}}\n"
CHART = "| Month | Wheat | Barley |\n| --- | --- | --- |\n| Jan | 12 | 9 |\n| Feb | 15 | 11 |"
PIE = "| Crop | Tons |\n| --- | --- |\n| Wheat | 27 |\n| Barley | 20 |"
JOIN = [{"op": "join_tables", "table": "Label"}]


def clean(folder: Path) -> None:
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Farm"
    document.sections[0].footer.paragraphs[0].text = "Internal"
    document.add_heading("First part", 1)
    document.add_paragraph("The first field was cut in July.")
    document.add_paragraph("Barley came next", style="List Bullet")
    document.add_heading("Tables", 1)
    table = document.add_table(rows=2, cols=2, style="Table Grid")
    for cell, text in zip(table._cells, ["Field", "Tons", "Label", ""], strict=True):
        cell.text = text
    document.add_paragraph()
    table = document.add_table(rows=1, cols=2, style="Table Grid")
    table.cell(0, 0).text = "South"
    document.add_heading("Second part", 1)
    document.add_paragraph("Rain came late in the second year.")
    document.add_picture(str(folder / "picture.png"), width=Inches(1))
    document.save(str(folder / NAME))


def paragraph_copy(source: Path) -> Path:
    """Exercise the unregistered copy API alongside the app's in-place tools."""
    from coscribe_docx import ParagraphReplacement

    from coscribe.tools.office.docx import edit_docx_copy, inspect_docx

    toolkit = DocxToolkit(source.parent)
    snapshot = inspect_docx(toolkit, source.name)
    [body] = [
        item for item in snapshot.paragraphs if item.text == "The first field was cut in July."
    ]
    [cell] = [item for item in snapshot.paragraphs if item.text == "South"]
    output = source.with_name("harvest.docx")
    edit_docx_copy(
        toolkit,
        source.name,
        output.name,
        snapshot.revision,
        [
            ParagraphReplacement(
                body.paragraph, "The first field was cut in July.", "Harvest:\tJune\n2026"
            ),
            ParagraphReplacement(cell.paragraph, "South", "South & East"),
        ],
    )
    return output


async def local_paragraph_copy(source: Path) -> Path:
    """A client must be able to repeat the app's edit from inspection alone."""
    output = source.with_name("local harvest.docx")
    digest = sha256(source.read_bytes()).hexdigest()
    requested = {
        "The first field was cut in July.": "Harvest:\tJune\n2026",
        "South": "South & East",
    }
    async with local_session(source.parent) as client:
        result = await client.call_tool("inspect_docx", {"path": source.name})
        assert not result.isError and result.structuredContent, result
        page = result.structuredContent
        assert page["revision"] == digest
        operations = [
            {"paragraph": p["paragraph"], "old_text": p["text"], "new_text": requested[p["text"]]}
            for p in page["paragraphs"]
            if p["text"] in requested
        ]
        assert len(operations) == 2
        edited = await client.call_tool(
            "edit_docx",
            {
                "path": source.name,
                "output": output.name,
                "revision": page["revision"],
                "operations": operations,
            },
        )
        assert not edited.isError and edited.structuredContent, edited
        saved = edited.structuredContent
        assert saved["source_revision"] == digest
        assert saved["revision"] == sha256(output.read_bytes()).hexdigest()
        assert saved["receipt"]["collateral"] == []
        readback = await client.call_tool("inspect_docx", {"path": saved["path"]})
        assert not readback.isError and readback.structuredContent, readback
        assert readback.structuredContent["revision"] == saved["revision"]
        assert [p["text"] for p in readback.structuredContent["paragraphs"]] == [
            requested.get(p["text"], p["text"]) for p in page["paragraphs"]
        ]
    return output


def registration_form(path: Path) -> None:
    """A native check box beside a sentence, a legacy field and a protected table cell."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Registration"
    doc.sections[0].footer.paragraphs[0].text = "Retain a copy"
    doc.add_heading("Open day", 1)
    consent = doc.add_paragraph("Contact by email ")
    consent._p.append(
        parse_xml(
            f'<w:sdt {nsdecls("w", "w14")}><w:sdtPr><w:alias w:val="Contact"/>'
            '<w:id w:val="101"/><w14:checkbox><w14:checked w14:val="0"/>'
            '<w14:checkedState w14:font="Segoe UI Symbol" w14:val="2611"/>'
            "</w14:checkbox></w:sdtPr><w:sdtContent><w:r><w:t>☐</w:t></w:r>"
            "</w:sdtContent></w:sdt>"
        )
    )
    consent.add_run(" (optional)").italic = True
    name = doc.add_paragraph("Your name ")
    name._p.extend(
        list(
            parse_xml(
                f'<w:p {nsdecls("w")}><w:r><w:fldChar w:fldCharType="begin"><w:ffData>'
                '<w:name w:val="Applicant"/><w:enabled/><w:calcOnExit w:val="0"/>'
                "<w:textInput/></w:ffData></w:fldChar></w:r>"
                '<w:r><w:instrText xml:space="preserve"> FORMTEXT </w:instrText></w:r>'
                '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
                "<w:r><w:rPr><w:b/></w:rPr><w:t>Lee</w:t></w:r>"
                '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
            )
        )
    )
    table = doc.add_table(rows=2, cols=2, style="Table Grid")
    for i, label in enumerate(("Team", "Approved by")):
        table.cell(i, 0).text = label
        field = (
            '<w:lock w:val="contentLocked"/><w:text/>'
            if i
            else (
                '<w:dropDownList w:lastValue="L"><w:listItem w:displayText="Lee" w:value="L"/>'
                '<w:listItem w:displayText="East" w:value="E"/></w:dropDownList>'
            )
        )
        table.cell(i, 1).paragraphs[0]._p.append(
            parse_xml(
                f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="{label}"/>'
                f'<w:id w:val="{102 + i}"/>{field}</w:sdtPr><w:sdtContent><w:r>'
                "<w:t>Lee</w:t></w:r></w:sdtContent></w:sdt>"
            )
        )
    doc.save(str(path))


async def form_copies(source: Path) -> tuple[Path, Path]:
    from dataclasses import asdict

    from coscribe_docx import FormAnswer

    from coscribe.tools.office.docx import fill_docx_form_copy, inspect_docx_form

    toolkit = DocxToolkit(source.parent)
    original = inspect_docx_form(toolkit, source.name)
    requested = [
        FormAnswer("Contact", False, True, "f1"),
        FormAnswer("Applicant", "Lee", "李 & Ada", "f2"),
        FormAnswer("Team", "Lee", "East", "f3"),
    ]
    host, local = source.with_name("app.docx"), source.with_name("local.docx")
    edited = fill_docx_form_copy(toolkit, source.name, host.name, original.revision, requested)
    async with local_session(source.parent) as client:
        response = await client.call_tool("inspect_docx_form", {"path": source.name})
        assert not response.isError and response.structuredContent, response
        page = response.structuredContent
        assert page["revision"] == original.revision
        assert [item["value"] for item in page["fields"]] == [False, "Lee", "Lee", "Lee"]
        assert page["fields"][2]["choices"] == ["Lee", "East"]
        assert "locked" in page["fields"][3]["reason"]
        filled = await client.call_tool(
            "fill_docx_form",
            {
                "path": source.name,
                "output": local.name,
                "revision": page["revision"],
                "operations": [asdict(answer) for answer in requested],
            },
        )
        assert not filled.isError and filled.structuredContent, filled
        result = filled.structuredContent
        assert result["receipt"] == edited.receipt and result["revision"] == edited.revision
        saved = await client.call_tool("inspect_docx_form", {"path": result["path"]})
        assert not saved.isError and saved.structuredContent, saved
        assert saved.structuredContent["revision"] == sha256(local.read_bytes()).hexdigest()
        assert [item["value"] for item in saved.structuredContent["fields"]] == [
            True,
            "李 & Ada",
            "East",
            "Lee",
        ]
    return host, local


def _paragraphs(path: Path) -> list[str]:
    """Body paragraphs of several words that stand in the document once."""
    texts = [paragraph.text for paragraph in Document(str(path)).paragraphs]
    count = Counter(texts)
    return [t for t in texts if count[t] == 1 and len(t.split(" ")) > 2 and t.isprintable()]


def _headings(path: Path) -> list[str]:
    found = [
        p.text
        for p in Document(str(path)).paragraphs
        if p.style is not None and (p.style.name or "").startswith("Heading") and p.text.strip()
    ]
    return [text for text in found if found.count(text) == 1]


def _on_text(name: str, tool: str, tracked: bool) -> Edit:
    def calls(path: Path) -> Iterator[Call]:
        if not (texts := _paragraphs(path)):
            return
        text = texts[0]
        first, _, rest = text.split(" ", 2)
        args = {
            "InsertDocumentText": {"text": " and more", "context_before": text},
            "DeleteDocumentText": {"text": text},
            "ReplaceDocumentText": {"find": text, "replace": f"{first} another {rest}"},
        }[tool]
        yield tool, {"path": NAME, "track_changes": tracked, **args}

    return Edit(name, calls)


def _after_text(name: str, tool: str, **args: object) -> Edit:
    def calls(path: Path) -> Iterator[Call]:
        for text in _paragraphs(path)[:1]:
            yield tool, {"path": NAME, "after_text": text, **args}

    return Edit(name, calls)


def _on_tracked(name: str, *calls_after: Callable[[Path], Call]) -> Edit:
    """Calls on a document with tracked and commented words."""

    def calls(path: Path) -> Iterator[Call]:
        texts = _paragraphs(path)
        if len(texts) < 2:
            return
        first, rest = texts[0].split(" ", 1)
        replaced = {"find": first, "replace": "Our", "context_after": f" {rest}"}
        inserted = {"text": " Indeed.", "context_before": texts[1]}
        comment = {"op": "comment", "on": texts[1], "text": "Is this so?"}
        yield "ReplaceDocumentText", {"path": NAME, **replaced}
        yield "InsertDocumentText", {"path": NAME, **inserted}
        yield "EditDocumentReview", {"path": NAME, "operations": [comment]}
        for call in calls_after:
            yield call(path)

    return Edit(name, calls)


def _settle(tool: str) -> Edit:
    return _on_tracked(tool, lambda _: (tool, {"path": NAME}))


def _review(name: str, *operations: dict[str, str]) -> Edit:
    """CHANGE and COMMENT stand for the ids of the first ones the file has by then."""

    def call(path: Path) -> Call:
        review = DocxToolkit(path.parent).read_docx_review(path=NAME)
        ids = {"CHANGE": review["changes"][0]["id"], "COMMENT": review["comments"][0]["id"]}
        done = [{key: ids.get(value, value) for key, value in op.items()} for op in operations]
        return "EditDocumentReview", {"path": NAME, "operations": done}

    return _on_tracked(name, call)


def _structure(name: str, *operations: dict[str, str], tracked: bool = False) -> Edit:
    def calls(path: Path) -> Iterator[Call]:
        headings, texts = _headings(path), _paragraphs(path)
        if len(headings) < 2 or not texts:
            return
        names = {"FIRST": headings[0], "LAST": headings[-1], "TEXT": texts[0]}
        done = [{k: names.get(v, v) for k, v in op.items()} for op in operations]
        args = {"path": NAME, "operations": done, "track_changes": tracked}
        yield "EditDocumentStructure", args

    return Edit(name, calls)


def _write(name: str, **args: object) -> Edit:
    call = ("WriteDocument", {"path": "new.docx", "content": COMMENTED, **args})
    return Edit(name, lambda _: iter([call]))


def _in_table(name: str, cell: str, call: Call) -> Edit:
    def calls(path: Path) -> Iterator[Call]:
        if cell in [c.text for table in Document(str(path)).tables for c in table._cells]:
            yield call

    return Edit(name, calls)


EDITS = [
    _write("write"),
    _write("write tracked", track_changes=True, page_size="a4", orientation="landscape"),
    _write("write Chinese", content="# 收成\n北田**更多**。\n- 小麦\n", language="zh-CN"),
    _write("write on a template", template_path=NAME),
    _write("write text on a template", template_path=NAME, content="# Report\n**All** is well.\n"),
    _write("write tracked on a template", template_path=NAME, track_changes=True),
    _on_text("insert text", "InsertDocumentText", False),
    _on_text("insert text tracked", "InsertDocumentText", True),
    _on_text("delete text", "DeleteDocumentText", False),
    _on_text("delete text tracked", "DeleteDocumentText", True),
    _on_text("replace text", "ReplaceDocumentText", False),
    _on_text("replace text tracked", "ReplaceDocumentText", True),
    *(
        _after_text(f"{kind} chart", "AddDocumentChart", chart_type=kind, data=data, title="Crops")
        for kind, data in (("bar", CHART), ("line", CHART), ("pie", PIE))
    ),
    _after_text("picture", "AddDocumentImage", image_path="picture.png", caption="The field"),
    _after_text("embedded file", "EmbedDocumentFile", file_path="data.csv"),
    _in_table(
        "embedded file in a cell",
        "Label",
        ("EmbedDocumentFile", {"path": NAME, "file_path": "data.csv", "in_cell_beside": "Label"}),
    ),
    _settle("AcceptTrackedChanges"),
    _settle("RejectTrackedChanges"),
    _review("accept one", {"op": "accept", "change": "CHANGE"}),
    _review("reject one", {"op": "reject", "change": "CHANGE"}),
    _review(
        "a comment thread",
        {"op": "reply", "comment": "COMMENT", "text": "It is."},
        {"op": "resolve", "comment": "COMMENT"},
    ),
    _review(
        "a comment opened again",
        {"op": "resolve", "comment": "COMMENT"},
        {"op": "reopen", "comment": "COMMENT"},
    ),
    _review("accept all", {"op": "accept_all"}),
    _review("reject all", {"op": "reject_all"}),
    _structure("insert at a paragraph", {"op": "insert", "content": MARKDOWN, "after": "TEXT"}),
    _structure(
        "insert tracked", {"op": "insert", "content": MARKDOWN, "before": "LAST"}, tracked=True
    ),
    _structure(
        "move a section", {"op": "move_section", "section": "FIRST", "after_section": "LAST"}
    ),
    _structure("delete a section", {"op": "delete_section", "section": "FIRST"}),
    _structure("delete tracked", {"op": "delete_section", "section": "FIRST"}, tracked=True),
    _in_table(
        "join tables", "South", ("EditDocumentStructure", {"path": NAME, "operations": JOIN})
    ),
]
