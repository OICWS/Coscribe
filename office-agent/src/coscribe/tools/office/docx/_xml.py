"""Hand-built OOXML helpers for the docx writer and the tracked-change tools."""

from __future__ import annotations

import random
import re
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from itertools import count
from typing import Any

from ..._native_docx_tracks import _constants as _tracks_constants
from ..._native_docx_tracks.spans import Plan
from ..._native_docx_tracks.tracks import TracksMixin
from ..markdown_blocks import Block, parse_inline_spans
from ..table_layout import _numeric_columns, _table_layout
from ._named_styles import body_style, table_grid
from ._style import TABLE_STYLE_ID, is_total_row, set_table_look

_MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_MC_IGNORABLE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable"

_PAGE_SIZES_EMU: dict[str, tuple[int, int]] = {
    # (width, height) in EMU, portrait orientation, at python-docx's own
    # 914400-EMU-per-inch convention -- Inches()/Mm() both just multiply
    # into this unit, using raw EMU here avoids importing docx.shared at
    # module level (kept a lazy, function-local import like every other
    # `docx` usage in this file, see the module docstring).
    "letter": (7772400, 10058400),  # 8.5in x 11in
    "legal": (7772400, 12801600),  # 8.5in x 14in
    "a4": (7560310, 10692130),  # 210mm x 297mm
    "a3": (10692130, 15120620),  # 297mm x 420mm
}


def _docx_body_font_pt(document: Any) -> float:
    from docx.oxml.ns import qn

    size = body_style(document).font.size
    if size is not None:
        return float(size.pt)
    defaults = document.styles.element.find(qn("w:docDefaults"))
    if defaults is not None:
        for element in defaults.iter(qn("w:sz")):
            value = element.get(qn("w:val"))
            if value and value.isdigit():
                return int(value) / 2
    return 11.0


def _house_table_style(document: Any) -> Any:
    for style in document.styles:
        if style.style_id == TABLE_STYLE_ID:
            return style
    return None


def _fill_docx_table(
    document: Any,
    block: Block,
    section: Any,
    fill: Callable[[Any, int, int, int], None] | None = None,
) -> None:
    """`fill` writes a cell's own content, given its paragraph, row, column and width in EMU; the
    words in `block` then only size and align the columns."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.shared import Pt

    rows = block.rows
    n_cols = max(len(row) for row in rows)
    table = document.add_table(rows=len(rows), cols=n_cols)
    house_style = _house_table_style(document)
    table.style = house_style or table_grid(document)
    body_size = _docx_body_font_pt(document)
    # 10 and 9 pt are 五号/小五, the usual sizes of a Chinese report's tables.
    sizes = [body_size] + [size for size in (10.0, 9.0) if size < body_size]
    column = _text_column_emu(section)
    font_size, widths = _table_layout(
        rows, 432.0 if column is None else column / 12700, sizes, padding=12.0, header=block.header
    )
    numeric = _numeric_columns(rows, block.header)
    for column, width in zip(table.columns, widths, strict=True):
        column.width = Pt(width)
    # table.cell(r, c) rebuilds the whole cell grid on every call, so
    # filling a table that way is quadratic: 400 rows took 36 s and 1,500
    # never finished. Build the grid once.
    cells = table._cells
    for row_index, row in enumerate(rows):
        is_header = block.header and row_index == 0
        for col_index in range(n_cols):
            cell_text = row[col_index] if col_index < len(row) else ""
            cell = cells[row_index * n_cols + col_index]
            # Word lays a table out from each cell's own width, LibreOffice
            # from the grid's; both are set so the two agree.
            cell.width = Pt(widths[col_index])
            paragraph = cell.paragraphs[0]
            if fill is not None:
                fill(paragraph, row_index, col_index, int(cell.width))
            else:
                _add_inline_runs(paragraph, cell_text)
            for run in paragraph.runs:
                if is_header:
                    run.bold = True
                if font_size != body_size:
                    run.font.size = Pt(font_size)
            if numeric[col_index]:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    first_tr = table.rows[0]._tr
    if house_style is not None:
        last_row = len(rows) > 2 and is_total_row(rows[-1])
        set_table_look(first_tr.getparent(), first_row=block.header, last_row=last_row)
    if block.header:
        tr_pr = first_tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:tblHeader"))


def _add_inline_runs(paragraph: Any, text: str) -> None:
    """Add ``text`` to a python-docx paragraph as one run per ``parse_inline_spans`` piece:
    bold and italic as such, code in a monospace font on a grey ground, a link as a link Word
    opens."""
    for span in parse_inline_spans(text):
        if span.link is not None:
            _add_hyperlink(paragraph, span.text, span.link)
            continue
        run = paragraph.add_run(span.text)
        if span.bold:
            run.bold = True
        if span.italic:
            run.italic = True
        if span.code:
            _code_look(run)


def _code_look(run: Any) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    properties = run._r.get_or_add_rPr()
    fonts = OxmlElement("w:rFonts")
    for side in ("w:ascii", "w:hAnsi", "w:cs"):
        fonts.set(qn(side), "Consolas")
    properties.insert(0, fonts)
    shading = OxmlElement("w:shd")
    for name, value in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", "F2F2F2")):
        shading.set(qn(name), value)
    # rPr is a sequence: shd comes after everything add_run or bold/italic put there.
    properties.append(shading)


def _add_hyperlink(paragraph: Any, text: str, url: str) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    link = OxmlElement("w:hyperlink")
    target = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link.set(qn("r:id"), target)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    properties.extend([color, underline])
    run.append(properties)
    # Use the same Word break handling as an ordinary run.
    run.text = text
    link.append(run)
    paragraph._p.append(link)


def _keep_page_frame(document: Any) -> None:
    """Give the last section the headers and footers it takes from the sections before it,
    which go with the template's text. One it has of its own, a blank one too, stays."""
    from copy import deepcopy

    from docx.oxml.ns import qn

    *earlier, last = [section._sectPr for section in document.sections]
    kinds = (qn("w:headerReference"), qn("w:footerReference"))
    inherited = {
        (reference.tag, reference.get(qn("w:type"))): reference
        for section in [*earlier, last]
        for reference in section.iterchildren(*kinds)
    }
    for reference in reversed([r for r in inherited.values() if r.getparent() is not last]):
        last.insert(0, deepcopy(reference))


def _clear_body(document: Any) -> None:
    """Remove every existing paragraph/table/etc. from a loaded template's
    body, keeping only ``sectPr`` (section properties: page size, margins)
    -- verified empirically that removing it too breaks the document, and
    that removing everything else and re-adding new content afterward
    round-trips cleanly through python-docx."""
    _keep_page_frame(document)
    for child in list(document.element.body):
        if not child.tag.endswith("}sectPr"):
            document.element.body.remove(child)


def _mark_body_deleted(document: Any, author: str, change_ids: _ChangeIdCounter) -> None:
    """Template-editing + ``track_changes=True`` variant of ``_clear_body``:
    instead of silently discarding the template's existing paragraphs,
    wrap each one's runs in ``<w:del>``/``<w:delText>`` and mark its
    paragraph mark deleted too, so Word shows the old content as a
    reviewable tracked deletion rather than making it vanish outright.
    Keeps ``sectPr`` like ``_clear_body``. Tables in the template are still
    removed outright (documented v1 scope limit -- table-level tracked
    deletion needs cell/row markup this tool doesn't generate)."""
    for child in list(document.element.body):
        if child.tag.endswith("}sectPr"):
            continue
        if child.tag.endswith("}p"):
            _mark_paragraph_deleted(child, author, change_ids)
        else:
            document.element.body.remove(child)


_TOC_INSTRUCTION = 'TOC \\o "1-3" \\h \\z \\u'
_TOC_EMPTY_RESULT = "No table of contents entries found."


def _add_toc(document: Any) -> Any:
    """Insert a Word TOC field at the current end of the document with an
    empty result -- python-docx has no native TOC API, this is the standard
    raw-OXML field-code recipe (fldChar begin/separate/end + instrText). The
    result stays empty here because headings written after the marker are
    not known yet; ``_fill_toc`` writes it once the whole body exists."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    paragraph = document.add_paragraph()
    code_run = paragraph.add_run()._r
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = _TOC_INSTRUCTION
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    code_run.append(begin)
    code_run.append(instr)
    code_run.append(separate)

    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    paragraph.add_run()._r.append(end)
    return paragraph


def _toc_levels(instruction: str) -> tuple[int, int]:
    match = re.search(r'\\o\s+"(\d)-(\d)"', instruction)
    if match is None:
        return 1, 9
    return int(match.group(1)), int(match.group(2))


def _toc_style(document: Any, level: int) -> Any:
    """The template's own ``toc N`` style, else Word's built-in definition of
    it added to the document: Word matches built-in styles by name, so its own
    field update on open keeps the same style. The id only has to be unique;
    a template may already use ``TOC1`` for a style of another name."""
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml.ns import qn
    from docx.shared import Pt, Twips

    name = f"toc {level}"
    used_ids = set()
    for style in document.styles:
        used_ids.add(style.style_id)
        if style.type != WD_STYLE_TYPE.PARAGRAPH:
            continue
        given = (style.name or "").lower()
        if given == name or (
            style.style_id == f"TOC{level}" and given.replace(" ", "") == f"toc{level}"
        ):
            return style
    style_id = f"TOC{level}"
    suffix = 1
    while style_id in used_ids:
        suffix += 1
        style_id = f"TOC{level}_{suffix}"
    style = document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    # A custom style named like a built-in one is a different style to Word.
    style.element.attrib.pop(qn("w:customStyle"), None)
    style.style_id = style_id
    style.base_style = body_style(document)
    style.next_paragraph_style = body_style(document)
    style.priority = 39
    style.unhide_when_used = True
    style.paragraph_format.space_after = Pt(5)
    if level > 1:
        style.paragraph_format.left_indent = Twips(220 * (level - 1))
    return style


def _fill_toc(document: Any, toc_paragraph: Any, headings: list[tuple[int, str]]) -> list[Any]:
    """Write the result of an ``_add_toc`` field: one paragraph per heading in
    the field's ``\\o`` level range, without page numbers -- only Word can
    paginate. Not ``updateFields``: it makes Word ask, on every open, whether
    to update fields that may refer to other files. The result is shown as
    written, and Word's own Update field adds the numbers.
    Returns the paragraphs added after ``toc_paragraph``."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    p_element = toc_paragraph._p
    instruction = "".join(el.text or "" for el in p_element.iter(qn("w:instrText")))
    low, high = _toc_levels(instruction)
    entries = [
        (level, text.strip()) for level, text in headings if low <= level <= high and text.strip()
    ]

    end_run = p_element.findall(qn("w:r"))[-1]
    p_element.remove(end_run)
    if not entries:
        toc_paragraph.add_run(_TOC_EMPTY_RESULT)
        p_element.append(end_run)
        return []

    first_level, first_text = entries[0]
    toc_paragraph.style = _toc_style(document, first_level)
    toc_paragraph.add_run(first_text)
    added: list[Any] = []
    previous = p_element
    for level, text in entries[1:]:
        new_element = OxmlElement("w:p")
        previous.addnext(new_element)
        paragraph = Paragraph(new_element, toc_paragraph._parent)
        paragraph.style = _toc_style(document, level)
        paragraph.add_run(text)
        added.append(paragraph)
        previous = new_element
    previous.append(end_run)
    return added


def _toc_starts(body: Any) -> set[Any]:
    """The paragraphs a contents list begins in."""
    return _toc_paragraphs(body)[0]


def _toc_result_paragraphs(body: Any) -> set[Any]:
    """Every paragraph holding text of a TOC field's result. That result
    repeats each heading's text, so a lookup of a heading by its text must
    not count these copies. The set holds the elements themselves, not their
    ``id()``: lxml reuses a proxy only while something references it."""
    return _toc_paragraphs(body)[1]


def _toc_paragraphs(body: Any) -> tuple[set[Any], set[Any]]:
    from docx.oxml.ns import qn

    fld_char, instr_text, simple = qn("w:fldChar"), qn("w:instrText"), qn("w:fldSimple")
    # One entry per open field: [the paragraph it begins in, its instruction, past its separator].
    fields: list[list[Any]] = []
    starts: set[Any] = set()
    inside: set[Any] = set()

    def is_toc(instruction: str) -> bool:
        # Any other field can name a bookmark such as STOCK.
        return (instruction.split() or [""])[0].upper() == "TOC"

    for element in body.iter(fld_char, instr_text, simple, qn("w:t"), qn("w:delText")):
        paragraph = next(element.iterancestors(qn("w:p")), None)
        if element.tag == fld_char:
            kind = element.get(qn("w:fldCharType"))
            if kind == "begin":
                fields.append([paragraph, "", False])
            elif kind == "separate" and fields:
                fields[-1][2] = True
            elif kind == "end" and fields:
                fields.pop()
        elif element.tag == instr_text:
            if fields and not fields[-1][2]:
                fields[-1][1] += element.text or ""
                if is_toc(fields[-1][1]):
                    starts.add(fields[-1][0])
        elif element.tag == simple:
            if is_toc(element.get(qn("w:instr"), "")):
                starts.add(paragraph)
                inside.add(paragraph)
        elif paragraph is not None and any(past and is_toc(said) for _, said, past in fields):
            inside.add(paragraph)
    return starts - {None}, inside - {None}


def _apply_page_setup(document: Any, page_size: str, orientation: str) -> None:
    """Set page width/height/orientation on every section -- python-docx
    exposes this natively (``section.page_width``/``page_height``/
    ``orientation``), it's just never been wired into ``WriteDocument`` before
    now. Empty ``page_size``/``orientation`` leaves that axis at whatever
    the blank document or template already has."""
    from docx.enum.section import WD_ORIENT
    from docx.shared import Emu

    if page_size:
        key = page_size.strip().lower()
        if key not in _PAGE_SIZES_EMU:
            raise ValueError(
                f"Unknown page_size {page_size!r}. Supported: {', '.join(sorted(_PAGE_SIZES_EMU))}"
            )
    if orientation:
        orientation_key = orientation.strip().lower()
        if orientation_key not in ("portrait", "landscape"):
            raise ValueError(f"Unknown orientation {orientation!r}. Use 'portrait' or 'landscape'.")
    else:
        orientation_key = ""

    for section in document.sections:
        width, height = (
            _PAGE_SIZES_EMU[page_size.strip().lower()]
            if page_size
            else (section.page_width, section.page_height)
        )
        if orientation_key == "landscape":
            width, height = max(width, height), min(width, height)
            section.orientation = WD_ORIENT.LANDSCAPE
        elif orientation_key == "portrait":
            width, height = min(width, height), max(width, height)
            section.orientation = WD_ORIENT.PORTRAIT
        elif page_size and section.orientation == WD_ORIENT.LANDSCAPE:
            # Paper presets are portrait; keep this section's inherited direction.
            width, height = height, width
        section.page_width = Emu(int(width))
        section.page_height = Emu(int(height))


class _ChangeIdCounter:
    """The ``w:id`` of every tracked change one call writes: Word needs them to differ from
    each other and from those already in the document, whose own changes would otherwise be
    accepted or rejected along with these."""

    def __init__(self, ids: Iterator[int] | None = None) -> None:
        self._ids = ids or count()

    @classmethod
    def after(cls, document: Any) -> _ChangeIdCounter:
        return cls(_tracks_constants.unused_ids(document.element))

    def next(self) -> int:
        return next(self._ids)


def _tracked(tag: str, author: str, change_ids: _ChangeIdCounter) -> Any:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    element = OxmlElement(tag)
    element.set(qn("w:id"), str(change_ids.next()))
    element.set(qn("w:author"), author)
    element.set(qn("w:date"), datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return element


def _own_runs(paragraph_element: Any) -> list[Any]:
    """The paragraph's runs, also those in a link or a content control: a change can't be
    marked around these, only inside them. A run already marked as deleted, one that only
    holds a comment's place, and the runs of a text box are left out."""
    from docx.oxml.ns import qn

    gone = {qn("w:del"), qn("w:moveFrom")}
    runs = []
    for run in paragraph_element.iter(qn("w:r")):
        around = []
        for ancestor in run.iterancestors():
            if ancestor is paragraph_element:
                break
            around.append(ancestor.tag)
        held = {child.tag for child in run} - {qn("w:rPr")}
        if held and held != {qn("w:commentReference")} and not gone & {*around}:
            if qn("w:p") not in around:
                runs.append(run)
    return runs


def _wrap_runs(runs: list[Any], tag: str, author: str, change_ids: _ChangeIdCounter) -> None:
    """Mark the runs, those that follow each other directly as one change."""
    wrapper = None
    for run in runs:
        if wrapper is None or wrapper.getnext() is not run:
            wrapper = _tracked(tag, author, change_ids)
            run.addprevious(wrapper)
        wrapper.append(run)


def _paragraph_mark_properties(paragraph_element: Any) -> Any:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    p_pr = paragraph_element.get_or_add_pPr()
    r_pr = p_pr.find(qn("w:rPr"))
    if r_pr is None:
        r_pr = OxmlElement("w:rPr")
        p_pr.insert_element_before(r_pr, "w:sectPr", "w:pPrChange")
    return r_pr


def _mark_paragraph_deleted(
    paragraph_element: Any, author: str, change_ids: _ChangeIdCounter
) -> None:
    """Mark all the paragraph holds and its end as deleted, so that accepting the change removes
    the paragraph and rejecting it brings everything back."""
    from docx.oxml.ns import qn

    if next(paragraph_element.iter(f"{_MATH}oMath"), None) is not None:
        raise ValueError(
            "a paragraph to delete holds an equation, which can't be deleted as a tracked "
            "change; do it without track_changes"
        )
    r_pr = _paragraph_mark_properties(paragraph_element)
    if r_pr.find(qn("w:del")) is None:
        # The schema has an insertion's mark before a deletion's.
        r_pr.insert(
            1 if r_pr.find(qn("w:ins")) is not None else 0, _tracked("w:del", author, change_ids)
        )
    runs = _own_runs(paragraph_element)
    for run in runs:
        for kind, deleted in (("w:t", "w:delText"), ("w:instrText", "w:delInstrText")):
            for text_element in run.findall(qn(kind)):
                text_element.tag = qn(deleted)
                text_element.set(qn("xml:space"), "preserve")
    _wrap_runs(runs, "w:del", author, change_ids)


def _mark_paragraph_inserted(
    paragraph_element: Any, author: str, change_ids: _ChangeIdCounter
) -> None:
    """Track the paragraph end too, so rejecting the text doesn't leave a blank line."""
    from docx.oxml.ns import qn

    runs = _own_runs(paragraph_element)
    if not runs:  # An empty spacer keeps adjacent tables separate.
        return
    _wrap_runs(runs, "w:ins", author, change_ids)
    r_pr = _paragraph_mark_properties(paragraph_element)
    if r_pr.find(qn("w:ins")) is None:
        r_pr.insert(0, _tracked("w:ins", author, change_ids))


def _new_comment_anchor(paragraph_element: Any, comment_id: str) -> None:
    """Wrap the whole paragraph in ``<w:commentRangeStart>``/
    ``<w:commentRangeEnd>`` + append the ``<w:commentReference>`` run, so
    the comment (written separately to ``comments.xml``) anchors to this
    entire paragraph/bullet/heading. No sub-paragraph anchor in this tool's
    v1 -- a comment always spans the whole block it's attached to."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    start = OxmlElement("w:commentRangeStart")
    start.set(qn("w:id"), comment_id)
    p_pr = paragraph_element.find(qn("w:pPr"))
    paragraph_element.insert(1 if p_pr is not None else 0, start)

    end = OxmlElement("w:commentRangeEnd")
    end.set(qn("w:id"), comment_id)
    paragraph_element.append(end)

    ref_run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    r_style = OxmlElement("w:rStyle")
    r_style.set(qn("w:val"), "CommentReference")
    r_pr.append(r_style)
    ref_run.append(r_pr)
    comment_ref = OxmlElement("w:commentReference")
    comment_ref.set(qn("w:id"), comment_id)
    ref_run.append(comment_ref)
    paragraph_element.append(ref_run)


def _declare_w14(document_element: Any) -> None:
    """Bind ``w14`` on the root in place, since python-docx holds the element.

    Setting an attribute is what binds it: ``cleanup_namespaces`` and moving the content to a
    new root both merge a prefix that only an attribute value names, such as
    ``Requires="wps"``, into another prefix for the same namespace."""
    from lxml import etree

    if document_element.nsmap.get("w14") == _tracks_constants.W14.strip("{}"):
        return
    etree.register_namespace("w14", _tracks_constants.W14.strip("{}"))
    document_element.set(f"{_tracks_constants.W14}paraId", "")
    del document_element.attrib[f"{_tracks_constants.W14}paraId"]


def _ensure_para_ids(document_element: Any) -> None:
    """Assign a ``w14:paraId`` to every ``<w:p>`` that doesn't already have
    one. ``_native_docx_tracks.tracks.TracksMixin``'s whole paragraph-lookup
    contract is keyed on this attribute -- real Word always sets it, but
    ``python-docx`` never does, so a freshly-written or freshly-edited
    document needs it backfilled before any tracked-change tool can address
    a paragraph. ``w14`` is a Word 2010+ extension namespace, not part of
    the base ``wml.xsd``, so this also adds it to the document root's
    ``mc:Ignorable`` list when missing -- the same declaration real
    Word-authored files carry, and the one ``_strip_mce_ignorable`` already
    knows how to treat as extension content rather than a schema defect.
    A file from Word 2007 declares no ``w14`` at all, so the prefix is
    declared too: ``mc:Ignorable`` naming an undeclared prefix is invalid."""
    existing: set[str] = set()
    missing: list[Any] = []
    for paragraph in document_element.iter(f"{_tracks_constants.W}p"):
        para_id = paragraph.get(f"{_tracks_constants.W14}paraId")
        if para_id:
            existing.add(para_id.upper())
        else:
            missing.append(paragraph)
    if not missing:
        return

    _declare_w14(document_element)
    ignorable_tokens = (document_element.get(_MC_IGNORABLE) or "").split()
    if "w14" not in ignorable_tokens:
        ignorable_tokens.append("w14")
        document_element.set(_MC_IGNORABLE, " ".join(ignorable_tokens))

    for paragraph in missing:
        while True:
            candidate = f"{random.randint(1, 0x7FFFFFFF):08X}"
            if candidate not in existing:
                existing.add(candidate)
                break
        paragraph.set(f"{_tracks_constants.W14}paraId", candidate)


def _section_at(document: Any, anchor: Any = None, *, before: bool = False) -> Any:
    """The section that what is put right after a body element (or before it) belongs to; at
    the end of the document without one."""
    from docx.oxml.ns import qn

    if anchor is None:
        return document.sections[-1]
    above = [*anchor.itersiblings(preceding=True), *([] if before else [anchor])]
    breaks = sum(n.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None for n in above)
    return document.sections[breaks]


def _text_column_emu(section: Any) -> int | None:
    """The width a picture or a table has there; None when the section does not say."""
    from docx.oxml.ns import qn

    if None in (section.page_width, section.left_margin, section.right_margin):
        return None
    width = int(section.page_width - section.left_margin - section.right_margin)
    columns = section._sectPr.find(qn("w:cols"))
    if columns is None:
        return width
    own = [int(c.get(qn("w:w"), "0")) for c in columns.findall(qn("w:col"))]
    if own and columns.get(qn("w:equalWidth")) in ("0", "false", "off"):
        return min(own) * 635 or width
    count = int(columns.get(qn("w:num"), "1"))
    return (width - (count - 1) * int(columns.get(qn("w:space"), "720")) * 635) // count


class _TrackedDocxHost(TracksMixin):
    """Adapts ``TracksMixin``'s small host contract to an already-open
    python-docx ``Document`` -- coscribe already has the tree in memory via
    ``Document(path)``/``document.save()``, so it doesn't need docx-mcp's
    own unzip/parse/repack lifecycle (see ``_native_docx_tracks/NOTICE.md``).
    ``plans`` collects what each edited paragraph has to say, for the check
    of the saved file."""

    _find_para = staticmethod(_tracks_constants._find_para)

    def __init__(self, document: Any) -> None:
        self._document_element = document.element
        self.plans: dict[Any, Plan] = {}
        _ensure_para_ids(self._document_element)

    def _require(self, rel_path: str) -> Any:
        if rel_path != "word/document.xml":
            raise RuntimeError(f"{rel_path} not supported by tracked-change edits")
        return self._document_element

    def _mark(self, rel_path: str) -> None:
        pass  # python-docx re-serializes the whole tree on save() regardless
