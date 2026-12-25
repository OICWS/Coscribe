"""Each paragraph of a deck that a write changed, with what is otherwise looked up by script after
an edit: its format as shown, whether a new one looks like the paragraph beside it, how many lines
it takes now and took before, and whether its box still holds the text."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from ._compare_documents import best_pairs, changed_runs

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
    read: dict[int, Counter[str]] = field(default_factory=dict)
    """By slide id: every line read here, so that no other list says it again."""
    count: int = 0
    """How many slides the later file has."""
    bodies: set[tuple[int, int]] = field(default_factory=set)
    """(slide number now, shape) whose text format is told in full by `changed`."""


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
            changed = _changed(*shown)
            if at[0] == "notes":
                # Notes are for the speaker's own screen, which scrolls.
                changed = [{k: v for k, v in e.items() if k not in _ROOM} for e in changed]
            name = (now or old[at])[0]
            found.changed += [{"slide": number, "in": name} | entry for entry in changed]
            if changed and at[0] == "shape":
                found.bodies.add((number, at[1]))
        lines = [
            Counter(line for _, s in side.values() for line in _lines(s)) for side in (old, new)
        ]
        found.read[slide.slide_id] = lines[0] | lines[1]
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


def _changed(was: Any, now: Any) -> list[dict[str, Any]]:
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
    return said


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
        entry = {"was": _cut(was.text), "now": _cut(now.text)}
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
    return value not in ("", "0", "l", "none", "noStrike", "spcPts 0", "spcPct 0", "spcPct 100000")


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
    said += [k for k in ("underline", "strike") if _says(k, look.get(k, ""))]
    if look.get("colour"):
        said.append(f"colour {look['colour']}")
    return " ".join(part for part in said if part)


def _cut(text: str, most: int = _SHOWN) -> str:
    text = text.replace("\v", " / ").replace("\n", " / ")
    return text if len(text) <= most else text[: most - 1] + "…"
