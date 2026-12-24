"""A Word file opened for reading: every story it shows, and the names of what it shows that no
reader here turns into text. A result over it can then say what it leaves out."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from .package import LINKS, Package
from .text_map import SYMBOLS
from .walk import ELSEWHERE, HOLDERS, MC, M, Text, W, blocks, inner_texts, shown_choice, texts

LIST_MARKERS = "list numbers and bullets"
_V = "{urn:schemas-microsoft-com:vml}"
_DRAWN = "{http://schemas.openxmlformats.org/drawingml/2006/main}graphicData"
_DRAWINGS = {"chart": "a chart", "diagram": "a SmartArt drawing"}
# A picture has no text to read, and what a shape holds is read as a text box.
_READ_DRAWINGS = ("picture", "wordprocessingShape", "wordprocessingGroup", "wordprocessingCanvas")


def _w(names: str) -> set[str]:
    return {W + name for name in names.split()}


_HOLDS_TEXT = HOLDERS | _w(
    "body hdr ftr footnote endnote p r tbl tr tc sdt sdtContent hyperlink fldSimple txbxContent"
)
_READ = _w("t sym") | set(SYMBOLS)
_PICTURES = _w("drawing pict")
_NAMED = ELSEWHERE | {
    W + "object": "an embedded object",
    W + "contentPart": "a drawing by hand",
    W + "commentReference": "comments",
    W + "pgNum": "a page number",
    W + "ruby": "the small text above a word",
    M + "oMath": "the signs and layout of an equation",
    M + "oMathPara": "the signs and layout of an equation",
}
_NAMED |= dict.fromkeys(_w("dayShort monthShort yearShort dayLong monthLong yearLong"), "a date")
_IN_DRAWINGS = {_V + "textpath": "WordArt", W + "control": "a form control"}
# Deleted or moved away, a mark in the text, or a setting of what holds it.
_SHOWS_NOTHING = _w(
    "del moveFrom delText delInstrText instrText proofErr permStart permEnd lastRenderedPageBreak "
    "bookmarkStart bookmarkEnd commentRangeStart commentRangeEnd moveFromRangeStart "
    "moveFromRangeEnd moveToRangeStart moveToRangeEnd customXmlInsRangeStart "
    "customXmlInsRangeEnd customXmlDelRangeStart customXmlDelRangeEnd customXmlMoveFromRangeStart "
    "customXmlMoveFromRangeEnd customXmlMoveToRangeStart customXmlMoveToRangeEnd annotationRef "
    "footnoteRef endnoteRef footnoteReference endnoteReference separator continuationSeparator "
    "pPr rPr tblPr tblPrEx tblGrid trPr tcPr sectPr sdtPr sdtEndPr customXmlPr smartTagPr"
)


def _unread(parent: Any) -> Iterator[str]:
    """Names what is neither read nor known to show nothing, whatever it is."""
    for child in parent:
        tag = child.tag
        if not isinstance(tag, str) or tag in _READ or tag in _SHOWS_NOTHING:
            continue
        if tag == MC + "AlternateContent":
            shown = shown_choice(child)
            yield from _unread(shown if shown is not None else ())
        elif tag in _HOLDS_TEXT:
            yield from _unread(child)
        elif tag in _PICTURES:
            yield from _in_drawing(child)
        elif tag == W + "fldChar":
            if next(child.iter(W + "ddList", W + "checkBox"), None) is not None:
                yield "a form field"
        else:
            yield _NAMED.get(tag) or f"an unknown element ({tag.rpartition('}')[2]})"


def _in_drawing(parent: Any) -> Iterator[str]:
    for child in parent:
        tag = child.tag
        # A number that says where the drawing stands is no part of what it shows.
        if not isinstance(tag, str) or "wordprocessingDrawing}" in tag and not len(child):
            continue
        kind = child.get("uri", "").rpartition("/")[2] if tag == _DRAWN else None
        if tag == W + "txbxContent":
            yield from _unread(child)
        elif tag == MC + "AlternateContent":
            shown = shown_choice(child)
            yield from _in_drawing(shown if shown is not None else ())
        elif tag in _IN_DRAWINGS:
            yield _IN_DRAWINGS[tag]
        elif (child.text or "").strip() or (kind is not None and kind not in _READ_DRAWINGS):
            yield _DRAWINGS.get(kind or "", "a drawing")
        else:
            yield from _in_drawing(child)


@dataclass(slots=True)
class Opened:
    package: Package
    stories: list[tuple[str, Any]] = field(init=False)
    """Each with its name, such as `footnote 2`. The body comes first and has none."""

    def __post_init__(self) -> None:
        self.stories = list(self.package.shown())

    def texts(self) -> Iterator[Text]:
        """Every story's, in one that is not the body with the way to it in `inside`."""
        for name, story in self.stories:
            yield from inner_texts({}, blocks(story), name) if name else texts(blocks(story))

    def unread(self) -> list[str]:
        found = {name for _, story in self.stories for name in _unread(story)}
        if any(self._marked(story) for _, story in self.stories):
            found.add(LIST_MARKERS)
        return sorted(found)

    def _marked(self, story: Any) -> bool:
        """Whether a paragraph has a number or a bullet, of its own or from its style."""
        root = self.package.existing(("", "", f"{LINKS}/styles"))
        styles = {s.get(W + "styleId"): s for s in (root if root is not None else ())}
        usual = next(
            (i for i, s in styles.items() if s.get(W + "default") in ("1", "true", "on")
             and s.get(W + "type") == "paragraph"), None
        )  # fmt: skip
        known: dict[str | None, bool] = {}

        def listed(holder: Any) -> bool | None:
            number = holder.find(f"{W}pPr/{W}numPr/{W}numId")
            return None if number is None else number.get(W + "val") != "0"

        def by_style(name: str | None) -> bool:
            if name not in known:
                known[name] = False  # A style based on itself ends here.
                if (style := styles.get(name)) is not None:
                    own, base = listed(style), style.find(W + "basedOn")
                    above = base is not None and by_style(base.get(W + "val"))
                    known[name] = above if own is None else own
            return known[name]

        for paragraph in story.iter(W + "p"):
            own, style = listed(paragraph), paragraph.find(f"{W}pPr/{W}pStyle")
            if own or own is None and by_style(usual if style is None else style.get(W + "val")):
                return True
        return False


def open_document(data: bytes) -> Opened:
    """A Word file of any kind: a document or template, with or without macros."""
    return Opened(Package(data))
