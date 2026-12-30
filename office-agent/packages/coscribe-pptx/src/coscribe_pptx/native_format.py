"""Format the requested words in place, retaining PowerPoint's run properties."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any

from pptx.oxml.xmlchemy import OxmlElement

from .appearance import set_paragraph_colour
from .xmlns import A_NS, P_NS

_A = "{" + A_NS + "}"
_P = "{" + P_NS + "}"
_FLAGS = {"bold": "b", "italic": "i", "underline": "u"}
_ALIGN = {"left": "l", "center": "ctr", "right": "r"}


def available(shape: Any) -> bool:
    body = shape.find(_P + "txBody")
    if body is None or shape.xpath(".//*[@noTextEdit='1' or @noTextEdit='true']"):
        return False
    paragraphs = body.findall(_A + "p")
    if not paragraphs or not any(t.text for t in body.iter(_A + "t")):
        return False
    # Fields, line breaks and embedded maths cannot be split like ordinary runs.
    for paragraph in paragraphs:
        for child in paragraph:
            if child.tag in (_A + "pPr", _A + "endParaRPr"):
                continue
            if child.tag != _A + "r" or len(child.findall(_A + "t")) != 1:
                return False
    return True


def _format(run: Any, style: dict[str, Any], slide: Any) -> None:
    look = run.get_or_add_rPr()
    for name, attr in _FLAGS.items():
        if name not in style:
            continue
        flag = style[name]
        if not isinstance(flag, bool):
            raise ValueError("Expected a boolean text flag")
        if name == "underline":
            look.set(attr, "sng" if flag else "none")
        else:
            look.set(attr, "1" if flag else "0")
    if "sizePt" in style:
        size = style["sizePt"]
        if type(size) not in (float, int) or not 1 <= size <= 4000 or round(size, 2) != size:
            raise ValueError("Invalid point size")
        look.set("sz", str(round(size * 100)))
    if "color" in style:
        color = style["color"]
        if not isinstance(color, str) or not re.fullmatch("#[0-9a-fA-F]{6}", color):
            raise ValueError("Invalid font colour")
        set_paragraph_colour([run], color[1:], slide)
    if "font" in style:
        font = style["font"]
        if (
            not isinstance(font, str)
            or not font.strip()
            or len(font) > 128
            or any(ord(c) < 32 for c in font)
        ):
            raise ValueError("Invalid font name")
        for tag, after in (
            ("latin", ("a:ea", "a:cs")),
            ("ea", ("a:cs",)),
            ("cs", ()),
        ):
            face = look.find(_A + tag)
            if face is None:
                face = OxmlElement("a:" + tag)
                look.insert_element_before(
                    face, *after, "a:sym", "a:hlinkClick", "a:hlinkMouseOver", "a:rtl", "a:extLst"
                )
            face.set("typeface", font)


def _words(paragraph: Any) -> str:
    return "".join(node.text or "" for node in paragraph.iter(_A + "t"))


def segments(shape: Any) -> list[list[str]]:
    """Retain each boundary as well as the words covered by the selection."""
    return [
        [node.text or "" for node in paragraph.findall(f"{_A}r/{_A}t")]
        for paragraph in shape._element.findall(f"{_P}txBody/{_A}p")
    ]


def _split(run: Any, left: int, right: int) -> Any:
    paragraph = run.getparent()
    node = run.find(_A + "t")
    text = node.text or ""
    for offset, piece in ((0, text[:left]), (1, text[right:])):
        if piece:
            copy = deepcopy(run)
            copy.find(_A + "t").text = piece
            paragraph.insert(paragraph.index(run) + offset, copy)
    node.text = text[left:right]
    return run


def apply(shape: Any, value: str) -> bool:
    """Count Unicode code points, with one newline between paragraphs."""
    style = json.loads(value)
    if not isinstance(style, dict) or not available(shape._element):
        raise ValueError("Not an editable text shape")
    paragraphs = shape._element.findall(f"{_P}txBody/{_A}p")
    words = [_words(p) for p in paragraphs]
    selected = "selection" in style
    plain = "\n".join(words)
    start, end = 0, len(plain)
    if selected:
        selection = style.pop("selection")
        if (
            any("\r" in line or "\n" in line for line in words)
            or not isinstance(selection, list)
            or len(selection) != 2
            or not all(type(n) is int for n in selection)
            or not 0 <= selection[0] < selection[1] <= len(plain)
            or not plain[selection[0] : selection[1]].strip("\n")
        ):
            raise ValueError("Invalid text selection")
        start, end = selection
    if not style or style.keys() - {*_FLAGS, "color", "sizePt", "font", "align"}:
        raise ValueError("Unknown text property")
    if "align" in style:
        align = style.pop("align")
        if selected or not isinstance(align, str) or align not in _ALIGN:
            raise ValueError("Expected whole-paragraph alignment")
        for p in paragraphs:
            p.get_or_add_pPr().set("algn", _ALIGN[align])
    offset = 0
    split = False
    for paragraph in paragraphs:
        for run in paragraph.findall(_A + "r"):
            text = run.find(_A + "t").text or ""
            left = max(start - offset, 0)
            right = min(end - offset, len(text))
            offset += len(text)
            if style and left < right:
                if left != 0 or right != len(text):
                    run = _split(run, left, right)
                    split = True
                _format(run, style, shape.part.slide)
        offset += 1  # The paragraph break carries no run properties.
    if [_words(p) for p in paragraphs] != words:
        raise ValueError("Formatting changed the words")
    return split
