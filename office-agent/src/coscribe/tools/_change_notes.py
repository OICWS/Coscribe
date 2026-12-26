"""What differs between two Office files beside their words and values, as short lines.

The format engines decide that something differs (`compare_fields`, `compare`). This module only
says where it is and what it is, in words a person and a model can hold against the request. A
difference it has no words for keeps the engine's own name, so none is dropped (decision 0090)."""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator
from copy import deepcopy
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any
from zipfile import ZipFile

from ._compare_documents import A_WORD, best_pairs, changed_runs

_QUOTE = 60
_MARKS = 6
_ADDRESSES = 12


@dataclass
class Notes:
    changes: list[str] = field(default_factory=list)
    not_compared: list[str] = field(default_factory=list)
    new_sheets: dict[str, list[str]] = field(default_factory=dict)
    """What a sheet that was added holds, row by row."""
    drawn_from: set[int] = field(default_factory=set)
    """The slides with an object that draws from a part that differs; 0 for a part of no slide."""


def _local(tag: Any) -> str:
    return str(tag).rpartition("}")[2]


def _quote(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        return "an empty paragraph"
    return f'"{text if len(text) <= _QUOTE else text[: _QUOTE - 1] + "…"}"'


def difference(lost: Iterable[str], new: Iterable[str]) -> str:
    said = []
    for word, marks in (("lost", sorted(lost)), ("new", sorted(new))):
        if marks:
            more = f" and {len(marks) - _MARKS} more" if len(marks) > _MARKS else ""
            said.append(f"{word} {', '.join(marks[:_MARKS])}{more}")
    return "; ".join(said)


# Word. A field's value is (tag, attributes, text, children).
_SETTINGS = {"pPr", "rPr", "sdtPr"}
_TABLE_SETTINGS = {"tblPr", "tblGrid", "trPr", "tcPr"}
# Marks a program leaves for its next spelling check or layout.
_PASSING = {"proofErr", "lastRenderedPageBreak"}


def _attributes(node: Any) -> dict[str, str]:
    return {
        _local(name): value
        for name, value in node[1].items()
        if not _local(name).startswith("rsid") and _local(name) not in ("textId", "paraId")
    }


def _values(attributes: dict[str, str]) -> str:
    # One font named for four scripts is one setting.
    if len(set(attributes.values())) == 1:
        return next(iter(attributes.values()))
    return " ".join(v if k == "val" else f"{k}:{v}" for k, v in sorted(attributes.items()))


def _marks(node: Any, above: str = "") -> Iterator[str]:
    """The settings under a node, one word each: `b`, `sz=24`, `tcBorders/top=single`."""
    for child in node[3]:
        name = above + _local(child[0])
        values = _values(_attributes(child))
        if values or not child[3]:
            yield f"{name}={values}" if values else name
        yield from _marks(child, name + "/")


@dataclass
class _Paragraph:
    words: str
    spans: list[tuple[str, str]]
    marks: set[str]
    raw: str


def _word_paragraph(markup: Any, properties: Any) -> _Paragraph:
    spans: list[tuple[str, str]] = []
    marks = set(_marks(properties)) if properties is not None else set()

    def visit(node: Any, around: str) -> None:
        tag = _local(node[0])
        if tag in _PASSING:
            return
        settings = next((child for child in node[3] if _local(child[0]) in _SETTINGS), None)
        if settings is not None:
            marks.update(_marks(settings))
        own = repr(settings) if settings is not None else ""
        if tag == "t":
            if spans and spans[-1][0] == around:
                spans[-1] = around, spans[-1][1] + (node[2] or "")
            else:
                spans.append((around, node[2] or ""))
            return
        if tag not in ("p", "r"):
            own = f" {tag} {sorted(_attributes(node).items())} {own}"
            if not node[3] or tag in ("drawing", "pict", "object"):
                spans.append((f"{around}{own} {node!r}", ""))
                return
        for child in node[3]:
            if child is not settings:
                visit(child, around + own if tag != "p" else around)

    visit(markup, "")
    return _Paragraph("".join(text for _, text in spans), spans, marks, repr(properties))


def _word_paragraphs(fields: dict[str, Any]) -> list[_Paragraph]:
    count = sum(key.startswith("paragraph ID ") for key in fields)
    return [
        _word_paragraph(fields[f"paragraph {i}"], fields.get(f"paragraph properties {i}"))
        for i in range(1, count + 1)
    ]


def _word_look(was: _Paragraph, now: _Paragraph) -> str | None:
    # The format of words put into an empty paragraph is new, not changed.
    new = now.marks - was.marks if was.words.strip() else set()
    if said := difference(was.marks - now.marks, new):
        return said
    if was.words == now.words and was.spans != now.spans:
        same_look = [look for look, _ in was.spans] == [look for look, _ in now.spans]
        return "where it begins and ends" if same_look else "on other words, or an object there"
    if was.words == now.words:
        return "paragraph settings" if was.raw != now.raw else None
    held, holds = (Counter(look for look, text in p.spans if not text) for p in (was, now))
    if held != holds:
        ways = [word for word, n in (("lost", held - holds), ("new", holds - held)) if n]
        return f"{' and '.join(ways)} picture, field, break or other object"
    return "on other words" if _look_moved(was, now) else None


def _look_moved(was: _Paragraph, now: _Paragraph) -> bool:
    """Whether words that stayed look otherwise, in a paragraph where others changed."""
    old, new = ([look for look, text in p.spans for _ in text] for p in (was, now))
    if len(set(old)) == len(set(new)) == 1:
        return old[0] != new[0]
    # Words, so that a letter that both texts happen to have does not count as kept.
    a, b = ([(m[0], m.start()) for m in A_WORD.finditer(p.words)] for p in (was, now))
    i = j = 0
    for i1, i2, j1, j2 in [
        *changed_runs([w for w, _ in a], [w for w, _ in b]),
        (len(a), len(a), len(b), len(b)),
    ]:
        for (word, at), (_, to) in zip(a[i:i1], b[j:j1], strict=True):
            if old[at : at + len(word)] != new[to : to + len(word)]:
                return True
        i, j = i2, j2
    return False


def _word_tables(was: Any, now: Any, moved: bool) -> str | None:
    def settings(node: Any, found: dict[str, Any]) -> dict[str, Any]:
        for child in node[3]:
            if _local(child[0]) in _TABLE_SETTINGS:
                found.setdefault("counts", Counter())[repr(child)] += 1
                found.setdefault("marks", set()).update(_marks(child))
            settings(child, found)
        return found

    old, new = settings(was, {"counts": Counter()}), settings(now, {"counts": Counter()})
    if said := difference(
        old.get("marks", set()) - new.get("marks", set()),
        new.get("marks", set()) - old.get("marks", set()),
    ):
        return f"format of tables: {said}"
    if old["counts"] != new["counts"] and (
        not moved or old["counts"].total() == new["counts"].total()
    ):
        return "format of some table rows or cells"
    if moved or was == now:
        return None
    return "the order or nesting of tables, content controls or bookmarks"


def word_notes(before: bytes, after: bytes) -> Notes:
    import coscribe_docx

    old, new = coscribe_docx.compare_fields(before, after)
    lines, unpaired = _word_changed_paragraphs(_word_paragraphs(old), _word_paragraphs(new))
    if table := _word_tables(old["body structure"], new["body structure"], unpaired):
        lines.append(table)
    absent = object()
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key, absent), new.get(key, absent)
        if a == b or key.startswith("paragraph ") or key == "body structure":
            continue
        name = key
        if key.startswith("relationship "):
            link = b if b is not absent else a
            name = f"link to {link['Type'].rpartition('/')[2]} {link.get('Target', '')}"
        lines.append(_came_or_went(name, a is absent, b is absent))
    return Notes(lines)


def _word_changed_paragraphs(
    was: list[_Paragraph], now: list[_Paragraph]
) -> tuple[list[str], bool]:
    """What differs in paragraphs beside their words, and whether any came or went."""
    keys = [[repr((p.spans, sorted(p.marks), p.raw)) for p in side] for side in (was, now)]
    removed: list[_Paragraph] = []
    added: list[_Paragraph] = []
    looks: dict[str, list[str]] = defaultdict(list)
    for i1, i2, j1, j2 in changed_runs(keys[0], keys[1]):
        gone, came = was[i1:i2], now[j1:j2]
        if len(gone) == len(came):
            pairs = [(n, n) for n in range(len(gone))]
        else:
            pairs = best_pairs([p.words for p in gone], [p.words for p in came])
        for i, j in pairs:
            if look := _word_look(gone[i], came[j]):
                looks[look].append(_quote(came[j].words))
        kept, new = {i for i, _ in pairs}, {j for _, j in pairs}
        removed += [p for n, p in enumerate(gone) if n not in kept]
        added += [p for n, p in enumerate(came) if n not in new]
    lines = [f"format of {_where('', at)}: {look}" for look, at in looks.items()]
    for word, side, other in (("removed", removed, added), ("added", added, removed)):
        lines += [
            f"{word}: a paragraph with a picture, field or break, {_quote(p.words)}"
            for p in side
            if any(not text for _, text in p.spans)
        ]
        # An empty one that got words is the text list's business.
        blank = sum(not p.words.strip() for p in side)
        count = blank - sum(bool(p.words.strip()) for p in other)
        if count > 0:
            lines.append(f"{word}: {count} empty paragraphs")
    return lines, bool(removed or added)


def _came_or_went(name: str, came: bool, went: bool) -> str:
    return f"{'added: ' if came else 'removed: ' if went else ''}{name}"


# PowerPoint
_SHAPE_FIELD = re.compile(r"(\S+) slide (\d+) shape (\d+)(?: row (\d+) col (\d+))?")
SPELLING = {"lang", "altLang", "dirty", "err", "smtClean", "noProof", "bmk"}
_TEXT_ENDS = {"p", "br"}
# The marks that `_deck_texts.py` puts in words.
TOLD = re.compile(
    r"(?:b|i|u|sz|strike|marL|indent|algn|lvl)=|(?:latin|buNone|buChar|buAutoNum|solidFill|lnSpc|spcBef|spcAft)\b"
)
_EMU = 12700


def xml_marks(node: Any, above: str = "") -> Iterator[str]:
    for child in node:
        if not isinstance(child.tag, str):
            continue
        name = above + _local(child.tag)
        values = _values({_local(k): v for k, v in child.attrib.items()})
        if values or not len(child):
            yield f"{name}={values}" if values else name
        yield from xml_marks(child, name + "/")


def deck_marks(node: Any) -> set[str]:
    """The format marks written in the runs and paragraphs under `node`."""
    return _deck_text(node)[2]


def _deck_text(body: Any) -> tuple[str, list[tuple[str, str]], set[str]]:
    spans: list[tuple[str, str]] = []
    marks: set[str] = set()
    for node in body.iter():
        name = _local(node.tag)
        if name in ("rPr", "pPr", "bodyPr", "lstStyle"):
            here = {f"{k}={v}" for k, v in node.attrib.items() if _local(k) not in SPELLING}
            here |= set(xml_marks(node))
            marks |= here if name in ("rPr", "pPr") else {f"{name}/{mark}" for mark in here}
            spans.append((name + repr(sorted(here)), ""))
        elif name == "t":
            text = node.text or ""
            if len(spans) > 1 and spans[-2][1] and spans[-1] == (spans[-2][0], ""):
                spans[-2:] = [(spans[-1][0], spans[-2][1] + text)]
            elif spans and not spans[-1][1]:
                spans[-1] = spans[-1][0], text
            else:
                spans.append(("", text))
        elif name in _TEXT_ENDS or name == "fld":
            spans.append((name, "\n"))
    return "".join(text for _, text in spans), spans, marks


def _deck_look(was: Any, now: Any) -> str | None:
    old, new = _deck_text(was), _deck_text(now)
    if said := difference(old[2] - new[2], new[2] - old[2]):
        return f"text format: {said}"
    if old[0] == new[0]:
        return "text settings" if old[1] == new[1] else "text format, on other words than before"
    return None


def _deck_shapes(slide: Any) -> dict[int, Any]:
    """Every object of the slide by its number, also those inside groups."""
    return {
        int(name.get("id")): name.getparent().getparent()
        for name in slide._element.iter("{*}cNvPr")
        if (name.get("id") or "").isdigit()
    }


def _shape_name(shape: Any) -> str:
    named = next(shape.iter("{*}cNvPr"), None)
    return str(named.get("name") or "without a name") if named is not None else "?"


def _frame(shape: Any) -> dict[str, float]:
    transform = next(shape.iter("{*}xfrm"), None)
    found = {}
    for tag, names in (("off", ("left", "top")), ("ext", ("width", "height"))):
        node = transform.find("{*}" + tag) if transform is not None else None
        for attribute, name in zip(
            ("x", "y") if tag == "off" else ("cx", "cy"), names, strict=True
        ):
            if node is not None and node.get(attribute):
                found[name] = int(node.get(attribute)) / _EMU
    return found


def _cell(shape: Any, row: str, col: str) -> Any:
    rows = list(shape.iter("{*}tr"))
    return rows[int(row)].findall("{*}tc")[int(col)].find("{*}txBody")


def _deck_field(name: str, was: Any, now: Any, at: tuple[str, str] | None) -> str | None:
    if name in ("text", "cell"):
        bodies = [_cell(s, *at) if at else s.find("{*}txBody") for s in (was, now)]
        if None in bodies:
            return "text box"
        look = _deck_look(*bodies)
        return f"row {int(at[0]) + 1}, column {int(at[1]) + 1}: {look}" if look and at else look
    old, new = _frame(was).get(name), _frame(now).get(name)
    if name in ("left", "top", "width", "height"):
        return f"{name} {_points(old)} to {_points(new)}"
    return name


def _points(value: float | None) -> str:
    return (
        "from the layout"
        if value is None
        else f"{value:g} pt"
        if value % 1 == 0
        else (f"{value:.1f} pt")
    )


def _own_xml(shape: Any) -> bytes:
    """The object without its text, place and size, which have fields of their own."""
    from lxml import etree

    shape = deepcopy(shape)
    for tag in ("txBody", "off", "ext"):
        for node in list(shape.iter("{*}" + tag)):
            if tag == "txBody" or _local(node.getparent().tag) == "xfrm":
                node.getparent().remove(node)
    for inner in [n for n in shape if n.find("./*/{*}cNvPr") is not None]:
        shape.remove(inner)
    return bytes(etree.tostring(shape, method="c14n", with_tail=False))


def _table_looks(was: Any, now: Any) -> list[str]:
    """The cells of a table with another fill, border or margin, row by row. Nothing where the
    table differs in more than that."""
    grids = [[row.findall("{*}tc") for row in shape.iter("{*}tr")] for shape in (was, now)]
    if [len(row) for row in grids[0]] != [len(row) for row in grids[1]]:
        return []
    rest = []
    for shape in (was, now):
        shape = deepcopy(shape)
        for node in list(shape.iter("{*}tcPr")):
            node.getparent().remove(node)
        rest.append(_own_xml(shape))
    if rest[0] != rest[1]:
        return []
    rows: dict[tuple[int, str], list[int]] = defaultdict(list)
    for r, pair in enumerate(zip(*grids, strict=True), 1):
        for c, (old, new) in enumerate(zip(*pair, strict=True), 1):
            looks = [
                {f"{k}={v}" for k, v in p.attrib.items()} | set(xml_marks(p))
                if (p := cell.find("{*}tcPr")) is not None
                else set()
                for cell in (old, new)
            ]
            if said := difference(looks[0] - looks[1], looks[1] - looks[0]):
                rows[r, said].append(c)
    return [
        f"row {r}, columns {', '.join(map(str, columns))}: {said}"
        for (r, said), columns in rows.items()
    ]


def _slide_objects(was: Any, now: Any) -> list[str]:
    old, new = _deck_shapes(was), _deck_shapes(now)
    said = [f'added "{_shape_name(new[n])}"' for n in new.keys() - old.keys()]
    said += [f'removed "{_shape_name(old[n])}"' for n in old.keys() - new.keys()]
    for number in old.keys() & new.keys():
        if _own_xml(old[number]) != _own_xml(new[number]):
            name = _shape_name(new[number])
            cells = _table_looks(old[number], new[number])
            said += [f'"{name}", {line}' for line in cells]
            if not cells:
                said.append(f'settings of "{name}"')
    # Those that both have, in drawing order, each with the group it is in.
    orders = [
        [(n, _group_of(shapes[n])) for n in shapes if n in old and n in new]
        for shapes in (old, new)
    ]
    if orders[0] != orders[1]:
        said.append("which object is drawn over which, or in which group")
    if _around_objects(was) != _around_objects(now):
        said.append("other settings of the slide")
    return sorted(said)


def _group_of(shape: Any) -> str | None:
    named = shape.getparent().find("./{*}nvGrpSpPr/{*}cNvPr")
    return named.get("id") if named is not None else None


def _around_objects(slide: Any) -> bytes:
    """The slide without its objects: background, colours, transition, animation."""
    from lxml import etree

    root = deepcopy(slide._element)
    for name in list(root.iterfind("{*}cSld/{*}spTree/*/*/{*}cNvPr")):
        if (name.get("id") or "").isdigit():
            shape = name.getparent().getparent()
            shape.getparent().remove(shape)
    return bytes(etree.tostring(root, method="c14n"))


def _slide_links(was: Any, now: Any, number: int) -> list[str]:
    def links(slide: Any) -> set[str]:
        return {
            f"{link.reltype.rpartition('/')[2]} {link.target_ref}"
            for link in slide.part.rels.values()
            # Notes that came or went are named themselves.
            if link.reltype.rpartition("/")[2] != "notesSlide"
        }

    said = difference(links(was) - links(now), links(now) - links(was))
    if not said:
        old, new = (
            {name: link.target_ref for name, link in slide.part.rels.items()}
            for slide in (was, now)
        )
        said = "" if old.items() <= new.items() else "which one an object shows"
    return [f"slide {number}, links and pictures: {said}"] if said else []


def _slide_notes(was: Any, now: Any, number: int) -> list[str]:
    """What differs in a slide's notes beside their text, which another list has."""
    old, new = _deck_shapes(was.notes_slide), _deck_shapes(now.notes_slide)
    same = old.keys() == new.keys() and all(
        _frame(old[n]) == _frame(new[n]) and _own_xml(old[n]) == _own_xml(new[n]) for n in old
    )
    same = same and _around_objects(was.notes_slide) == _around_objects(now.notes_slide)
    return [] if same else [f"notes of slide {number}: objects or settings"]


_SHARED_PARTS = ("ppt/slides/", "ppt/slideLayouts/", "ppt/slideMasters/", "ppt/notesSlides/")


def _held_by_slides(slides: dict[int, Any]) -> dict[str, tuple[str, int]]:
    """The notes, chart or other part that belongs to a slide."""
    found: dict[str, tuple[str, int]] = {}
    for number, slide in slides.items():
        found[str(slide.part.partname).lstrip("/")] = "slide", number
        for link in slide.part.rels.values():
            kind = link.reltype.rpartition("/")[2]
            if not link.is_external and kind != "slideLayout":
                part = str(link.target_part.partname).lstrip("/")
                found.setdefault(part, ("notes" if kind == "notesSlide" else kind, number))
                if kind != "notesSlide":
                    _held_behind(link.target_part, kind, number, found)
    return found


def _held_behind(part: Any, kind: str, number: int, found: dict[str, tuple[str, int]]) -> None:
    """The parts that a chart or another object of a slide draws from, such as its workbook."""
    for link in part.rels.values():
        name = "" if link.is_external else str(link.target_part.partname).lstrip("/")
        if name and name not in found and not name.startswith(_SHARED_PARTS):
            behind = f"{link.reltype.rpartition('/')[2]} behind the {kind}"
            found[name] = behind, number
            _held_behind(link.target_part, kind, number, found)


def _whose(key: str) -> str:
    """The part whose links a `.rels` part holds; any other part is its own."""
    return key.replace("_rels/", "").removesuffix(".rels") if key.endswith(".rels") else key


def _parts_drawn_from(
    parts: list[str], held: dict[str, tuple[str, int]], both: Collection[str], notes: Notes
) -> None:
    """Notes the slides whose objects draw from a part that differs, and what of it no list says.
    `both` names the parts that the deck had and has."""
    charted = {held[part][1] for part in both if held[part][0] == "chart"}
    for key in parts:
        owner = _whose(key)
        kind, number = held.get(owner, ("", 0))
        if kind in ("slide", "notes", "image") or key.startswith(("added slide", "[Content")):
            continue
        notes.drawn_from.add(number)
        # A chart is no proof of what its workbook says, unless both came or went.
        if kind == "package behind the chart" and (owner in both or number in charted):
            notes.not_compared.append(f"slide {number}: the cells of the workbook behind a chart")


def deck_notes(before: bytes, after: bytes, told: Collection[tuple[Any, ...]] = ()) -> Notes:
    """`told` numbers the texts, by slide, shape and cell, that another list has in full."""
    from coscribe_pptx import verification
    from pptx import Presentation

    report = verification.compare(before, after)
    notes = Notes()
    old_deck, new_deck = (Presentation(BytesIO(data)) for data in (before, after))
    old, new = ({n: s for n, s in enumerate(d.slides, 1)} for d in (old_deck, new_deck))
    later = {slide.slide_id: number for number, slide in new.items()}
    by_shape: dict[tuple[int, int], list[str]] = defaultdict(list)
    parts: list[str] = []
    for key in report.collateral:
        match = _SHAPE_FIELD.fullmatch(key)
        if match is None:
            parts.append(key)
            continue
        name, slide, shape, row, col = match.groups()
        then, now = old[int(slide)], new[later[old[int(slide)].slide_id]]
        pair = [_deck_shapes(s).get(int(shape)) for s in (then, now)]
        at = later[then.slide_id], int(shape)
        if None in pair:
            # Named with the slide: the object itself came or went.
            by_shape.setdefault(at, [])
            if str(then.part.partname).lstrip("/") not in report.collateral:
                by_shape[at].append(name)
            continue
        by_shape.setdefault(at, [])
        cell = (row, col) if row is not None else None
        # Told elsewhere, beside the words.
        if name in ("text", "cell") and (*at, *map(int, cell or ())) in told:
            continue
        said = _deck_field(name, pair[0], pair[1], cell)
        if said:
            by_shape[at].append(said)
    for (slide_at, shape_at), said_of in sorted(by_shape.items()):
        shape_now = _deck_shapes(new[slide_at]).get(shape_at)
        if said_of:
            label = _shape_name(shape_now) if shape_now is not None else f"object {shape_at}"
            notes.changes.append(f'slide {slide_at}, "{label}": {"; ".join(said_of)}')
    before_parts = _held_by_slides(old)
    after_parts = _held_by_slides(new)
    held = before_parts | after_parts
    for key in report.unverified:
        part = key.removeprefix("Missing or ambiguous slide: ")
        if part != key and part in before_parts:
            notes.changes.append(f"removed: slide {before_parts[part][1]}")
            parts = [p for p in parts if part not in p and posixpath.basename(part) not in p]
        else:
            notes.not_compared.append(key)
    if first := _first_notes_master(before, after):
        parts = [p for p in parts if p not in first]
        notes.changes.append("added: the notes master that a deck's first notes need")
    for slide in old.values():
        if at_now := later.get(slide.slide_id):
            notes.changes += _slide_rest(slide, new[at_now], at_now)
    notes.changes += _other_types(before, after)
    _parts_drawn_from(parts, held, before_parts.keys() & after_parts.keys(), notes)
    for key in parts:
        notes.changes += _deck_part(key, parts, held, before_parts, old, new, later, by_shape)
    notes.changes = list(dict.fromkeys(notes.changes))
    return notes


def _slide_rest(was: Any, now: Any, number: int) -> list[str]:
    """A slide is held against itself whatever the report names: a field of it that is told can
    stand for more than what was said of it."""
    said = [f"slide {number}: {line}" for line in _slide_objects(was, now)]
    if was.has_notes_slide and now.has_notes_slide:
        said += _slide_notes(was, now, number)
    return said


def _first_notes_master(before: bytes, after: bytes) -> set[str]:
    """The parts that differ only because the deck got the notes master, with a theme of its own,
    that its first notes need. A presentation part that says anything else new is not one."""
    from lxml import etree

    with ZipFile(BytesIO(before)) as old, ZipFile(BytesIO(after)) as new:
        was, now = set(old.namelist()), set(new.namelist())
        masters = {name for name in now if name.startswith("ppt/notesMasters/")}
        if not masters or any(name.startswith("ppt/notesMasters/") for name in was):
            return set()
        themes = {
            posixpath.normpath(posixpath.join("ppt/notesMasters", link.get("Target", "")))
            for name in masters
            if name.endswith(".rels")
            for link in etree.fromstring(new.read(name))
        }
        found = masters | (themes - was)
        for name, tags in (
            ("ppt/presentation.xml", "{*}notesMasterIdLst"),
            ("ppt/_rels/presentation.xml.rels", "{*}Relationship"),
        ):
            sides = []
            for package in (old, new):
                root = etree.fromstring(package.read(name))
                for node in list(root.iterfind(tags)):
                    if "Type" not in node.attrib or node.get("Type").endswith("/notesMaster"):
                        root.remove(node)
                links = sorted(etree.tostring(n, method="c14n", with_tail=False) for n in root)
                sides.append((dict(root.attrib), links))
            if sides[0] == sides[1]:
                found.add(name)
    return found


def _other_types(before: bytes, after: bytes) -> list[str]:
    """The parts of both files that one of them calls another kind of part."""
    from lxml import etree

    sides = []
    for data in (before, after):
        with ZipFile(BytesIO(data)) as package:
            root = etree.fromstring(package.read("[Content_Types].xml"))
            usual = {
                n.get("Extension", "").lower(): n.get("ContentType")
                for n in root.iterfind("{*}Default")
            }
            own = {n.get("PartName"): n.get("ContentType") for n in root.iterfind("{*}Override")}
            sides.append(
                {
                    name: own.get(f"/{name}", usual.get(name.rpartition(".")[2].lower()))
                    for name in package.namelist()
                    if name != "[Content_Types].xml" and not name.endswith("/")
                }
            )
    old, new = sides
    return [f"{n}: the kind of part" for n in sorted(old.keys() & new.keys()) if old[n] != new[n]]


def _deck_part(
    key: str,
    parts: list[str],
    held: dict[str, tuple[str, int]],
    before_parts: dict[str, tuple[str, int]],
    old: dict[int, Any],
    new: dict[int, Any],
    later: dict[int, int],
    by_shape: dict[tuple[int, int], list[str]],
) -> list[str]:
    if key.startswith("added slide "):
        kind_at = held.get(key.removeprefix("added slide "))
        return [f"added: slide {kind_at[1]}"] if kind_at else [key]
    if key == "[Content_Types].xml":
        # It lists the parts, so one that came or went is in it too.
        return []
    owner = _whose(key)
    if owner != key and owner in parts and owner not in before_parts:
        return []
    if owner in before_parts and before_parts[owner][0] == "slide":
        then = old[before_parts[owner][1]]
        number = later.get(then.slide_id)
        if number is None:
            return []
        if owner != key:
            return _slide_links(then, new[number], number)
        return [f"slide {number}: {said}" for said in _slide_objects(then, new[number])]
    if owner in held and owner == key:
        kind, number = held[owner]
        if kind == "notes" and owner in before_parts:
            slides = old[before_parts[owner][1]], new[number]
            return _slide_notes(*slides, number)
        return [_came_or_went(f"{kind} of slide {number}", owner not in before_parts, False)]
    if owner in held and owner in before_parts:
        return ["links of the {} of slide {}".format(*held[owner])]
    return [] if owner in held else [key]


# Excel
_LOOK = ("number format", "font", "fill", "border", "alignment", "protection", "text prefix")
_ON_A_SHEET = ("chart", "object", "table", "rule", "validation", "merge")
_ROWS = 12
_ROW = 600
_NEW_SHEETS = 3


def book_notes(before: bytes, after: bytes) -> Notes:
    import coscribe_xlsx

    old, new, gaps = coscribe_xlsx.compare_fields(before, after)
    report = coscribe_xlsx.Scope(old).differences(new)
    notes = Notes()
    held = [{key[0] for key in side if key[1] == "sheet"} for side in (old, new)]
    # A sheet that came or went is one change, not one for everything in it.
    whole = held[0] ^ held[1]
    notes.changes += [f"new formula error in {error}" for error in report.new_errors]
    listed = sorted(held[1] - held[0])[:_NEW_SHEETS]
    notes.new_sheets = {name: _sheet_rows(name, new) for name in listed}
    grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
    results = 0
    absent = object()
    for key in sorted(old.keys() | new.keys()):
        sheet, kind, address = key
        a, b = old.get(key, absent), new.get(key, absent)
        if a == b or sheet in whole or kind == "cell" or key in gaps:
            continue
        if kind == "sheet order" and whole:
            both = [[name for name in order if name not in whole] for order in (a, b)]
            if both[0] == both[1]:
                continue
        if kind == "recalculated":
            results += b is not absent
            continue
        name = kind
        if kind == "style" and a is not absent and b is not absent:
            parts = [part for part, x, y in zip(_LOOK, a, b, strict=False) if x != y]
            name = " and ".join(parts) or kind
        elif kind in ("setting", "related", "document property"):
            name, address = f"{kind.replace('related', 'part')} {address}", ""
        grouped[_came_or_went(name, a is absent, b is absent), sheet].append(address)
    by_name: dict[str, list[str]] = defaultdict(list)
    for (name, sheet), addresses in sorted(grouped.items()):
        by_name[name].append(_where(sheet, [a for a in addresses if a]))
    for name, places in by_name.items():
        where = _where("", [place for place in places if place])
        notes.changes.append(f"{name} of {where}" if where else name)
    if results:
        notes.changes.append(f"stored results of {results} formulas")
    empty = [key for key, why in report.unverified.items() if why == "missing_formula_cache"]
    if empty:
        where = _where("", sorted(f"{sheet}!{address}" for sheet, _, address in empty))
        notes.changes.append(f"no stored result yet (Excel works it out on opening): {where}")
    notes.not_compared += [
        f"{coscribe_xlsx.describe(key)}: {why}" for key, why in sorted(gaps.items())
    ]
    return notes


def _sheet_rows(sheet: str, fields: dict[Any, Any]) -> list[str]:
    from coscribe_xlsx import value_text
    from openpyxl.utils.cell import coordinate_from_string

    rows: dict[int, list[str]] = defaultdict(list)
    others: list[str] = []
    for (name, kind, address), value in fields.items():
        if name != sheet:
            continue
        if kind in _ON_A_SHEET:
            others.append(f"{kind} {address}".strip())
        if kind != "cell":
            continue
        formula = value[0] == "f"
        said = f"{address} {value_text(value[1], formula)}"
        result = fields.get((sheet, "recalculated", address))
        if formula:
            shown = result[1] if result and result[1] is not None else "no result yet"
            said += f" -> {shown}"
        rows[coordinate_from_string(address)[1]].append(said)
    listed = [" | ".join(rows[number]) for number in sorted(rows)]
    listed = [row if len(row) <= _ROW else row[: _ROW - 1] + "…" for row in listed]
    if len(listed) > _ROWS:
        listed[_ROWS:] = [f"and {len(listed) - _ROWS} more rows"]
    return listed + sorted(others)[:_ADDRESSES]


def _where(sheet: str, addresses: list[str]) -> str:
    listed = ", ".join(addresses[:_ADDRESSES])
    if len(addresses) > _ADDRESSES:
        listed += f" and {len(addresses) - _ADDRESSES} more"
    return f"{sheet}!{listed}" if sheet and listed else sheet or listed


NOTES: dict[str, Callable[..., Notes]] = {
    "word": word_notes,
    "deck": deck_notes,
    "book": book_notes,
}
