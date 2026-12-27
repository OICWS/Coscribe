"""Change what a native text says. Every character that stays keeps its run, and with it its
font, colour, link and tooltip. New words look like the words they replace."""

from __future__ import annotations

import copy
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from itertools import accumulate
from typing import Any

from pptx.oxml.xmlchemy import OxmlElement

from .xmlns import A_NS, R_NS

_A = "{" + A_NS + "}"
_LINKS = (_A + "hlinkClick", _A + "hlinkMouseOver")
_NOT_TEXT = {_A + "pPr", _A + "endParaRPr"}
_BULLETS = (_A + "buAutoNum", _A + "buChar", _A + "buBlip")
# Stands for an equation or another object among the words. No request can spell it.
_OBJECT = "\ufffc"
_LEVEL_INDENT = 457200
# A word is replaced as a whole, so that "Alpha" to "Gamma" does not keep the look of its last
# letter. Han characters stand alone: a sentence has no spaces between them.
_WORD = re.compile(r"[^\W\u3040-\u30ff\u3400-\u9fff]")
_TOKEN = re.compile(rf"(?:{_WORD.pattern})+|.", re.DOTALL)

Runs = Sequence[tuple[str, bool, bool]]


@dataclass(frozen=True)
class Line:
    """One paragraph to write. `bulleted` and `level` None leave the paragraph's own as they are."""

    runs: Runs
    bulleted: bool | None = None
    level: int | None = None

    @property
    def text(self) -> str:
        return "".join(text for text, _, _ in self.runs)


def plain_lines(text: str) -> list[Line]:
    return [Line([(line, False, False)]) for line in text.split("\n")]


@dataclass(frozen=True)
class _Piece:
    """Text and the element it comes from. An `added` piece borrows only that element's look."""

    text: str
    source: Any
    bold: bool = False
    italic: bool = False
    added: bool = False
    linked: bool = True


def _pieces(paragraph: Any) -> list[_Piece]:
    found = []
    for child in paragraph:
        if child.tag in _NOT_TEXT or not isinstance(child.tag, str):
            continue
        if child.tag == _A + "r":
            found.append(_Piece(child.findtext(_A + "t") or "", child))
        elif child.tag == _A + "br":
            found.append(_Piece("\v", child))
        elif child.tag == _A + "fld":
            found.append(_Piece(child.findtext(_A + "t") or _OBJECT, child))
        else:
            found.append(_Piece(_OBJECT, child))
    return found


def paragraph_text(paragraph: Any) -> str:
    """The paragraph as a request can spell it, without the objects among its words."""
    return "".join(piece.text for piece in _pieces(paragraph)).replace(_OBJECT, "")


def segments(paragraph: Any) -> list[str]:
    """The paragraph's text cut before and after everything that is not a run of text. Joined,
    the segments are as long as the paragraph, so a position in one is a position in both."""
    found = [""]
    for piece in _pieces(paragraph):
        if _is_run(piece):
            found[-1] += piece.text
        else:
            found += [piece.text.translate(dict.fromkeys(map(ord, piece.text), "\0")), ""]
    return found


def _link(piece: _Piece) -> tuple[Any, ...]:
    look = piece.source.find(_A + "rPr")
    return tuple(
        (node.tag, node.get(f"{{{R_NS}}}id"), node.get("action"))
        for node in (look if look is not None else ())
        if node.tag in _LINKS
    )


def _boundary(text: str, at: int) -> bool:
    return not (0 < at < len(text) and _WORD.match(text[at - 1]) and _WORD.match(text[at]))


def _changed_range(old: str, new: str) -> tuple[int, int, int]:
    """Start and end in `old`, and the end in `new`, of the words that differ."""
    limit = min(len(old), len(new))
    start = next((i for i in range(limit) if old[i] != new[i]), limit)
    while not (_boundary(old, start) and _boundary(new, start)):
        start -= 1
    tail = next((i for i in range(limit - start) if old[-1 - i] != new[-1 - i]), limit - start)
    while not (_boundary(old, len(old) - tail) and _boundary(new, len(new) - tail)):
        tail -= 1
    return start, len(old) - tail, len(new) - tail


def _changes(old: str, new: str) -> list[tuple[int, int, int, int]]:
    """Start and end in `old` and in `new` of each stretch of words that differ. Words that both
    texts have in between are kept. Spaces and marks alone say nothing about which words belong
    together, so they do not split a stretch."""
    first, old_end, new_end = _changed_range(old, new)
    if first == old_end == new_end:
        return []
    left, right = _TOKEN.findall(old[first:old_end]), _TOKEN.findall(new[first:new_end])
    left_at, right_at = ([*accumulate(map(len, tokens), initial=first)] for tokens in (left, right))
    found, before, after = [], 0, 0
    for i, j, size in SequenceMatcher(None, left, right, autojunk=False).get_matching_blocks():
        # The last block is an empty one at the end of both texts.
        if size and not any(token[0].isalnum() for token in left[i : i + size]):
            continue
        found.append((left_at[before], left_at[i], right_at[after], right_at[j]))
        before, after = i + size, j + size
    return [change for change in found if change[0] < change[1] or change[2] < change[3]]


def _cut(pieces: list[_Piece], start: int, end: int) -> list[_Piece]:
    """The pieces between two positions. A field is never cut."""
    result, at = [], 0
    for piece in pieces:
        low, high = max(start - at, 0), min(end - at, len(piece.text))
        at += len(piece.text)
        if low < high:
            part = piece.text[low:high]
            result.append(piece if part == piece.text else replace(piece, text=part))
    return result


def _is_run(piece: _Piece) -> bool:
    return bool(piece.source.tag == _A + "r")


def _written(pieces: list[_Piece], start: int, end: int, runs: Runs, where: str) -> list[_Piece]:
    """The words of `runs` as pieces that look like what stands between `start` and `end`."""
    gone = _cut(pieces, start, end)
    if any(p.source.tag not in (_A + "r", _A + "br") for p in gone):
        raise ValueError(
            f"{where} has a page number, date, equation or other object among the words to "
            "change. Change only the words around it with find and replace, or clear the text "
            "first."
        )
    words = [run for run in runs if run[0]]
    if not words:
        return []
    replaced = [p for p in gone if _is_run(p)]
    if len({_link(p) for p in replaced}) > 1:
        raise ValueError(
            f"{where} has a link on only some of the words to change, so the new words could "
            "lose it or spread it. Replace the linked words and the others separately with find "
            "and replace, or clear the text first."
        )
    if replaced:
        base, linked = replaced[0], True
    else:
        before = [p for p in _cut(pieces, 0, start) if _is_run(p)]
        after = [p for p in _cut(pieces, end, len("".join(p.text for p in pieces))) if _is_run(p)]
        near = before[-1:] or after[:1] or [p for p in pieces if _is_run(p)][:1]
        if not near:
            return [_Piece(t, None, b, i, True) for t, b, i in words]
        # Words typed beside a link are not part of it.
        inside = bool(before and after and before[-1].source is after[0].source)
        base, linked = near[0], inside
    return [
        _Piece(text, base.source, bold, italic, True, linked or not _link(base))
        for text, bold, italic in words
    ]


def _emphasised(pieces: list[_Piece], at: int, runs: Runs) -> list[_Piece]:
    """Kept text takes the emphasis asked for, where it does not have it already. A field or an
    object stays whole, also where the emphasis starts or ends inside its text."""
    marked: list[_Piece] = []
    whole: set[int] = set()
    for text, bold, italic in runs:
        for piece in _cut(pieces, at, at + len(text)):
            if not _is_run(piece):
                if id(piece.source) not in whole:
                    whole.add(id(piece.source))
                    marked.append(piece)
                continue
            look = piece.source.find(_A + "rPr") if _is_run(piece) else None
            has = {n for n in ("b", "i") if look is not None and look.get(n) in ("1", "true")}
            marked.append(
                replace(
                    piece,
                    bold=bold and _is_run(piece) and "b" not in has,
                    italic=italic and _is_run(piece) and "i" not in has,
                )
            )
        at += len(text)
    return marked


def _part_of(runs: Runs, start: int, end: int) -> list[tuple[str, bool, bool]]:
    result, at = [], 0
    for text, bold, italic in runs:
        result.append((text[max(start - at, 0) : max(end - at, 0)], bold, italic))
        at += len(text)
    return result


def _look(paragraph: Any, piece: _Piece) -> Any:
    source = piece.source
    if source is None:
        old = paragraph.find(_A + "endParaRPr")
    else:
        old = source.find(_A + "rPr")
    if old is None and not (piece.bold or piece.italic):
        return None
    look = OxmlElement("a:rPr")
    if old is not None:
        look.attrib.update(old.attrib)
        look.extend(copy.deepcopy(list(old)))
    if not piece.linked or source is None:
        for link in [n for n in look if n.tag in _LINKS]:
            look.remove(link)
    if piece.bold:
        look.set("b", "1")
    if piece.italic:
        look.set("i", "1")
    return look


def _same_run(left: _Piece, right: _Piece) -> bool:
    return bool(
        left.source is right.source
        and (left.source is None or _is_run(left))
        and (left.bold, left.italic, left.linked) == (right.bold, right.italic, right.linked)
    )


def _set(paragraph: Any, pieces: list[_Piece]) -> None:
    joined: list[_Piece] = []
    for piece in pieces:
        if joined and _same_run(joined[-1], piece):
            joined[-1] = replace(joined[-1], text=joined[-1].text + piece.text)
        else:
            joined.append(piece)
    elements: list[Any] = []
    used: set[int] = set()
    for piece in joined:
        source = piece.source
        plain = not (piece.bold or piece.italic or "\v" in piece.text) and piece.linked
        if source is not None and (not _is_run(piece) or plain) and id(source) not in used:
            used.add(id(source))
            if _is_run(piece) and (source.findtext(_A + "t") or "") != piece.text:
                _say(source, piece.text)
            elements.append(source)
            continue
        look = _look(paragraph, piece)
        for number, part in enumerate(piece.text.split("\v")):
            if number:
                elements.append(_element("a:br", look))
            if part:
                run = _element("a:r", look)
                _say(run, part)
                elements.append(run)
    if not elements:
        _keep_look(paragraph)
    for child in [c for c in paragraph if c.tag not in _NOT_TEXT]:
        paragraph.remove(child)
    at = 1 if len(paragraph) and paragraph[0].tag == _A + "pPr" else 0
    paragraph[at:at] = elements


def _element(tag: str, look: Any) -> Any:
    node = OxmlElement(tag)
    if look is not None:
        node.append(copy.deepcopy(look))
    return node


def _say(run: Any, text: str) -> None:
    if run.find(_A + "t") is None:
        run.append(OxmlElement("a:t"))
    run.text = text


def _keep_look(paragraph: Any) -> None:
    """An emptied paragraph remembers its look in the mark at its end, as PowerPoint does."""
    first = next((p for p in _pieces(paragraph) if _is_run(p)), None)
    look = _look(paragraph, replace(first, linked=False)) if first is not None else None
    if look is None:
        return
    end = OxmlElement("a:endParaRPr")
    end.attrib.update(look.attrib)
    end.extend(list(look))
    old = paragraph.find(_A + "endParaRPr")
    if old is not None:
        paragraph.remove(old)
    paragraph.append(end)


def replace_range(
    paragraph: Any, start: int, end: int, text: str, where: str = "This text"
) -> bool:
    """Put `text` in place of the characters from `start` to `end` of the paragraph."""
    pieces = _pieces(paragraph)
    old = "".join(p.text for p in pieces)[start:end]
    if old == text:
        return False
    result, at = [], 0
    for low, high, begin, stop in _changes(old, text):
        result += _cut(pieces, at, start + low)
        words = [(text[begin:stop], False, False)]
        result += _written(pieces, start + low, start + high, words, where)
        at = start + high
    _set(paragraph, [*result, *_cut(pieces, at, sum(len(p.text) for p in pieces))])
    return True


def _write_line(paragraph: Any, line: Line, where: str) -> bool:
    """Returns whether linked words went away without others in their place."""
    pieces = _pieces(paragraph)
    old, new = "".join(p.text for p in pieces), line.text
    if new == old.replace(_OBJECT, "") and not any(b or i for _, b, i in line.runs):
        return False
    result: list[_Piece] = []
    at, done, dropped = 0, 0, False
    for start, end, begin, stop in _changes(old, new):
        result += _emphasised(pieces, at, _part_of(line.runs, done, begin))
        added = _written(pieces, start, end, _part_of(line.runs, begin, stop), where)
        dropped |= not added and any(_link(p) for p in _cut(pieces, start, end))
        result += added
        at, done = end, stop
    result += _emphasised(pieces, at, _part_of(line.runs, done, len(new)))
    if old == new and not any(p.bold or p.italic for p in result):
        return False
    _set(paragraph, result)
    return dropped


def _bullet(paragraph: Any, bulleted: bool | None) -> None:
    if bulleted is None:
        return
    props = paragraph.find(_A + "pPr")
    none = props.find(_A + "buNone") if props is not None else None
    if bulleted:
        if none is not None:
            props.remove(none)
    elif none is None:
        props = paragraph.get_or_add_pPr()
        for mark in [n for n in props if n.tag in _BULLETS]:
            props.remove(mark)
        props.insert_element_before(OxmlElement("a:buNone"), "a:tabLst", "a:defRPr", "a:extLst")


def paragraph_level(paragraph: Any) -> int:
    """The list level, from 0. python-pptx's own property writes into the paragraph it reads."""
    props = paragraph.find(_A + "pPr")
    return int(props.get("lvl", "0")) if props is not None else 0


def _set_level(paragraph: Any, level: int | None, models: dict[int, Any]) -> None:
    """Move the paragraph to a list level. It looks like the text's other lines there, or, where
    there are none, shifts its own indent as the Tab key does in PowerPoint."""
    now = paragraph_level(paragraph)
    if level is None or level == now:
        return
    props = paragraph.find(_A + "pPr")
    if level in models:
        if props is not None:
            paragraph.remove(props)
        if (model := models[level].find(_A + "pPr")) is not None:
            paragraph.insert(0, copy.deepcopy(model))
        return
    props = paragraph.get_or_add_pPr()
    if level:
        props.set("lvl", str(level))
    else:
        props.attrib.pop("lvl", None)
    if margin := props.get("marL"):
        props.set("marL", str(max(0, int(margin) + (level - now) * _LEVEL_INDENT)))


def _clear(paragraph: Any) -> None:
    _set(paragraph, [])


def _blank_copy(paragraph: Any) -> Any:
    """An empty paragraph like this one. New words take the look most of its words have, not
    that of a bold lead-in."""
    new = copy.deepcopy(paragraph)
    if runs := [piece for piece in _pieces(new) if _is_run(piece)]:
        _set(new, [max(runs, key=lambda piece: len(piece.text))])
    _clear(new)
    return new


def insert_lines(
    neighbour: Any, lines: Sequence[Line], *, before: bool = False, where: str = "This text"
) -> list[Any]:
    """New paragraphs beside `neighbour` that look like it."""
    added: list[Any] = []
    for line in lines:
        paragraph = _blank_copy(neighbour)
        _write_line(paragraph, line, where)
        if before:
            neighbour.addprevious(paragraph)
        else:
            (added[-1] if added else neighbour).addnext(paragraph)
        added.append(paragraph)
    return added


def write_paragraph(paragraph: Any, line: Line, where: str = "This text") -> bool:
    """The paragraph says `line`. Returns whether a link went with words no longer there."""
    return _write_line(paragraph, line, where)


def remove_paragraph(paragraph: Any) -> bool:
    """Take the paragraph out. The last one of a text is emptied, since a text needs one.
    Returns whether a link, field or object went with it."""
    dropped = _holds_objects(paragraph)
    body = paragraph.getparent()
    if len(body.findall(_A + "p")) > 1:
        body.remove(paragraph)
    else:
        _clear(paragraph)
    return dropped


def set_bold(paragraph: Any, bold: bool) -> None:
    for piece in paragraph.iterchildren(_A + "r", _A + "fld"):
        look = piece.find(_A + "rPr")
        if look is None:
            look = OxmlElement("a:rPr")
            piece.insert(0, look)
        look.set("b", "1" if bold else "0")


def _holds_objects(paragraph: Any) -> bool:
    return any(not _is_run(p) and p.text != "\v" or _link(p) for p in _pieces(paragraph))


def rewrite_text(body: Any, lines: Sequence[Line], where: str = "This text") -> bool:
    """Make the text body say `lines`. Paragraphs that already do are left alone, the others
    change word by word, and an added paragraph looks like the one before it.

    Returns whether a link, field or object went with words that are no longer wanted."""
    old = body.findall(_A + "p")
    texts, wanted = [paragraph_text(p) for p in old], [line.text for line in lines]
    if not any(text.strip() for text in wanted):
        if texts == wanted and not any(map(_holds_objects, old)):
            return False
        dropped = any(map(_holds_objects, old))
        for paragraph in old[1:]:
            body.remove(paragraph)
        if _pieces(old[0]):
            _clear(old[0])
        return dropped
    models: dict[int, Any] = {}
    for paragraph in old:
        models.setdefault(paragraph_level(paragraph), copy.deepcopy(paragraph))
    limit = min(len(old), len(lines))
    head = next((i for i in range(limit) if texts[i] != wanted[i]), limit)
    tail = next((i for i in range(limit - head) if texts[-1 - i] != wanted[-1 - i]), limit - head)
    same = [*zip(old[:head], lines[:head], strict=True)]
    same += zip(old[len(old) - tail :], lines[len(lines) - tail :], strict=True)
    for paragraph, line in same:
        _write_line(paragraph, line, where)
        _set_level(paragraph, line.level, models)
        # Read shows every line of a body as a bullet, so writing one back as a bullet says
        # nothing about it. A line without one asks to take it off.
        if line.bulleted is False:
            _bullet(paragraph, False)
    middle, new = old[head : len(old) - tail], lines[head : len(lines) - tail]
    last = old[head - 1] if head else None
    dropped = False
    for index, line in enumerate(new):
        model = models.get(line.level) if line.level is not None else None
        if index < len(middle):
            last = middle[index]
            if (
                model is not None
                and line.level != paragraph_level(last)
                and line.text != paragraph_text(last)
            ):
                dropped |= _holds_objects(last)
                blank = _blank_copy(model)
                body.replace(last, blank)
                last = blank
        else:
            beside = last if last is not None else old[0]
            if model is not None and line.level != paragraph_level(beside):
                last = _blank_copy(model)
            else:
                last = copy.deepcopy(beside)
                _clear(last)
            if index == 0 and not head:
                beside.addprevious(last)
            else:
                beside.addnext(last)
        dropped |= _write_line(last, line, where)
        _set_level(last, line.level, models)
        _bullet(last, line.bulleted)
    for paragraph in middle[len(new) :]:
        dropped |= _holds_objects(paragraph)
        body.remove(paragraph)
    return dropped
