"""Mark form addresses in the temporary Word copy used for the app's markdown view."""

from __future__ import annotations

from io import BytesIO
from typing import Any
from zipfile import ZIP_STORED, ZipFile

from coscribe_docx import blocks
from coscribe_docx.forms import CHECK, LIST, TEXT, Field, Place, field_parts, fields, tables, twin
from coscribe_docx.package import W14, Package, W
from lxml import etree

_CHOICES_SHOWN = 12


def _is_blank_form(places: list[Place]) -> bool:
    """Whether a table waits to be filled in. A few holes in a table of data say nothing."""
    return 4 * sum(place.empty for place in places) >= len(places)


def _run(text: str) -> Any:
    run = etree.Element(W + "r")
    node = etree.SubElement(run, W + "t")
    node.text = text
    node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return run


def _mark(found: Field) -> str:
    said = found.id + " locked" * bool(found.locked)
    if found.kind == CHECK:
        return f"{'☒' if found.checked else '☐'}[{said}]"
    if found.kind != TEXT:
        said += f" {found.kind}"
    if found.prompt:
        said += f" prompt: {found.text.strip()}" if found.text.strip() else " empty"
    if found.choices:
        shown = [words for words, _ in found.choices[:_CHOICES_SHOWN]]
        more = len(found.choices) - len(shown)
        said += f"; choices: {' / '.join(shown)}" + (f" / {more} more" if more else "")
    # An older list keeps only the number of its choice, so nothing else shows the words.
    unseen = found.kind == LIST and not found.control and not found.prompt
    return f"{found.text if unseen else ''}[{said}]"


def _write_mark(found: Field) -> None:
    mark = _run(_mark(found))
    if not found.control:
        parts = field_parts(found.element)
        if found.prompt or found.kind != TEXT:
            for node in parts.result:
                node.getparent().remove(node)
        after = parts.end if parts.end is not None else found.element
        after.getparent().addnext(mark)
        return
    content = found.element.find(W + "sdtContent")
    if found.kind == CHECK:
        # A program that knows the control draws its own box, which markdown leaves out.
        properties = found.element.find(W + "sdtPr")
        properties.remove(properties.find(W14 + "checkbox"))
    replaced = found.kind == CHECK or found.prompt
    # After an answer of several paragraphs, in place of a prompt.
    holder = ([*content.iter(W + "p")] or [content])[0 if replaced else -1]
    if replaced:
        for run in list(content.iter(W + "r")):
            run.getparent().remove(run)
    holder.append(mark)


def marked_copy(data: bytes) -> tuple[bytes, str]:
    """The file with each place's address written into its text, and what to say of them. The
    file as it is, and nothing to say, when it holds no place to fill in."""
    package = Package(data)
    body = package.document.find(W + "body")
    found = fields(body)
    open_cells = [
        place
        for _, places in tables(blocks(body))
        if _is_blank_form(places)
        for place in places
        if place.empty
    ]
    elsewhere = sum(len(fields(story)) for name, story in package.stories() if name != package.main)
    if not found and not open_cells:
        return data, ""
    for place in open_cells:
        next(place.cell.element.iter(W + "p")).append(_run(f"[{place.id}]"))
    # A read shows the copy of a text box that is kept for older programs.
    for one in [*found, *filter(None, map(twin, found))]:
        _write_mark(one)
    said = []
    if found:
        said.append("[f1] is a form field, with ☐ or ☒ a check box")
    if open_cells:
        said.append("[t1.r2.c3] is an empty table cell (table 1, row 2, column 3)")
    first = found[0] if found else None
    example = "checked" if first is not None and first.kind == CHECK else "..."
    place_id = first.id if first is not None else open_cells[0].id
    note = (
        f"\n\nThis document has places to fill in: {'; '.join(said)}. The marks in brackets are "
        "not in the file. Fill all of them in one call, not with a script: "
        'EditDocumentStructure(path, operations=[{"op": "fill", "place": '
        f'"{place_id}", "value": "{example}"}}, ...]). An empty line is filled with "after": "<the '
        'paragraph above it>" in place of "place".'
    )
    if elsewhere:
        note += f" {elsewhere} more fields are in a header, footer or note, where fill can't reach."
    return _with_document(data, package), note


def _with_document(data: bytes, package: Package) -> bytes:
    out = BytesIO()
    with ZipFile(BytesIO(data)) as old, ZipFile(out, "w", ZIP_STORED) as new:
        for name in old.namelist():
            marked = name == package.main
            new.writestr(name, etree.tostring(package.document) if marked else old.read(name))
    return out.getvalue()
