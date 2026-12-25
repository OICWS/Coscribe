"""Each paragraph of a deck that a write changed, with what is otherwise looked up by script after
an edit: its format as shown, whether a new one looks like the paragraph beside it, how many lines
it takes now and took before, and whether its box still holds the text."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass, field
from io import BytesIO
from itertools import groupby
from typing import Any

from ._change_notes import SPELLING, TOLD, deck_marks, difference, xml_marks
from ._compare_documents import (
    A_WORD,
    FURTHER_ON,
    best_pairs,
    changed_runs,
    differ_further_on,
    from_the_difference,
)

_SHOWN = 160
_QUOTED = 40
_PARTS = 9
_PAST = 0.6  # less of a line is within the estimate's error
_SHRINKS = "; PowerPoint makes the text smaller to fit when the box is next edited"
_STAYS = "; neither the box nor the text size is set to adjust by itself"
# Beside the text itself: said once for all of them, it did not keep titles from being made smaller.
_ADVICE = (
    "Tell the user it needs more room. Its text size is theirs: change it only if they said so."
)
_ROOM = ("lines", "fits", "advice")
_SAID = {
    "face": "font",
    "underline": "underline",
    "strike": "strike",
    "left": "left indent",
    "indent": "first-line indent",
    "align": "alignment",
    "lnSpc": "line spacing",
    "spcBef": "space before",
    "spcAft": "space after",
}


@dataclass
class DeckTexts:
    changed: list[dict[str, Any]] = field(default_factory=list)
    read: dict[int, tuple[Counter[str], Counter[str]]] = field(default_factory=dict)
    """By slide id: every line read here, before and after, so that no other list says it again."""
    rest: list[str] = field(default_factory=list)
    """What differs in these texts and `changed` does not say."""
    count: int = 0
    """How many slides the later file has."""
    bodies: set[tuple[Any, ...]] = field(default_factory=set)
    """(slide number now, shape, and a cell's row and column): the texts told in full by both."""


def deck_texts(before: bytes, after: bytes) -> DeckTexts:
    from coscribe_pptx.shown_text import ShownBody, ShownTexts
    from pptx import Presentation

    old_deck, new_deck = (Presentation(BytesIO(data)) for data in (before, after))

    found = DeckTexts()
    readers = ShownTexts(old_deck), ShownTexts(new_deck)
    earlier = {slide.slide_id: slide for slide in old_deck.slides}
    for number, slide in enumerate(new_deck.slides, 1):
        found.count = number
        was = earlier.get(slide.slide_id)
        if was is None:
            continue
        old, new = _bodies(was), _bodies(slide)
        for at in [*new, *(at for at in old if at not in new)]:
            then, now = old.get(at), new.get(at)
            if then and now and _marks(then[1]) == _marks(now[1]):
                continue
            shown = [
                _shown(reader, held[1]) if held else ShownBody([])
                for reader, held in zip(readers, (then, now), strict=True)
            ]
            changed, rest = _changed(*shown, *(held and held[1] for held in (then, now)))
            if at[0] == "notes":
                # Notes are for the speaker's own screen, which scrolls.
                changed = [{k: v for k, v in e.items() if k not in _ROOM} for e in changed]
            name = (now or old[at])[0]
            found.changed += [{"slide": number, "in": name} | entry for entry in changed]
            where = f"notes of slide {number}" if at[0] == "notes" else f'slide {number}, "{name}"'
            found.rest += [f"{where}: {line}" for line in rest]
            if at[0] != "notes":
                found.bodies.add((number, *at[1:]))
        before_lines, after_lines = (
            Counter(line for _, s in side.values() for line in _lines(s)) for side in (old, new)
        )
        found.read[slide.slide_id] = before_lines, after_lines
    return found


# A shape with a text frame, or a cell of a table with the width of its column.
_Holder = Any


def _bodies(slide: Any) -> dict[tuple[Any, ...], Any]:
    """Each text body's name and holder."""
    from coscribe_pptx.shown_text import text_shapes
    from coscribe_pptx.slide_text import walk

    found: dict[tuple[Any, ...], Any] = {
        ("shape", s.shape_id): (s.name, s) for s in text_shapes(slide.shapes)
    }
    for shape in walk(slide.shapes):
        if getattr(shape, "has_table", False):
            widths = [column.width for column in shape.table.columns]
            for r, row in enumerate(shape.table.rows):
                for c, cell in enumerate(row.cells):
                    name = f"{shape.name}, row {r + 1}, column {c + 1}"
                    width = sum(widths[c : c + max(cell.span_width, 1)])
                    found["cell", shape.shape_id, r, c] = name, (cell._tc, width, slide)
    if slide.has_notes_slide:
        for shape in text_shapes(slide.notes_slide.shapes):
            found["notes", shape.shape_id] = "notes", shape
    return found


def _element(holder: _Holder) -> Any:
    return holder[0] if isinstance(holder, tuple) else holder._element


def _marks(holder: _Holder) -> bytes:
    from lxml import etree

    body = _element(holder).find("{*}txBody")
    return bytes(etree.tostring(body, method="c14n", with_tail=False))


def _shown(reader: Any, holder: _Holder) -> Any:
    return reader.of_cell(*holder) if isinstance(holder, tuple) else reader.of_shape(holder)


def _lines(holder: _Holder) -> list[str]:
    from coscribe_pptx.text_edit import paragraph_text

    body = _element(holder).find("{*}txBody")
    said = [paragraph_text(p) for p in body.findall("{*}p")]
    return [line.strip() for text in said for line in text.replace("\v", "\n").split("\n")]


def _changed(
    was: Any, now: Any, old_holder: _Holder | None, new_holder: _Holder | None
) -> tuple[list[dict[str, Any]], list[str]]:
    """What a reader sees of the changed paragraphs, and what else differs in this text."""
    old, new = was.paragraphs, now.paragraphs
    pairs, gone, came = _paired([p.text for p in old], [p.text for p in new])
    entries: list[tuple[int, dict[str, Any]]] = []
    for i, j in pairs:
        entry = _reworded(old[i], new[j])
        if entry:
            entries.append((j, {"paragraph": j + 1} | entry))
    for j in came:
        if not new[j].text.strip():
            continue
        entry = {"paragraph": j + 1, "new": _cut(new[j].text), "format": _format(new[j])}
        entry |= _beside(new, j, came)
        if new[j].lines and new[j].lines > 1:
            entry["lines"] = f"about {new[j].lines}"
        entries.append((j, entry))
    entries += [(i, {"removed": _cut(old[i].text)}) for i in gone if old[i].text.strip()]
    said = [entry for _, entry in sorted(entries, key=lambda e: e[0])]
    past, before = now.past or 0.0, was.past or 0.0
    if said and past > _PAST and past > before + 0.1:
        much = f"about {past:.1f} lines taller than its box"
        much += f", was {before:.1f}" if before > _PAST else ""
        adjusts = _SHRINKS if now.box.get("fit") == "normAutofit" else _STAYS
        said[-1]["fits"] = f"no: {much}{adjusts}"
    for entry in said:
        if "was" in str(entry.get("lines")) or "fits" in entry:
            entry["advice"] = _ADVICE
    if old_holder is None or new_holder is None:
        # The object itself came or went, and is named as that.
        return said, []
    told = {j for j, entry in entries if "removed" not in entry and len(_parts(new[j])) <= _PARTS}
    rest = _rest(_element(old_holder), _element(new_holder), pairs, gone, came, told)
    return said, rest


def _rest(
    was: Any,
    now: Any,
    pairs: list[tuple[int, int]],
    gone: list[int],
    came: list[int],
    told: set[int],
) -> list[str]:
    """`told` numbers the paragraphs whose shown format is listed in full."""
    old_body, new_body = (node.find("{*}txBody") for node in (was, now))
    said = []
    for name in ("bodyPr", "lstStyle"):
        nodes = [body.find("{*}" + name) for body in (old_body, new_body)]
        marks = [_own_marks(node) for node in nodes]
        if line := difference(marks[0] - marks[1], marks[1] - marks[0]):
            said.append(f"text box: {line}")
        elif (nodes[0] is None) != (nodes[1] is None):
            said.append(f"text box: {'new' if nodes[0] is None else 'lost'} {name}")
    old, new = (body.findall("{*}p") for body in (old_body, new_body))
    lines: dict[str, list[int]] = defaultdict(list)
    for i, j in pairs:
        if line := _beside_what_is_shown(old[i], new[j], j in told):
            lines[line].append(j + 1)
    for j in came:
        marks_of = {m for m in deck_marks(new[j]) if j not in told or not TOLD.match(m)}
        if _text(new[j]).strip() and marks_of:
            lines[f"text format: {difference((), marks_of)}"].append(j + 1)
    said += [
        f"paragraph{'s' if len(at) > 1 else ''} {', '.join(map(str, at))}: {line}"
        for line, at in lines.items()
    ]
    for word, nodes in (("removed", [old[i] for i in gone]), ("added", [new[j] for j in came])):
        if empty := sum(not _text(node).strip() for node in nodes):
            said.append(f"{word}: {empty} empty paragraph{'s' if empty > 1 else ''}")
    return said


def _own_marks(node: Any) -> set[str]:
    if node is None:
        return set()
    return {f"{k}={v}" for k, v in node.attrib.items()} | set(xml_marks(node))


def _text(paragraph: Any) -> str:
    return "".join(node.text or "" for node in paragraph.iter("{*}t"))


def _beside_what_is_shown(was: Any, now: Any, told: bool) -> str:
    """What differs in a paragraph that was there before, but for what its entry in the list says
    when it is `told`."""
    old, new = _tidy(was), _tidy(now)
    if _xml(old) == _xml(new):
        return ""
    old_marks, new_marks = deck_marks(old), deck_marks(new)
    if told:
        old_marks, new_marks = (
            {m for m in marks if not TOLD.match(m)} for marks in (old_marks, new_marks)
        )
    said = []
    if line := difference(old_marks - new_marks, new_marks - old_marks):
        said.append(f"text format: {line}")
    others = [[_xml(node) for node in p if _name(node) not in _RUNS] for p in (old, new)]
    if others[0] != others[1]:
        said.append("a field, formula or other content in it")
    ends = [[_xml(node) for node in p.findall("{*}endParaRPr")] for p in (old, new)]
    if ends[0] != ends[1]:
        said.append("the format of words typed after it")
    # Named above already.
    listed = old_marks ^ new_marks
    if moved := _moved_marks(_untold(old, listed), _untold(new, listed)):
        said.append(f"text format, on other words than before: {moved}")
    if not said and not told:
        said.append("text format, on other words than before")
    return "; ".join(said)


_RUNS = {"pPr", "r", "br", "endParaRPr"}


# Runs of letters that have the same marks: how many, and which marks.
_Spans = tuple[tuple[int, tuple[str, ...]], ...]
_Words = list[tuple[str, _Spans]]


def _untold(paragraph: Any, listed: set[str]) -> _Words:
    """Each word with those of its marks that the list never says, and the letters they are on."""
    letters: list[tuple[str, tuple[str, ...]]] = []
    for run in paragraph.iter("{*}r", "{*}fld"):
        marks = tuple(sorted(m for m in deck_marks(run) if not TOLD.match(m) and m not in listed))
        letters += [(letter, marks) for letter in _text(run)]
    text = "".join(letter for letter, _ in letters)
    return [
        (
            word.group(),
            tuple(
                (len(list(same)), marks)
                for marks, same in groupby(ms for _, ms in letters[slice(*word.span())])
            ),
        )
        for word in A_WORD.finditer(text)
    ]


def _placed(spans: _Spans) -> _Spans:
    """What a word must share with the one it replaces. One of another length keeps its marks when
    only the piece without any of its own grew, as "m" to "km" before a raised 3."""
    if len(spans) == 1:
        return ((0, spans[0][1]),)
    shared = set.intersection(*(set(marks) for _, marks in spans))
    plain = [n for n, (_, marks) in enumerate(spans) if set(marks) == shared]
    return tuple((0 if plain == [n] else count, marks) for n, (count, marks) in enumerate(spans))


def _moved_marks(old: _Words, new: _Words) -> str:
    """The words whose marks differ from what they, or the words they took the place of, had."""
    runs = changed_runs([word for word, _ in old], [word for word, _ in new])
    found: list[str] = []
    i = j = 0
    for i1, i2, j1, j2 in [*runs, (len(old), len(old), len(new), len(new))]:
        found += [
            word for (_, had), (word, has) in zip(old[i:i1], new[j:j1], strict=True) if had != has
        ]
        if j1 < j2:
            found += _newly_marked(old[i1:i2], old[max(i1 - 1, 0) : i1 + 1], new[j1:j2])
        i, j = i2, j2
    quoted = [f'"{_cut(word, _QUOTED)}"' for word in found[:_PARTS]]
    more = f" and {len(found) - _PARTS} more" if len(found) > _PARTS else ""
    return ", ".join(quoted) + more


def _newly_marked(gone: _Words, beside: _Words, written: _Words) -> list[str]:
    """The written words that don't have the marks of the ones they replace, or stand beside."""
    if len(gone) == len(written):
        pairs = zip(gone, written, strict=True)
        return [word for (_, had), (word, has) in pairs if _placed(had) != _placed(has)]
    usual = {_placed(spans) for _, spans in gone or beside} or {((0, ()),)}
    if len(usual) > 1 and gone:
        # Which of them stands for which of the old ones can't be told.
        return [word for word, _ in written]
    # Between two that differ, the one with fewer marks is what plain writing gives.
    fewest = min(usual, key=lambda spans: sum(len(marks) for _, marks in spans))
    return [word for word, has in written if _placed(has) != fewest]


def _name(node: Any) -> str:
    return str(node.tag).rpartition("}")[2]


def _xml(node: Any) -> bytes:
    from lxml import etree

    return bytes(etree.tostring(node, method="c14n", with_tail=False))


def _tidy(paragraph: Any) -> Any:
    """Without marks of the spelling check, and with runs of one format as one run."""
    paragraph = deepcopy(paragraph)
    for node in list(paragraph.iter("{*}rPr", "{*}endParaRPr", "{*}defRPr", "{*}pPr")):
        for name in SPELLING & set(node.attrib):
            del node.attrib[name]
        if not len(node) and not node.attrib:
            node.getparent().remove(node)
    last = None
    for run in list(paragraph):
        if _name(run) != "r":
            last = None
            continue
        if last is not None and _format_xml(last) == _format_xml(run):
            last.find("{*}t").text = _text(last) + _text(run)
            paragraph.remove(run)
        else:
            last = run
    return paragraph


def _format_xml(run: Any) -> Iterable[bytes]:
    return [_xml(node) for node in run if _name(node) != "t"]


def _paired(old: list[str], new: list[str]) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Which earlier paragraph each one was, and those only one of the two has."""
    pairs: list[tuple[int, int]] = []
    gone: list[int] = []
    came: list[int] = []
    i = j = 0
    for i1, i2, j1, j2 in [*changed_runs(old, new), (len(old), len(old), len(new), len(new))]:
        pairs += zip(range(i, i1), range(j, j1), strict=True)
        alike = [(i1 + a, j1 + b) for a, b in best_pairs(old[i1:i2], new[j1:j2])]
        a, b = i1, j1
        for pa, pb in [*alike, (i2, j2)]:
            if pa - a == pb - b:
                # As many as there were: each was written anew where it stood.
                pairs += zip(range(a, pa), range(b, pb), strict=True)
            else:
                gone += range(a, pa)
                came += range(b, pb)
            a, b = pa + 1, pb + 1
        pairs += alike
        i, j = i2, j2
    return pairs, gone, came


def _reworded(was: Any, now: Any) -> dict[str, Any]:
    old, new = _parts(was), _parts(now)
    same = old == new or not was.text.strip()
    entry: dict[str, Any] = {}
    if was.text != now.text:
        entry = _both(was.text, now.text)
        entry["format"] = f"as before: {new[0]}" if old == new else _format(now)
    elif old != new:
        entry = {"text": _cut(now.text), "format": _format(now)}
    if not same:
        entry["format_was"] = _unlike(old, new)
    if entry and was.lines and now.lines and was.text.strip():
        if now.lines > was.lines:
            entry["lines"] = f"about {now.lines}, was {was.lines}"
        elif now.text != was.text:
            entry["lines"] = f"{now.lines}, as before" if now.lines == was.lines else "fewer"
    return entry


def _both(was: str, now: str) -> dict[str, Any]:
    was, now = from_the_difference(was, now, _SHOWN)
    entry = {"was": _cut(was), "now": _cut(now)}
    if differ_further_on(was, now, _SHOWN - 1):
        entry["not_shown"] = FURTHER_ON
    return entry


def _unlike(parts: list[str], others: list[str]) -> str:
    return ", ".join(p for p in parts if p not in others) or "the same but for what is new"


def _beside(paragraphs: list[Any], at: int, came: list[int]) -> dict[str, str]:
    """How a new paragraph's format compares with the nearest ones that were there before."""
    said: dict[str, str] = {}
    own = _parts(paragraphs[at])
    for step, name in ((1, "after"), (-1, "before")):
        other = at + step
        while 0 <= other < len(paragraphs) and (
            other in came or not paragraphs[other].text.strip()
        ):
            other += step
        if 0 <= other < len(paragraphs):
            its = _parts(paragraphs[other])
            if own == its:
                return {"beside": f"same format as paragraph {other + 1} {name} it"}
            said.setdefault(
                "beside", f"unlike paragraph {other + 1} {name} it: that is {_unlike(its, own)}"
            )
    return said


def _format(paragraph: Any) -> str:
    parts = _parts(paragraph)
    more = f", and {len(parts) - _PARTS} more" if len(parts) > _PARTS else ""
    return ", ".join(parts[:_PARTS]) + more


def _parts(paragraph: Any) -> list[str]:
    looks: Counter[str] = Counter()
    for run in paragraph.runs:
        if run.text.strip():
            looks[_letters(run.look)] += len(run.text)
    main = looks.most_common(1)[0][0] if looks else ""
    parts = [main or "no letters"]
    look = paragraph.look
    bullet = look.get("bullet", "")
    parts.append(f"bullet {bullet}" if bullet else "no bullet")
    if look.get("level", "1") != "1":
        parts.append(f"level {look['level']}")
    parts += [
        f"{_SAID[k]} {_length(k, v)}" for k, v in sorted(look.items()) if k in _SAID and _says(k, v)
    ]
    if len(looks) > 1:
        for run in paragraph.runs:
            if run.text.strip() and _letters(run.look) != main:
                parts.append(f'with "{_cut(run.text.strip(), _QUOTED)}" in {_letters(run.look)}')
    return parts


def _says(name: str, value: str) -> bool:
    if name == "lnSpc" and value == "spcPct 100000":
        return False
    return value not in ("", "0", "l", "none", "noStrike", "spcPts 0", "spcPct 0")


def _length(name: str, value: str) -> str:
    if name in ("left", "indent"):
        return f"{int(value) / 12700:.0f} pt" if value.lstrip("-").isdigit() else value
    kind, _, amount = value.partition(" ")
    if kind == "spcPts":
        return f"{int(amount) / 100:g} pt"
    if kind == "spcPct" and amount.isdigit():
        return f"{int(amount) / 1000:g}%"
    return {"ctr": "centred", "r": "right", "just": "justified"}.get(value, value)


def _letters(look: dict[str, str]) -> str:
    said = [f"{look.get('size', '18')} pt", look.get("face", "")]
    said.append("bold" if look.get("bold") else "not bold")
    said += [k for k in ("italic", "link") if look.get(k)]
    for kind, usual in (("underline", "sng"), ("strike", "sngStrike")):
        if _says(kind, value := look.get(kind, "")):
            said.append(kind if value == usual else f"{kind} {value}")
    if look.get("colour"):
        said.append(f"colour {look['colour']}")
    return " ".join(part for part in said if part)


def _cut(text: str, most: int = _SHOWN) -> str:
    text = text.replace("\v", " / ").replace("\n", " / ")
    return text if len(text) <= most else text[: most - 1] + "…"
