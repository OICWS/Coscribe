"""Writing markdown blocks into a python-docx document, and the structural edits of
`EditDocumentStructure`: insert blocks, move a section, delete a section, join a split table."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from coscribe_docx import LIST_MARKERS, Table, Unread, blocks, open_document, texts

from ..._known_fields import refuse_unknown_fields
from ..markdown_blocks import Block, parse_blocks
from ._fill import Form
from ._named_styles import ListStyles, heading_style
from ._section_headings import UnclearOutline, check_content_control_boundaries, paragraph_levels
from ._tables import join_tables
from ._xml import (
    _add_inline_runs,
    _add_toc,
    _ChangeIdCounter,
    _docx_body_font_pt,
    _fill_docx_table,
    _fill_toc,
    _mark_paragraph_deleted,
    _mark_paragraph_inserted,
    _section_at,
    _toc_result_paragraphs,
    _toc_starts,
)

_PLACES = ("after", "before", "after_section")
_FIELDS = {
    "insert": ("content", *_PLACES),
    "move_section": ("section", *_PLACES),
    "delete_section": ("section",),
    "join_tables": ("table",),
    "fill": ("place", "after", "value", "old"),
}
OPERATIONS = tuple(_FIELDS)


@dataclass
class Written:
    """What `add_blocks` appended: the new body children in order, the TOC paragraphs waiting
    to be filled, the headings written, and the comments to anchor."""

    elements: list[Any] = field(default_factory=list)
    tocs: list[Any] = field(default_factory=list)
    headings: list[tuple[int, str]] = field(default_factory=list)
    comments: list[tuple[Any, str]] = field(default_factory=list)


def _fold_page_breaks(blocks: list[Block]) -> list[Block]:
    """Each `[PAGEBREAK]` becomes a flag on the block after it, so no empty line opens the new page.
    A table or a contents list is no paragraph to carry it: an empty paragraph does, before it."""
    folded: list[Block] = []
    pending = False
    for block in blocks:
        if block.kind == "pagebreak":
            pending = True
            continue
        if pending:
            if block.kind in ("table", "toc"):
                folded.append(Block(kind="paragraph", new_page=True))
            else:
                block = replace(block, new_page=True)
            pending = False
        folded.append(block)
    return folded


def add_blocks(
    document: Any,
    content: str,
    change_author: str | None,
    change_ids: _ChangeIdCounter,
    *,
    section: Any = None,
    lists: ListStyles | None = None,
) -> Written:
    """Append `content` (the markdown subset) to the end of the body, as `WriteDocument` writes it.
    With `change_author`, every paragraph is a tracked insertion; tables never are. `section` is
    the one a table has to fit into, when the blocks are moved into another than the last. `lists`
    is given when the document's own text is gone by now."""
    from docx.shared import Pt

    body = document.element.body
    existing = set(body)
    written = Written()
    lists = lists or ListStyles(document)
    previous_kind = ""
    list_num = 0
    for block in _fold_page_breaks(parse_blocks(content)):
        paragraph = None
        if block.kind == "heading":
            style = heading_style(document, block.level, _docx_body_font_pt(document))
            paragraph = document.add_paragraph(style=style)
            _add_inline_runs(paragraph, block.text)
            written.headings.append((block.level, paragraph.text))
        elif block.kind in ("bullet", "number"):
            ordered = block.kind == "number"
            found = lists.get(ordered)
            paragraph = document.add_paragraph(style=found.style)
            _add_inline_runs(paragraph, block.text)
            if ordered and previous_kind != "number":
                list_num = lists.restarted(found.num_id)
            if ordered or found.unmarked:
                num_pr = paragraph._p.get_or_add_pPr().get_or_add_numPr()
                num_pr.get_or_add_numId().val = list_num if ordered else found.num_id
                if found.unmarked:
                    num_pr.get_or_add_ilvl().val = 0
        elif block.kind == "toc":
            written.tocs.append(_add_toc(document))
        elif block.kind == "table" and block.rows:
            if previous_kind == "table":
                # Word joins back-to-back tables into one.
                spacer = document.add_paragraph()
                if change_author is not None:
                    _mark_paragraph_inserted(spacer._p, change_author, change_ids)
            _fill_docx_table(document, block, section or _section_at(document))
        else:
            paragraph = document.add_paragraph()
            _add_inline_runs(paragraph, block.text)
            if previous_kind == "table":
                # A table has no space of its own below it.
                paragraph.paragraph_format.space_before = Pt(6)

        previous_kind = block.kind
        if paragraph is not None:
            _finish_paragraph(paragraph, block, written, change_author, change_ids)
    written.elements = [child for child in body if child not in existing]
    return written


def _finish_paragraph(
    paragraph: Any,
    block: Block,
    written: Written,
    change_author: str | None,
    change_ids: _ChangeIdCounter,
) -> None:
    """What a written paragraph gets after its text: a page break before it, a tracked insertion,
    a comment. A paragraph ending in a colon introduces what follows (a list, a table, a chart),
    so it keeps with it rather than end a page alone."""
    if block.new_page:
        paragraph._p.get_or_add_pPr().get_or_add_pageBreakBefore()
    if block.kind == "paragraph" and block.text.rstrip().endswith((":", "：")):
        paragraph._p.get_or_add_pPr().get_or_add_keepNext()
    if change_author is not None:
        _mark_paragraph_inserted(paragraph._p, change_author, change_ids)
    if block.comment:
        written.comments.append((paragraph._p, block.comment))


def finish_tocs(
    document: Any,
    toc_paragraphs: list[Any],
    headings: list[tuple[int, str]],
    change_author: str | None,
    change_ids: _ChangeIdCounter,
) -> bool:
    for toc_paragraph in toc_paragraphs:
        added = _fill_toc(document, toc_paragraph, headings)
        if change_author is not None:
            for entry in [toc_paragraph, *added]:
                _mark_paragraph_inserted(entry._p, change_author, change_ids)
    return bool(toc_paragraphs)


def _paragraphs(document: Any, *, strict: bool = False) -> list[tuple[Any, str, int | None]]:
    """Top-level paragraphs only: cached contents entries are not section boundaries."""
    from docx.oxml.ns import qn

    resolve = paragraph_levels(document)
    body = document.element.body
    toc_entries = _toc_result_paragraphs(body)
    rows: list[tuple[Any, str, int | None]] = []
    for element in body.iterchildren(qn("w:p")):
        text = "".join(t.text or "" for t in element.iter(qn("w:t"))).strip()
        try:
            level = None if element in toc_entries else resolve(element)
        except UnclearOutline:
            if strict:
                raise
            level = None  # A summary can omit an unknown heading; a section edit may not.
        rows.append((element, text, level))
    return rows


def _heading_levels(document: Any, *, strict: bool = False) -> dict[Any, int]:
    return {
        element: level
        for element, _, level in _paragraphs(document, strict=strict)
        if level is not None
    }


def _find(document: Any, text: str, what: str, *, heading: bool = False) -> Any:
    """The one top-level paragraph whose text is `text` (or, failing that, contains it), not
    counting a contents list's copies of headings."""
    wanted = text.strip()
    if not wanted:
        raise ValueError(f"{what} is empty")
    skipped = _toc_result_paragraphs(document.element.body)
    candidates = [
        (element, body)
        for element, body, level in _paragraphs(document, strict=heading)
        if element not in skipped and (not heading or level is not None)
    ]
    matches = [e for e, body in candidates if body == wanted] or [
        e for e, body in candidates if wanted in body
    ]
    kind = "heading" if heading else "paragraph"
    if not matches:
        raise ValueError(f"{what}: no {kind} reads {text!r}")
    if len(matches) > 1:
        raise ValueError(
            f"{what}: {len(matches)} {kind}s contain {text!r}; give more of the text so it "
            "names one"
        )
    return matches[0]


def _section(document: Any, heading_text: str, what: str) -> list[Any]:
    """The heading and every body element after it up to the next heading of the same or a
    higher level (or the end of the document)."""
    heading = _find(document, heading_text, what, heading=True)
    levels = _heading_levels(document, strict=True)
    level = levels[heading]
    children = [c for c in document.element.body if not c.tag.endswith("}sectPr")]
    start = children.index(heading)
    end = start + 1
    while end < len(children) and levels.get(children[end], 99) > level:
        end += 1
    section = children[start:end]
    if any(element.find(".//{*}sectPr") is not None for element in section):
        raise ValueError(
            f"{what}: the section {heading_text!r} holds a section break (a change of page "
            "layout), which this tool does not move or delete"
        )
    check_content_control_boundaries(document, section, level, f"{what}: section {heading_text!r}")
    return section


def _check_delete_bookmarks(section: list[Any], what: str) -> None:
    """A retained bookmark endpoint would no longer identify a valid Word range."""
    from docx.oxml.ns import qn

    def ids(tag: str) -> Counter[str | None]:
        return Counter(node.get(qn("w:id")) for block in section for node in block.iter(qn(tag)))

    if ids("w:bookmarkStart") != ids("w:bookmarkEnd"):
        raise ValueError(f"{what}: deleting this section would split a bookmark; no file was saved")


def _check_moved_ranges(section: list[Any], what: str) -> None:
    """A bookmark, a comment's words or a field that is partly in the section would end before it
    begins, or cover other text, once the section stands elsewhere."""
    from docx.oxml.ns import qn

    for kind, start, end in (
        ("a bookmark", "bookmarkStart", "bookmarkEnd"),
        ("the words of a comment", "commentRangeStart", "commentRangeEnd"),
    ):
        ids = [
            Counter(node.get(qn("w:id")) for block in section for node in block.iter(qn(tag)))
            for tag in (f"w:{start}", f"w:{end}")
        ]
        if ids[0] != ids[1]:
            raise ValueError(f"{what}: {kind} is only partly in this section; no file was saved")
    marks = Counter(
        node.get(qn("w:fldCharType")) for block in section for node in block.iter(qn("w:fldChar"))
    )
    if marks["begin"] != marks["end"]:
        raise ValueError(f"{what}: a field is only partly in this section; no file was saved")


def _anchor(document: Any, operation: dict[str, str], what: str) -> tuple[Any, bool]:
    """The body element named as the place, and whether the place is before it."""
    given = [key for key in _PLACES if operation.get(key)]
    if len(given) != 1:
        raise ValueError(f"{what}: give exactly one of {', '.join(_PLACES)}")
    key = given[0]
    if key == "after_section":
        anchor = _section(document, operation[key], what)[-1]
    else:
        anchor = _find(document, operation[key], what)
    return anchor, key == "before"


def _place(anchor: Any, before: bool, what: str, elements: list[Any]) -> None:
    if anchor in elements:
        raise ValueError(f"{what}: the place named is inside what is being moved")
    if before:
        for element in elements:
            anchor.addprevious(element)
        return
    for element in elements:
        anchor.addnext(element)
        anchor = element


def _part_tables(elements: list[Any]) -> None:
    """An empty paragraph where a new table meets an existing one: Word joins them otherwise."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    table = qn("w:tbl")
    above, below = elements[0].getprevious(), elements[-1].getnext()
    if elements[0].tag == table and above is not None and above.tag == table:
        elements[0].addprevious(OxmlElement("w:p"))
    if elements[-1].tag == table and below is not None and below.tag == table:
        elements[-1].addnext(OxmlElement("w:p"))


def _match_table_style(document: Any, new_elements: list[Any]) -> None:
    """New tables take the style of the document's first existing table, so they look like
    the user's own."""
    from docx.oxml.ns import qn

    new = {e for e in new_elements if e.tag == qn("w:tbl")}
    for table in document.element.body.iter(qn("w:tbl")):
        if table in new:
            continue
        style = table.find(f"{qn('w:tblPr')}/{qn('w:tblStyle')}")
        if style is None:
            return
        for element in new:
            element.find(f"{qn('w:tblPr')}/{qn('w:tblStyle')}").set(
                qn("w:val"), style.get(qn("w:val"))
            )
            # The user's table style decides how its header row looks, as it does for theirs.
            first_row = element.find(qn("w:tr"))
            for bold in list(first_row.iter(qn("w:b"))) if first_row is not None else []:
                bold.getparent().remove(bold)
        return


_CONTENTS_TITLES = {"contents", "table of contents", "目录", "目 录", "目錄"}


def _title_tocs(document: Any, written: Written, *, named: bool = False) -> None:
    """A heading written right above a contents list is its title: Word's "TOC Heading" style
    looks like a heading but stays out of the list. With `named`, only a heading that reads
    like one ("Contents", "目录"); a document's own title can sit above its list too."""
    from docx.oxml.ns import qn

    title = next((s for s in document.styles if s.name == "TOC Heading"), None)
    if title is None:
        return
    toc_elements = {e for e in written.elements if e.find(f".//{qn('w:instrText')}") is not None}
    levels = _heading_levels(document)
    for element, following in zip(written.elements, written.elements[1:], strict=False):
        if element in levels and following in toc_elements:
            text = "".join(t.text or "" for t in element.iter(qn("w:t")))
            if named and text.strip().lower() not in _CONTENTS_TITLES:
                continue
            element.find(f"{qn('w:pPr')}/{qn('w:pStyle')}").set(qn("w:val"), title.style_id)
            entry = (levels[element], text)
            if entry in written.headings:
                written.headings.remove(entry)


def _said(story: Iterable[Any]) -> str:
    """All its text on one line, also that in tables, content controls and text boxes."""
    lines = (line.strip() for text in texts(story) for line in text.text.splitlines())
    return " / ".join(filter(None, lines))


def summary(document: Any) -> dict[str, object]:
    """What the edited document holds, so the caller can check the result without opening it:
    its headings in order, its tables and pictures, its header and footer, its contents list."""
    from docx.oxml.ns import qn

    body = document.element.body
    skipped = _toc_result_paragraphs(body)
    section = document.sections[0]
    return {
        "headings": [
            f"{'#' * level} {text}"
            for element, text, level in _paragraphs(document)
            if level is not None and element not in skipped
        ],
        "tables": len(list(body.iterchildren(qn("w:tbl")))),
        "pictures": len(list(body.iter(qn("w:drawing")))),
        "contents_list": bool(_toc_starts(body)),
        "header": _said(blocks(section.header._element)),
        "footer": _said(blocks(section.footer._element)),
    }


def describe(document: Any, data: bytes) -> str:
    """The document's structure as text: one line per top-level block in order (a paragraph's
    style and the start of its text, a table's size, style and first row, a picture's size, a
    contents list, a section break), then each section's page, header and footer, and the notes.
    What the markdown view leaves out, for checking a document before and after an edit. First
    what the document (`data`) shows that is not read here."""
    from docx.oxml.ns import qn

    from ._tables import is_blank

    def cut(text: str, length: int = 70) -> str:
        return text if len(text) <= length else text[: length - 1] + "…"

    body = document.element.body
    names = {style.style_id: style.name or "" for style in document.styles}
    default = document.styles.default(1).name
    toc_starts, toc_entries = _toc_starts(body), _toc_result_paragraphs(body)
    lines: list[str] = []
    for block in blocks(body):
        child = block.element
        if isinstance(block, Unread):
            lines.append(f"{block.what} (not read)")
            continue
        if isinstance(block, Table):
            rows = block.rows
            columns = max((len(row) for row in rows), default=0)
            style = child.find(f"{qn('w:tblPr')}/{qn('w:tblStyle')}")
            name = names.get(style.get(qn("w:val")), "") if style is not None else "no style"
            first = " | ".join(_said(cell.blocks) for cell in (rows[0] if rows else []))
            line = f"table {len(rows)}x{columns} [{name}]: {cut(first)}"
            if child.find(f"{qn('w:tblPr')}/{qn('w:tblpPr')}") is not None:
                line += " (floats beside the text)"
            before = child.getprevious()
            while before is not None and is_blank(before):
                before = before.getprevious()
            if before is not None and before.tag == qn("w:tbl"):
                line += (
                    " (follows the table above directly; if the two are one table shown in two "
                    "pieces, EditDocumentStructure's join_tables joins them)"
                )
            lines.append(line)
            continue
        # The field's first paragraph is also its first entry, so it is looked at first.
        if child in toc_starts:
            count = sum(1 for e in toc_entries if e.getparent() is child.getparent())
            lines.append(f"contents list ({count} entries)")
            continue
        if child in toc_entries:
            continue
        style = child.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
        name = names.get(style.get(qn("w:val")), "") if style is not None else default
        text = _said([block])
        line = f"[{name}] {cut(text)}" if text else f"[{name}] (empty)"
        for extent in child.iter(
            "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"
        ):
            width, height = (int(extent.get(k, "0")) / 360000 for k in ("cx", "cy"))
            line += f" + picture {width:.1f}x{height:.1f} cm"
        if (
            child.find(f".//{qn('w:ins')}") is not None
            or child.find(f".//{qn('w:del')}") is not None
        ):
            line += " (tracked changes)"
        if child.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None:
            line += " -- section break"
        lines.append(line)
    for number, section in enumerate(document.sections, start=1):
        width = (section.page_width or 0) / 360000
        height = (section.page_height or 0) / 360000
        lines.append(
            f"section {number}: page {width:.1f}x{height:.1f} cm; "
            f"header: {_said(blocks(section.header._element)) or '(none)'}; "
            f"footer: {_said(blocks(section.footer._element)) or '(none)'}"
        )
    opened = open_document(data)
    notes = [(name, story) for name, story in opened.stories if "note" in name]
    lines += [f"{name}: {cut(_said(blocks(story)))}" for name, story in notes]
    if unread := [name for name in opened.unread() if name != LIST_MARKERS]:
        lines.insert(0, f"not read: {', '.join(unread)}")
    return "\n".join(lines)


def _insert(
    document: Any,
    operation: dict[str, str],
    what: str,
    change_author: str | None,
    change_ids: _ChangeIdCounter,
) -> Written:
    content = operation.get("content", "")
    if not content.strip():
        raise ValueError(f"{what}: content is empty")
    if "{{comment:" in content:
        raise ValueError(f"{what}: comments are not supported here; use WriteDocument")
    # Found first: once written, the new blocks are part of the document's last section.
    anchor, before = _anchor(document, operation, what)
    section = _section_at(document, anchor, before=before)
    written = add_blocks(document, content, change_author, change_ids, section=section)
    _match_table_style(document, written.elements)
    _title_tocs(document, written)
    _place(anchor, before, what, written.elements)
    if written.elements:
        _part_tables(written.elements)
    return written


def _bind_fills(
    document: Any, operations: list[dict[str, str]], change_author: str | None
) -> dict[int, Callable[[], str]]:
    """Every fill by its number, bound to its place before another operation moves anything."""
    named = {n: op for n, op in enumerate(operations, start=1) if op.get("op") == "fill"}
    if named and change_author is not None:
        raise ValueError("fill can't be tracked: Word keeps no old answer. Use no track_changes")
    form = Form(document) if named else None
    fills: dict[int, Callable[[], str]] = {}
    places: set[str] = set()
    for number, operation in named.items():
        what = f"operation {number} (fill)"
        refuse_unknown_fields(operation, {"op", *_FIELDS["fill"]}, what)
        assert form is not None
        named_place = operation.get("place") or operation.get("after") or ""
        if named_place.strip().lower() in places:
            raise ValueError(f"{what}: {named_place!r} is filled twice")
        places.add(named_place.strip().lower())
        fills[number] = form.bind(operation, what)
    return fills


def apply_operations(
    document: Any,
    operations: list[dict[str, str]],
    change_author: str | None,
    change_ids: _ChangeIdCounter,
) -> list[str]:
    """Apply `operations` in order; returns one line per operation saying what it did."""
    done: list[str] = []
    tocs: list[Any] = []
    fills = _bind_fills(document, operations, change_author)
    for number, operation in enumerate(operations, start=1):
        op = operation.get("op", "")
        what = f"operation {number} ({op or 'no op'})"
        if op == "fill":
            done.append(f"{what}: {fills[number]()}")
            continue
        if op not in OPERATIONS:
            raise ValueError(f"{what}: op must be one of {', '.join(OPERATIONS)}")
        refuse_unknown_fields(operation, {"op", *_FIELDS[op]}, what)
        if op == "insert":
            written = _insert(document, operation, what, change_author, change_ids)
            tocs += written.tocs
            done.append(f"{what}: inserted {len(written.elements)} block(s)")
        elif op == "join_tables":
            if change_author is not None:
                raise ValueError(
                    f"{what}: joining tables can't be tracked; join without track_changes"
                )
            done.append(join_tables(document, operation.get("table", ""), what))
        elif op == "move_section":
            if change_author is not None:
                raise ValueError(
                    f"{what}: a move can't be tracked (Word records it as moveFrom/moveTo, "
                    "which this tool doesn't write); move without track_changes"
                )
            section = _section(document, operation.get("section", ""), what)
            _check_moved_ranges(section, what)
            _place(*_anchor(document, operation, what), what, section)
            done.append(f"{what}: moved {len(section)} block(s)")
        else:
            section = _section(document, operation.get("section", ""), what)
            _check_delete_bookmarks(section, what)
            if change_author is None:
                for element in section:
                    element.getparent().remove(element)
            elif any(not element.tag.endswith("}p") for element in section):
                raise ValueError(
                    f"{what}: the section holds a table, which can't be deleted as a tracked "
                    "change; delete it without track_changes"
                )
            else:
                for element in section:
                    _mark_paragraph_deleted(element, change_author, change_ids)
            done.append(f"{what}: deleted {len(section)} block(s)")
    if tocs:
        skipped = _toc_result_paragraphs(document.element.body)
        headings = [
            (level, body)
            for element, body, level in _paragraphs(document)
            if level is not None and element not in skipped
        ]
        finish_tocs(document, tocs, headings, change_author, change_ids)
    return done
