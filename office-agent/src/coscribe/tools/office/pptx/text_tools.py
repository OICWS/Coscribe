"""Change what a slide says: its placeholders, a phrase, one paragraph, its speaker notes."""

from __future__ import annotations

from typing import Any, Optional

from coscribe_pptx.appearance import set_paragraph_colour
from coscribe_pptx.references import animates_paragraphs
from coscribe_pptx.text_edit import (
    Line,
    insert_lines,
    paragraph_level,
    plain_lines,
    remove_paragraph,
    rewrite_text,
    set_bold,
    write_paragraph,
)
from coscribe_pptx.theme import THEME_HEX_RE

from ..._file_locks import locked_by_path
from ..._pptx_shapes import slide_box, walk
from ..._pptx_text import check_replacement, find_paragraph, replace_in_notes, replace_text
from ..markdown_blocks import Block, parse_blocks, parse_inline_runs
from . import slide_builders as sb
from .qa import leftover_placeholder_warnings
from .slide_layouts import body_placeholders
from .toolkit_base import ToolkitBase

_DEEPEST_LEVEL = 8


def _echo(text: str) -> str:
    """Keep a long placeholder from repeating a whole slide in the tool result."""
    return text if len(text) <= 160 else text[:159] + "…"


def _levels(blocks: list[Block], old: dict[str, set[int]]) -> list[int | None]:
    """The list level of each block by its indent, or None throughout where no indent says one.

    `old` has the levels of the text's old lines. Read indents by two spaces a level, also where
    a list starts below the top or skips a level. Old lines that stand as Read shows them mean
    that the rest does too; otherwise each deeper indent is one level down, as in Markdown."""
    items = [block for block in blocks if block.kind != "paragraph"]
    if len({block.indent for block in items}) <= 1 and not any(
        block.indent and block.indent / 2 in old.get(block.text, ()) for block in items
    ):
        return [None] * len(blocks)
    kept = [block for block in items if block.text in old]
    as_read = any(block.indent for block in kept) and all(
        block.indent / 2 in old[block.text] for block in kept
    )
    open_indents: list[int] = []
    found: list[int | None] = []
    for block in blocks:
        if block.kind == "paragraph":
            found.append(0)
            continue
        while open_indents and open_indents[-1] >= block.indent:
            open_indents.pop()
        found.append(block.indent // 2 if as_read else len(open_indents))
        open_indents.append(block.indent)
    if max(level or 0 for level in found) > _DEEPEST_LEVEL:
        raise ValueError(f"content nests deeper than PowerPoint's {_DEEPEST_LEVEL + 1} levels.")
    return found


def write_notes(edit: Any, number: int, slide: Any, text: str, add: bool = False) -> None:
    """Set the speaker notes, or with `add` put `text` in new paragraphs at their end."""
    where = f"The notes of slide {number}"
    with edit.related_parts(slide.part):
        notes = slide.notes_slide
        frame = notes.notes_text_frame
        if frame is None:
            raise ValueError(f"The notes page of slide {number} has no place for text.")
        written = [p._p for p in frame.paragraphs if p.text.strip()]
        if add and written:
            insert_lines(written[-1], plain_lines(text), where=where)
        else:
            rewrite_text(frame._txBody, plain_lines(text), where)
    # First use creates a notes master linked from the presentation.
    edit.relationships(edit.prs.part)
    edit.target_part(notes.part)


def _find_in_notes(
    edit: Any, slide: int, find: str, replace: str, remove: bool
) -> list[dict[str, object]]:
    check_replacement(find, replace, remove)
    found: list[dict[str, object]] = []
    for number, page in enumerate(edit.prs.slides, 1):
        if slide in (0, number) and (count := replace_in_notes(page, number, find, replace)):
            edit.target_part(page.notes_slide.part)
            found.append({"slide": number, "count": count})
    if not found:
        where = f"slide {slide}" if slide else "any slide"
        raise ValueError(f"{find!r} is not in the notes of {where}. Read shows them.")
    return found


def _change_paragraph(
    edit: Any,
    slide: int,
    target_slide: Any,
    phrase: str,
    *,
    new: str,
    text: str | None,
    bold: bool | None,
    color: str,
    remove: bool,
) -> dict[str, object]:
    """`new` is "before" or "after" where `text` becomes paragraphs of its own beside the one
    that `phrase` names; otherwise that paragraph is the one to change."""
    color = color.removeprefix("#")
    if color and not THEME_HEX_RE.match(color):
        raise ValueError(f"color {color!r} must be a 6-hex-digit color, e.g. 'C00000'.")
    if new and (not text or remove):
        raise ValueError(f"{new} needs text, the new paragraph, and no remove.")
    if not new and remove == (text is not None or bold is not None or bool(color)):
        raise ValueError("paragraph needs remove, or else text, bold or color.")
    if not new and text is not None and (not text.strip() or "\n" in text):
        raise ValueError(
            "text is one line in place of the paragraph's; use remove to take it away, or "
            "after for another paragraph."
        )
    place = find_paragraph(target_slide, slide, phrase)
    if (new or remove) and animates_paragraphs(target_slide._element, place.shape.shape_id):
        raise ValueError(
            f"The paragraphs of {place.shape.name!r} on slide {slide} are animated one by one, "
            "and the animation counts them. Change the words of the paragraphs there are, or "
            "add and remove paragraphs in PowerPoint."
        )
    edit.scope.text(slide, place.shape.shape_id, place.cell)
    where = f"{place.shape.name!r} on slide {slide}"
    dropped = False
    changed = [place.paragraph]
    if remove:
        dropped = remove_paragraph(place.paragraph)
        changed = []
    elif new:
        lines = [Line(parse_inline_runs(line)) for line in (text or "").split("\n")]
        changed = insert_lines(place.paragraph, lines, before=new == "before", where=where)
    elif text is not None:
        dropped = write_paragraph(place.paragraph, Line(parse_inline_runs(text)), where)
    if dropped:
        edit.scope.drops_links(slide, place.shape.shape_id, place.cell)
    for paragraph in changed:
        if bold is not None:
            set_bold(paragraph, bold)
        if color:
            set_paragraph_colour(paragraph, color, target_slide)
    result: dict[str, object] = {"shape": place.path, "name": place.shape.name}
    if new and place.paragraph.find("{*}pPr/{*}buAutoNum") is not None:
        result["numbered"] = "The new paragraph is an item of the numbered list."
    return result


def _add_body(edit: Any, slide: int, page: Any, index: int) -> Any | None:
    """The body that the slide's layout has room for and the slide itself lacks, as PowerPoint
    shows it after Reset. None where the layout has none, or something stands in its place."""
    if index and sb.find_body_placeholder(page, index - 1) is None:
        return None
    taken = {shape.placeholder_format.idx for shape in page.placeholders}
    free = [
        shape
        for shape in body_placeholders(page.slide_layout)
        if shape.placeholder_format.idx not in taken
    ]
    if not free or any(_overlap(free[0], shape) for _, shape in walk(page.shapes)):
        return None
    page.shapes.clone_placeholder(free[0])
    body = sb.find_body_placeholder(page, index)
    if body is not None:
        edit.scope.request(slide, body.shape_id, "shape")
    return body


def _overlap(one: Any, other: Any) -> bool:
    (left, top, width, height), (x, y, w, h) = slide_box(one), slide_box(other)
    return left < x + w and x < left + width and top < y + h and y < top + height


class TextToolsMixin(ToolkitBase):
    @locked_by_path
    def edit_pptx_text(
        self,
        path: str,
        slide: int | None = None,
        title: Optional[str] = None,  # noqa: UP045
        content: Optional[str] = None,  # noqa: UP045
        placeholder_index: int = 0,
        find: str = "",
        replace: str = "",
        remove: bool = False,
        edits: str = "",
    ) -> dict[str, object]:
        single = None
        if (
            slide is not None
            or title is not None
            or content is not None
            or any((placeholder_index, find, replace, remove))
        ):
            if slide is None:
                raise ValueError("EditSlideText requires a slide for a single edit.")
            single = dict(
                slide=slide,
                title=title,
                content=content,
                placeholder_index=placeholder_index,
                find=find,
                replace=replace,
                remove=remove,
            )
        prs, file_path, result = self._edit_targets(path, edits, self._change_text, single)
        return {
            **result,
            **self._check_and_preview(file_path),
            "placeholder_warnings": leftover_placeholder_warnings(prs),
        }

    @staticmethod
    def _rewrite(edit: Any, slide: int, shape: Any, lines: list[Line], what: str) -> None:
        edit.scope.text(slide, shape.shape_id, None)
        if rewrite_text(shape.text_frame._txBody, lines, f"{what} of slide {slide}"):
            edit.scope.drops_links(slide, shape.shape_id)

    def _change_text(
        self,
        edit: Any,
        path: str,
        /,
        *,
        slide: int,
        title: str | None = None,
        content: str | None = None,
        placeholder_index: int = 0,
        find: str = "",
        replace: str = "",
        remove: bool = False,
        paragraph: str = "",
        before: str = "",
        after: str = "",
        text: str | None = None,
        bold: bool | None = None,
        color: str = "",
        notes: str | None = None,
        add_notes: str = "",
        find_notes: str = "",
    ) -> dict[str, object]:
        """One entry: a slide's title and body, or one phrase or paragraph, and its notes."""
        places = {
            "find": find,
            "find_notes": find_notes,
            "paragraph": paragraph,
            "before": before,
            "after": after,
        }
        named = [field for field, phrase in places.items() if phrase]
        if title is not None or content is not None:
            named.append("title and/or content")
        new_notes = notes is not None or bool(add_notes)
        if len(named) != 1 and not (new_notes and not named):
            raise ValueError(
                "EditSlideText needs title and/or content, or find, to change. One entry of "
                "edits takes one of title/content, find, paragraph, before, after or "
                "find_notes, and notes or add_notes beside it"
                + (f"; this one has {', '.join(named)}." if named else ".")
            )
        if notes is not None and add_notes or find_notes and new_notes:
            raise ValueError("Give one of notes, add_notes and find_notes in one entry.")
        beside = bool(paragraph or before or after)
        if not beside and (text is not None or bold is not None or color):
            raise ValueError(
                "text, bold and color belong to a paragraph: name it with paragraph, or its "
                "neighbour with before or after."
            )
        if replace and not (find or find_notes) or remove and not (find or find_notes or beside):
            raise ValueError("replace and remove need find or find_notes, or paragraph to remove.")
        every_slide = bool(find or find_notes) and not new_notes
        target_slide = self._slide_in(edit.prs, slide or int(every_slide))
        result: dict[str, object] = {"slide": slide, "replaced": None}
        written: dict[str, object] = {}
        if find:
            result["replaced"] = replace_text(
                edit.prs,
                slide,
                find,
                replace,
                remove,
                record=edit.scope.text,
                drops_links=edit.scope.drops_links,
            )
        elif find_notes:
            result["replaced"] = _find_in_notes(edit, slide, find_notes, replace, remove)
        elif beside:
            written = _change_paragraph(
                edit,
                slide,
                target_slide,
                paragraph or before or after,
                new="before" if before else "after" if after else "",
                text=text,
                bold=bold,
                color=color,
                remove=remove,
            )
        if find or find_notes:
            written["replace"] = _echo(replace)
        if title is not None:
            written["title"] = self._write_title(edit, path, slide, target_slide, title)
        if content is not None:
            written |= self._write_body(
                edit, path, slide, target_slide, content, placeholder_index
            )
        if notes is not None or add_notes:
            write_notes(edit, slide, target_slide, notes or add_notes, add=bool(add_notes))
            written["notes"] = _echo(target_slide.notes_slide.notes_text_frame.text)
        return {**result, "written": written}

    def _write_title(self, edit: Any, path: str, slide: int, page: Any, title: str) -> str:
        if page.shapes.title is None:
            raise ValueError(
                f"Slide {slide} of {path!r} has no title placeholder to receive "
                f"new title text -- Read the slide first to see what's "
                f"actually there."
            )
        lines = [Line(parse_inline_runs(line)) for line in title.split("\n")]
        self._rewrite(edit, slide, page.shapes.title, lines, "The title")
        return _echo(page.shapes.title.text)

    def _write_body(
        self, edit: Any, path: str, slide: int, page: Any, content: str, placeholder_index: int
    ) -> dict[str, object]:
        blocks = parse_blocks(content)
        if any(block.kind == "table" for block in blocks):
            raise ValueError(
                "EditSlideText doesn't support tables -- EditSlideText is "
                "for a slide's own title/bullet placeholders only."
            )
        body = sb.find_body_placeholder(page, placeholder_index)
        if body is None:
            body = _add_body(edit, slide, page, placeholder_index)
        if body is None:
            raise ValueError(
                f"Slide {slide} of {path!r} has no content placeholder at "
                f"placeholder_index={placeholder_index} to receive new body "
                f"text -- Read the slide first to see what's actually "
                f"there, or try a different placeholder_index."
            )
        old: dict[str, set[int]] = {}
        for line in body.text_frame.paragraphs:
            old.setdefault(line.text.strip(), set()).add(paragraph_level(line._p))
        levels = _levels(blocks, old)
        lines = [
            Line(parse_inline_runs(b.text), b.kind != "paragraph", level)
            for b, level in zip(blocks, levels, strict=True)
        ]
        self._rewrite(edit, slide, body, lines, "The body text")
        written: dict[str, object] = {"content": _echo(body.text)}
        if any(shown := [paragraph_level(p._p) for p in body.text_frame.paragraphs]):
            written["levels"] = shown
        return written
