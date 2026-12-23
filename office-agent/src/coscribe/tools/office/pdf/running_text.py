"""A line drawn the same way on every page, such as a running header or a "Page N" label, found in
each page's own content stream and rewritten there in the page's own font, or copied from the
nearest page that has it onto one that lacks it (a page put in from another PDF)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

from .running_fonts import _Font, _FontPool, _fonts_of, _resources

_SHOW = {b"Tj", b"TJ", b"'", b'"'}
_MOVE = {b"Td", b"TD", b"Tm", b"T*"}
# Ops copied with a label: they set how its text looks, never draw anything else.
_STATE = {
    b"Tf", b"Tc", b"Tw", b"Tz", b"TL", b"Ts", b"Tr", b"g", b"G", b"rg", b"RG", b"k", b"K",
    b"cs", b"CS", b"sc", b"SC", b"scn", b"SCN", b"gs",
}  # fmt: skip
_NUMBER = "{n}"
# Stands where text does not read on, so no label is found across it.
_BREAK = "\0"
# A running header or footer sits in the top or bottom 15% of the page, outside the body.
_MARGIN = 0.35
# Text further on than this many times its size stands for itself: a year at the right of a footer
# is not the number of the "Page" at its left.
_LABEL_GAP = 3.0


@dataclass
class _Run:
    """One text-showing op: where it is, its font, and its characters with their codes."""

    op: int
    font: str
    size: float
    mover: int | None
    first_in_mover: bool
    scale: float
    ctm_scale: float
    y: float
    begin: int
    codes: list[bytes] = field(default_factory=list)
    chars: list[str] = field(default_factory=list)
    hscale: float = 1.0
    spacing: float = 0.0
    # Where it starts and ends on the page.
    start: tuple[float, float] = (0.0, 0.0)
    end: tuple[float, float] = (0.0, 0.0)
    # The characters a wide space inside the op sets apart from those before them.
    apart: set[int] = field(default_factory=set)

    def goes_on_from(self, other: _Run) -> bool:
        """Whether it reads on from `other`: next on the same line, close to its end."""
        size = max(abs(other.size * other.scale), abs(self.size * self.scale))
        along = (other.end[0] - other.start[0], other.end[1] - other.start[1])
        length = (along[0] ** 2 + along[1] ** 2) ** 0.5
        if not length:
            return False
        step = (self.start[0] - other.start[0], self.start[1] - other.start[1])
        off_line = abs(along[0] * step[1] - along[1] * step[0]) / length
        ahead = (along[0] * step[0] + along[1] * step[1]) / length
        return bool(off_line <= size / 2 and -size / 2 <= ahead <= length + _LABEL_GAP * size)


@dataclass
class _Text:
    """The text state a `q` saves and a `Q` restores along with the transformation."""

    font: str = ""
    size: float = 0.0
    leading: float = 0.0
    hscale: float = 1.0
    spacing: float = 0.0

    def set(self, name: bytes, operands: list[Any]) -> None:
        if name == b"Tf":
            self.font, self.size = str(operands[0]), float(operands[1])
        elif name == b"TL":
            self.leading = float(operands[0])
        elif name == b"Tz":
            self.hscale = float(operands[0]) / 100
        elif name == b"Tc":
            self.spacing = float(operands[0])


def _raw(value: Any) -> bytes:
    original = getattr(value, "original_bytes", None)
    if original is not None:
        return bytes(original)
    if isinstance(value, bytes):
        return bytes(value)
    return str(value).encode("latin-1", "replace")


def _multiply(a: list[float], b: list[float]) -> list[float]:
    return [
        a[0] * b[0] + a[1] * b[2],
        a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2],
        a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4],
        a[4] * b[1] + a[5] * b[3] + b[5],
    ]


_IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def _runs(ops: list[Any], fonts: dict[str, _Font]) -> tuple[list[_Run], list[list[float]]]:
    """Every text-showing op of a page, and the transformation in force at each op."""
    runs: list[_Run] = []
    ctm, text = list(_IDENTITY), _Text()
    stack: list[tuple[list[float], _Text]] = []
    line = list(_IDENTITY)
    mover: int | None = None
    shown_since_move = False
    begin = 0
    advance = 0.0  # how far the text shown since the line start reaches
    ctms: list[list[float]] = []
    for index, (operands, name) in enumerate(ops):
        ctms.append(ctm)
        if name == b"q":
            stack.append((ctm, replace(text)))
        elif name == b"Q" and stack:
            ctm, text = stack.pop()
        elif name == b"cm":
            ctm = _multiply([float(v) for v in operands], ctm)
        elif name == b"BT":
            line, mover, begin, advance = list(_IDENTITY), None, index, 0.0
        elif name in (b"Tf", b"TL", b"Tz", b"Tc"):
            text.set(name, operands)
        elif name in _MOVE:
            line, text.leading = _moved(name, operands, line, text.leading)
            mover, shown_since_move, advance = index, False, 0.0
        elif name in _SHOW:
            if name in (b"'", b'"'):
                line = _multiply([1, 0, 0, 1, 0, -text.leading], line)
                mover, shown_since_move, advance = index, False, 0.0
            placed = _multiply(line, ctm)
            run = _Run(
                op=index,
                font=text.font,
                size=text.size,
                mover=mover,
                first_in_mover=not shown_since_move,
                scale=(placed[0] ** 2 + placed[1] ** 2) ** 0.5 or 1.0,
                ctm_scale=(ctm[0] ** 2 + ctm[1] ** 2) ** 0.5 or 1.0,
                y=placed[5],
                begin=begin,
                hscale=text.hscale,
                spacing=text.spacing,
            )
            shown_since_move = True
            strings = operands[-1] if name == b"TJ" else [operands[-1]]
            width, first, last = _decode(run, strings, fonts.get(text.font))
            run.start = _point(placed, advance + first)
            run.end = _point(placed, advance + last)
            advance += width
            runs.append(run)
    return runs, ctms


def _moved(
    name: bytes, operands: list[Any], line: list[float], leading: float
) -> tuple[list[float], float]:
    """The line matrix and leading after a line-moving op."""
    if name == b"Tm":
        return [float(v) for v in operands], leading
    tx, ty = (0.0, -leading) if name == b"T*" else (float(v) for v in operands)
    if name == b"TD":
        leading = -ty
    return _multiply([1, 0, 0, 1, tx, ty], line), leading


def _point(matrix: list[float], along: float) -> tuple[float, float]:
    return matrix[0] * along + matrix[4], matrix[1] * along + matrix[5]


def _decode(run: _Run, strings: list[Any], decoder: _Font | None) -> tuple[float, float, float]:
    """Reads what the op shows into `run`; returns how far it moves along the line, and where on
    the way its characters start and end."""

    def along(ems: float) -> float:
        return (ems * run.size + len(run.codes) * run.spacing) * run.hscale

    ems = first = last = 0.0
    for item in strings:
        if isinstance(item, (int, float)):
            ems -= float(item) / 1000
            if -float(item) / 1000 > _LABEL_GAP:
                run.apart.add(len(run.chars))
            continue
        if decoder is None:
            continue
        codes = decoder.split(_raw(item))
        if codes and not run.codes:
            first = along(ems)
        ems += decoder.measure(codes)
        for code in codes:
            run.codes.append(code)
            run.chars.append(decoder.text.get(code, "\ufffd"))
        if codes:
            last = along(ems)
    return along(ems), first, last


def _pattern(text: str) -> re.Pattern[str]:
    parts = []
    for piece in re.split(r"(\{n\}|\s+)", text.strip()):
        if piece == _NUMBER:
            parts.append(r"(\d+)")
        elif piece.isspace():
            parts.append(r"\s*")
        elif piece:
            parts.append(r"\s*".join(re.escape(c) for c in piece))
    return re.compile(r"\s*".join(p for p in parts if p != r"\s*"))


@dataclass
class _Found:
    runs: list[_Run]
    digits: list[tuple[int, int]]  # (index into runs, char index) of each digit of the number
    # False when the label's first op shows other text before it, whose place its line start sets.
    owns_start: bool = True
    # False when its ops also show other text, before or after it.
    alone: bool = True
    # Where the match ends in its last run's characters; what follows is not the label's.
    end_char: int = 0


def _find(
    runs: list[_Run], pattern: re.Pattern[str], height: float, *, whole_line: bool = False
) -> _Found | None:
    """The match nearest the top or bottom edge, within the page's margins: a label, not the
    same words in the body, nor words and a number from different places. `whole_line` is for a
    text read off a page as a line, which can have a title at its left and a date at its right."""
    joined, where = "", []
    last: _Run | None = None
    for r_index, run in enumerate(runs):
        if not run.chars:
            continue
        apart = last is not None and not run.goes_on_from(last)
        last = run
        for c_index, char in enumerate(run.chars):
            if not whole_line and (c_index in run.apart or (apart and c_index == 0)):
                joined += _BREAK
                where.append((r_index, c_index))
            joined += char
            # One glyph can read as several characters (a ligature): each points back to it.
            where.extend([(r_index, c_index)] * len(char))
    best: tuple[float, _Found] | None = None
    for match in pattern.finditer(joined):
        if not match.group(0).strip():
            continue
        used = sorted({r for r, _ in where[match.start() : match.end()]})
        local = {r: i for i, r in enumerate(used)}
        digits = []
        if match.groups():
            digits = [(local[r], c) for r, c in where[match.start(1) : match.end(1)]]
        edge = abs(runs[used[0]].y - height / 2)
        if any(abs(runs[i].y - height / 2) < _MARGIN * height for i in used):
            continue
        first_run, first_char = where[match.start()]
        last_run, last_char = where[match.end() - 1]
        owns = not "".join(runs[first_run].chars[:first_char]).strip()
        alone = owns and not "".join(runs[last_run].chars[last_char + 1 :]).strip()
        if best is None or edge > best[0]:
            found = _Found([runs[i] for i in used], digits, owns, alone, last_char + 1)
            best = (edge, found)
    return best[1] if best else None


def _renumber(
    ops: list[Any], found: _Found, page: Any, fonts: dict[str, _Font], pool: _FontPool, number: int
) -> str | None:
    """The label's number set to `number` in the font it is drawn in (or another subset of that
    font with the digits it lacks), kept centred where it was. Returns why it could not, "" once
    changed, None when it already showed that number."""
    if not found.digits:
        return None
    target = found.runs[found.digits[0][0]]
    if target.font not in fonts:
        return "its font could not be read"
    pieces: list[tuple[str, bytes]] = []
    for char in str(number):
        name = pool.pick(page, fonts, target.font, char)
        if name is None:
            return f"no subset of its font draws the digit {char}"
        pieces.append((name, fonts[name].code[char]))
    old_codes = [found.runs[r].codes[c] for r, c in found.digits]
    if all(name == target.font for name, _ in pieces) and old_codes == [c for _, c in pieces]:
        return None
    old_width = fonts[target.font].measure(old_codes)
    new_width = sum(fonts[name].measure([code]) for name, code in pieces)
    added = len(pieces) - len(old_codes)
    width = (new_width - old_width) * target.size + added * target.spacing
    delta = width * target.hscale * target.scale
    steps: dict[int, list[Any]] = {}
    net = _recentre(ops, found, target, delta, steps) if found.owns_start else 0.0
    last = found.runs[-1]
    end = net + (delta if target.mover == last.mover else 0.0)
    room = target.size * target.hscale * target.scale
    pull = end / room * 1000 if room else 0.0
    expand, pulled = _rewritten(ops, found, target, pieces, fonts, pull)
    expand.update(steps)
    _hold_following_text(ops, found, net, 0.0 if pulled else end, expand)
    for index in sorted(expand, reverse=True):
        ops[index : index + 1] = expand[index]
    return ""


def _rewritten(
    ops: list[Any],
    found: _Found,
    target: _Run,
    pieces: list[tuple[str, bytes]],
    fonts: dict[str, _Font],
    pull: float,
) -> tuple[dict[int, list[Any]], bool]:
    """The ops that replace each of the label's runs: the old digits out, the new ones in the
    target run, switching fonts where a digit comes from another subset. Text the target run
    shows after the label is first pulled back by `pull` (thousandths of the font size) to
    where it was; returns whether that happened."""
    from pypdf.generic import ArrayObject, ByteStringObject, FloatObject, NameObject

    pulled = False
    dropped: dict[int, list[int]] = {}
    for r, c in found.digits:
        dropped.setdefault(r, []).append(c)
    expand: dict[int, list[Any]] = {}
    for r, chars in dropped.items():
        run = found.runs[r]
        operands, name = ops[run.op]
        strings = operands[-1] if name == b"TJ" else [operands[-1]]
        decoder = fonts[run.font]
        before = _items(strings, decoder, 0, chars[0])
        after = _items(strings, decoder, chars[-1] + 1, len(run.codes))
        if run is not target:
            expand[run.op] = [_shown(operands, name, before + after)]
            continue
        size = FloatObject(run.size)
        parts: list[Any] = [_shown(operands, name, before)]
        current = run.font
        for font_name, code in pieces:
            if font_name != current:
                parts.append(([NameObject(font_name), size], b"Tf"))
                current = font_name
            parts.append(([ByteStringObject(code)], b"Tj"))
        if current != run.font:
            parts.append(([NameObject(run.font), size], b"Tf"))
        rest: list[Any] = []
        if run is found.runs[-1]:
            after = _items(strings, decoder, chars[-1] + 1, found.end_char)
            rest = _items(strings, decoder, found.end_char, len(run.codes), edge=False)
        if pull and any(isinstance(i, bytes) for i in rest):
            pulled = True
            rest = [FloatObject(pull), *rest]
        if after or rest:
            parts.append(([ArrayObject(after + rest)], b"TJ"))
        expand[run.op] = parts
    return expand, pulled


def _recentre(
    ops: list[Any], found: _Found, target: _Run, delta: float, added: dict[int, list[Any]]
) -> float:
    """Moves each line start the label owns by half the width change, along its baseline, so the
    label keeps its centre; returns how far the line start in force after the label moved. A
    `T*`, which has no operand to change, is followed by a move (put in `added`)."""
    from pypdf.generic import FloatObject

    net = 0.0  # how far the line start in force has moved already
    seen_target = False
    for run in found.runs:
        seen_target = seen_target or run is target
        shift = delta / 2 if seen_target and run is not target else -delta / 2
        if run.mover is None or not run.first_in_mover:
            continue
        operands, name = ops[run.mover]
        if name in (b"Td", b"TD"):
            # A relative move starts from a line start that already moved by `net`.
            moved = FloatObject(float(operands[0]) + (shift - net) / run.scale)
            ops[run.mover] = ([moved, operands[1]], name)
            net = shift
        elif name == b"Tm":
            values = list(operands)
            a, b = float(values[0]), float(values[1])
            length = (a * a + b * b) ** 0.5 or 1.0
            along = shift / run.ctm_scale / length
            values[4] = FloatObject(float(values[4]) + along * a)
            values[5] = FloatObject(float(values[5]) + along * b)
            ops[run.mover] = (values, name)
            net = shift
        elif name == b"T*":
            step = ([FloatObject((shift - net) / run.scale), FloatObject(0)], b"Td")
            added[run.mover] = [ops[run.mover], step]
            net = shift
    return net


def _hold_following_text(
    ops: list[Any], found: _Found, net: float, end: float, expand: dict[int, list[Any]]
) -> None:
    """Text after the label in the same text object stays where it was: text shown straight on
    from the label is pulled back by how far the label's end moved (`end`), and text placed from
    the line start is moved back by how far the line start moved (`net`)."""
    from pypdf.generic import ArrayObject, FloatObject

    last = found.runs[-1]
    following = (name for _, name in ops[last.op + 1 :])
    nearest = next((n for n in following if n in _SHOW or n in _MOVE or n == b"ET"), b"ET")
    room = last.size * last.hscale * last.scale
    if end and room and nearest in (b"Tj", b"TJ"):
        pull = ([ArrayObject([FloatObject(end / room * 1000)])], b"TJ")
        expand.setdefault(last.op, [ops[last.op]]).append(pull)
    if not net:
        return
    for index in range(last.op + 1, len(ops)):
        name = ops[index][1]
        if name in (b"ET", b"Tm"):
            return
        if name in (b"Td", b"TD", b"T*", b"'", b'"'):
            back = ([FloatObject(-net / last.scale), FloatObject(0)], b"Td")
            expand[index] = [back, ops[index]]
            return


def _items(strings: list[Any], decoder: _Font, low: int, high: int, edge: bool = True) -> list[Any]:
    """The codes `low` to `high` of what a text-showing op shows, with the spacing numbers of a
    TJ array that stand among them or at their end, and at their start unless `edge` is off
    (the slice before took those)."""
    from pypdf.generic import ByteStringObject

    out: list[Any] = []
    position = 0
    for item in strings:
        if isinstance(item, (int, float)):
            if low < position <= high or (edge and position == low):
                out.append(item)
            continue
        codes = decoder.split(_raw(item))
        kept = [code for i, code in enumerate(codes, start=position) if low <= i < high]
        position += len(codes)
        if kept:
            out.append(ByteStringObject(b"".join(kept)))
    return out


def _shown(operands: list[Any], name: bytes, items: list[Any]) -> tuple[list[Any], bytes]:
    """The text-showing op `name` with `items` as all it shows."""
    from pypdf.generic import ArrayObject, ByteStringObject

    if name == b"TJ":
        return [ArrayObject(items)], name
    data = b"".join(bytes(i) for i in items if not isinstance(i, (int, float)))
    return [*operands[:-1], ByteStringObject(data)], name


_MARKS = {b"BMC", b"BDC", b"EMC", b"MP", b"DP"}
_RESOURCE_OF = {b"Tf": "/Font", b"gs": "/ExtGState", b"cs": "/ColorSpace", b"CS": "/ColorSpace"}


def _state_before(ops: list[Any], end: int) -> list[Any]:
    """The text and colour settings in force at op `end`, as ops that set them again."""
    state: dict[Any, Any] = {}
    stack: list[dict[Any, Any]] = []
    for operands, name in ops[:end]:
        if name == b"q":
            stack.append(dict(state))
        elif name == b"Q" and stack:
            state = stack.pop()
        elif name in _STATE:
            # Set again in the order last set: a later g after an rg is what is in force. Each
            # graphics state dictionary sets only its own entries, so every one is kept.
            key = (name, str(operands[0])) if name == b"gs" and operands else name
            state.pop(key, None)
            state[key] = (operands, name)
    return list(state.values())


def _block(ops: list[Any], found: _Found, ctms: list[list[float]]) -> list[Any] | None:
    """The ops that draw the label, standing alone: its transformation, colours and font set
    first. None when anything else is drawn between its parts."""
    from pypdf.generic import FloatObject

    start = found.runs[0].begin
    last = found.runs[-1].op
    end = next((i for i in range(last, len(ops)) if ops[i][1] == b"ET"), None)
    if end is None:
        return None
    mine = {run.op for run in found.runs}
    ctm = ctms[start]
    body = []
    for index in range(start, end + 1):
        operands, name = ops[index]
        if name in _SHOW and index not in mine:
            return None
        if name == b"cm" or ctms[index] != ctm:
            return None
        if name in (b"q", b"Q"):
            # The state in force after it is set again, so a setting a Q undoes in the source is
            # undone in the copy too, without a Q that would close the copy's own scope.
            body.extend(_state_before(ops, index + 1))
            continue
        if name in _MARKS:
            continue
        if name in _SHOW or name in _MOVE or name in _STATE or name in (b"BT", b"ET"):
            body.append((operands, name))
    matrix = ([FloatObject(v) for v in ctm], b"cm")
    return [([], b"q"), matrix, *_state_before(ops, start), *body, ([], b"Q")]


def _copy_resources(block: list[Any], source: Any, target: Any) -> list[Any]:
    """Puts the fonts, graphics states and colour spaces the block names into the target page's
    resources, renaming one whose name the target already uses for something else."""
    from pypdf.generic import DictionaryObject, NameObject

    have = _resources(source)
    into = _resources(target)
    renamed: dict[tuple[str, str], str] = {}
    for operands, name in block:
        kind = _RESOURCE_OF.get(name)
        source_bucket = have.get(kind) if kind is not None else None
        if kind is None or source_bucket is None or not operands:
            continue
        source_bucket = source_bucket.get_object()
        if str(operands[0]) not in source_bucket:
            continue
        key = str(operands[0])
        if (kind, key) in renamed:
            continue
        value = source_bucket.raw_get(key)
        bucket = into.get(kind)
        if bucket is None:
            bucket = DictionaryObject()
            into[NameObject(kind)] = bucket
        bucket = bucket.get_object()
        new = key
        count = 1
        while new in bucket and bucket.raw_get(new) != value:
            new = f"{key}_r{count}"
            count += 1
        bucket[NameObject(new)] = value
        renamed[(kind, key)] = new
    out = []
    for operands, name in block:
        kind = _RESOURCE_OF.get(name)
        if kind and operands and (kind, str(operands[0])) in renamed:
            operands = [NameObject(renamed[(kind, str(operands[0]))]), *operands[1:]]
        out.append((operands, name))
    return out


def _visible_box(page: Any) -> tuple[float, float, float, float]:
    """The left, bottom, right and top of what a reader shows of the page."""
    media = page.mediabox
    crop = page["/CropBox"] if "/CropBox" in page else media
    left, bottom = (max(float(media[i]), float(crop[i])) for i in (0, 1))
    right, top = (min(float(media[i]), float(crop[i])) for i in (2, 3))
    return left, bottom, right, top


def _fits(found: _Found, source: Any, target: Any) -> bool:
    """Whether a label drawn at the same place of the target page shows there whole."""
    left, bottom, right, top = _visible_box(source)
    low_x, low_y, high_x, high_y = _visible_box(target)
    for run in found.runs:
        for x, y in (run.start, run.end):
            # The end is an estimate when the font gives no widths, never past the source's edge.
            x, y = min(max(x, left), right), min(max(y, bottom), top)
            if not (low_x - 1 <= x <= high_x + 1 and low_y - 1 <= y <= high_y + 1):
                return False
    return True


def _visible_runs(runs: list[_Run], page: Any) -> tuple[list[_Run], float]:
    # Margin fractions are relative to the visible page, not the PDF coordinate origin.
    # Leave the drawing transformations intact: only the positions used to select text move.
    _, bottom, _, top = _visible_box(page)
    visible = [run for run in runs if bottom <= run.y <= top]
    for run in visible:
        run.y -= bottom
    return visible, top - bottom


class _Pages:
    """Each page's content stream and where the label is on it, read again after a change."""

    def __init__(self, writer: Any, pattern: re.Pattern[str], header_only: bool) -> None:
        from pypdf.generic import ContentStream

        self.writer, self.pattern = writer, pattern
        self.header_only = header_only
        self.pages = list(writer.pages)
        self.streams: list[Any] = []
        for page in self.pages:
            contents = page.get_contents()
            self.streams.append(ContentStream(contents, writer) if contents is not None else None)
        self.found = [self.find(i) for i in range(len(self.pages))]

    def find(self, index: int) -> tuple[_Found | None, list[list[float]], dict[str, _Font]]:
        stream = self.streams[index]
        if stream is None:
            return None, [], {}
        fonts = _fonts_of(self.pages[index])
        runs, ctms = _runs(stream.operations, fonts)
        runs, height = _visible_runs(runs, self.pages[index])
        if self.header_only:
            runs = [run for run in runs if run.y >= 0.9 * height]
        return _find(runs, self.pattern, height, whole_line=self.header_only), ctms, fonts

    def copy(self, source: int, index: int) -> tuple[bool, str]:
        """The label copied from page `source` onto page `index`: whether it was, and why it
        can't be found there after, or why it wasn't."""
        from pypdf.generic import ContentStream

        s_found, s_ctms, _ = self.found[source]
        assert s_found is not None
        if not s_found.alone:
            return False, f"page {source + 1} draws it in one piece with other text"
        if not _fits(s_found, self.pages[source], self.pages[index]):
            return False, (
                f"this page is smaller than page {source + 1}, and the copy would lie outside it"
            )
        block = _block(self.streams[source].operations, s_found, s_ctms)
        if block is None:
            return False, f"page {source + 1} draws it in pieces"
        block = _copy_resources(block, self.pages[source], self.pages[index])
        if self.streams[index] is None:
            self.streams[index] = ContentStream(None, self.writer)
        stream = self.streams[index]
        stream.operations = [([], b"q"), *stream.operations, ([], b"Q"), *block]
        self.pages[index].replace_contents(stream)
        self.found[index] = self.find(index)
        return True, "" if self.found[index][0] is not None else "the copy could not be read back"


def apply_running_text(
    writer: Any,
    chosen: list[int],
    text: str,
    first: int,
    copy_to: set[int] | None = None,
    *,
    header_only: bool = False,
) -> dict[str, Any]:
    """`text` on each chosen page (0-based) found and, where it holds `{n}`, set to that page's
    number (`first` for page 1); a chosen page that lacks it gets the nearest page's copy, when
    it is in `copy_to` (any chosen page when that is None)."""
    if not text.strip():
        raise ValueError("text is empty")
    if text.count(_NUMBER) > 1:
        raise ValueError("text holds {n} more than once")
    chosen = sorted(set(chosen))  # overlapping ranges name a page once
    state = _Pages(writer, _pattern(text), header_only)
    holders = [i for i, (found, _, _) in enumerate(state.found) if found is not None]
    report: dict[str, Any] = {"text": text, "changed": [], "copied_to": [], "not_changed": {}}
    if header_only and copy_to:
        holders = [i for i in holders if i not in copy_to]
    if not holders:
        report["not_changed"] = {"all": "no page draws this text"}
        return report
    # Every copy is made before any page is renumbered, so a copy reads its source as it was.
    lacking = [i for i in chosen if state.found[i][0] is None]
    for index in [i for i in lacking if copy_to is None or i in copy_to]:
        source = min(holders, key=lambda h: (abs(h - index), h < index))
        copied, missing = state.copy(source, index)
        if copied:
            report["copied_to"].append(index + 1)
        if missing:
            report["not_changed"][index + 1] = missing
    if _NUMBER not in text:
        return report
    pool = _FontPool(state.pages)
    for index in chosen:
        found, _, fonts = state.found[index]
        if found is None:
            continue
        operations = state.streams[index].operations
        why = _renumber(operations, found, state.pages[index], fonts, pool, index + first)
        if why:
            report["not_changed"][index + 1] = why
        elif why == "":
            state.streams[index].operations = operations
            state.pages[index].replace_contents(state.streams[index])
            report["changed"].append(index + 1)
    return report


def _margin_lines(
    page: Any, writer: Any, header_only: bool, *, inner: list[str] | None = None
) -> list[str]:
    from pypdf.generic import ContentStream

    contents = page.get_contents()
    if contents is None:
        return []
    runs, _ = _runs(ContentStream(contents, writer).operations, _fonts_of(page))
    runs, height = _visible_runs(runs, page)
    lines: dict[int, str] = {}
    nearby: dict[int, str] = {}
    for run in runs:
        if run.y >= 0.9 * height or (not header_only and run.y <= 0.1 * height):
            bucket = lines
        elif inner is not None and abs(run.y - height / 2) >= _MARGIN * height:
            bucket = nearby
        else:
            continue
        key = round(run.y)
        bucket[key] = bucket.get(key, "") + "".join(run.chars)
    if inner is not None:
        inner.extend(" ".join(line.split()) for line in nearby.values())
    return [" ".join(lines[key].split()) for key in sorted(lines, reverse=True)]


def running_header(writer: Any) -> str | None:
    """Find a repeated top line on the original pages. Count each page only once."""
    seen: dict[str, int] = {}
    for page in writer.pages:
        for text in dict.fromkeys(_margin_lines(page, writer, header_only=True)):
            if text and _NUMBER not in text:
                seen[text] = seen.get(text, 0) + 1
    if not seen:
        return None
    header = max(seen, key=lambda line: seen[line])
    return header if seen[header] >= 2 and seen[header] * 2 >= len(writer.pages) else None


_FOLIO = re.compile(
    r"(?:page\s*(?P<en>[0-9]+)(?:\s+of\s+[0-9]+)?"
    r"|第\s*(?P<zh>[0-9]+)\s*[页頁](?:\s*[,，/、]?\s*共\s*[0-9]+\s*[页頁])?)",
    re.IGNORECASE,
)


def _folio_label(line: str, ordinal: int) -> str | None:
    match = _FOLIO.fullmatch(line)
    if match is None:
        return None
    start, end = match.span("en" if match["en"] is not None else "zh")
    if line[start:end] != str(ordinal):
        return None
    return line[:start] + _NUMBER + line[end:]


def _unique_folio(margins: list[list[str]], labels: set[str]) -> str | None:
    if len(labels) != 1:
        return None
    (label,) = labels
    pattern = _pattern(label)
    # The writer searches for a substring. A second hit (even inside a shipment ID)
    # is not evidence that the corresponding business number is ours to rewrite.
    for ordinal, lines in enumerate(margins, 1):
        hits = [line for line in lines if pattern.search(line)]
        if hits and (len(hits) != 1 or _folio_label(hits[0], ordinal) != label):
            return None
    return label


def page_label(writer: Any, *, notes: list[str] | None = None) -> str | None:
    """Infer an explicit folio, not just a header whose number follows the page order."""
    margins: list[list[str]] = []
    seen_lines = []
    for page in writer.pages:
        inner: list[str] = []
        outer = _margin_lines(page, writer, header_only=False, inner=inner)
        seen_lines.append(outer)
        margins.append(outer + inner)
    counts: dict[str, int] = {}
    possible: dict[str, int] = {}
    for ordinal, lines in enumerate(seen_lines, 1):
        number = re.compile(rf"(?<!\d){ordinal}(?!\d)")
        for line in set(lines):
            if label := _folio_label(line, ordinal):
                counts[label] = counts.get(label, 0) + 1
            if len(line) <= 40 and len(number.findall(line)) == 1:
                key = number.sub(_NUMBER, line)
                possible[key] = possible.get(key, 0) + 1
    minimum = max(2, (len(margins) + 1) // 2)
    labels = {label for label, count in counts.items() if count >= minimum}
    preferred = _unique_folio(margins, labels)
    uncertain = bool(labels) or max(possible.values(), default=0) >= minimum
    if preferred is None and uncertain and notes is not None:
        notes.append(
            "Automatic page renumbering was skipped: the printed page numbers could not be "
            "identified safely. Check the margins before specifying a unique running_text template."
        )
    return preferred
