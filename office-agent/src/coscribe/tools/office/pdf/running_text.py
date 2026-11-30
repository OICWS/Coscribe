"""A line drawn the same way on every page, such as a running header or a "Page N" label, found in
each page's own content stream and rewritten there in the page's own font, or copied from the
nearest page that has it onto one that lacks it (a page put in from another PDF)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

_SHOW = {b"Tj", b"TJ", b"'", b'"'}
_MOVE = {b"Td", b"TD", b"Tm", b"T*"}
# Ops copied with a label: they set how its text looks, never draw anything else.
_STATE = {
    b"Tf", b"Tc", b"Tw", b"Tz", b"TL", b"Ts", b"Tr", b"g", b"G", b"rg", b"RG", b"k", b"K",
    b"cs", b"CS", b"sc", b"SC", b"scn", b"SCN", b"gs",
}  # fmt: skip
_NUMBER = "{n}"
# A running header or footer sits in the top or bottom 15% of the page, outside the body.
_MARGIN = 0.35
_DIGIT_NAMES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_GLYPHS = {name: str(i) for i, name in enumerate(_DIGIT_NAMES)} | {"space": " "}


def _resolved(value: Any) -> Any:
    return value.get_object() if hasattr(value, "get_object") else value


def _standard_width(base: str) -> float:
    """A digit's width in one of the standard fonts, which a PDF may name without widths; every
    digit of each is equally wide, so only how many there are changes a label's width."""
    if "Courier" in base:
        return 600.0
    if "Times" in base:
        return 500.0
    return 556.0


class _Font:
    """The codes of one font: what each one reads as (its ToUnicode map) and how wide it is."""

    def __init__(self, font: Any) -> None:
        self.text: dict[bytes, str] = {}
        self.width: dict[bytes, float] = {}
        self.code_length = 1
        self.default_width = 1000.0
        to_unicode = font.get("/ToUnicode")
        if to_unicode is not None:
            self._read_cmap(to_unicode.get_object().get_data())
        if font.get("/Subtype") == "/Type0":
            self.code_length = 2
            descendant = font["/DescendantFonts"][0].get_object()
            self.default_width = float(descendant.get("/DW", 1000))
            self._read_cid_widths(_resolved(descendant.get("/W", [])))
        else:
            if to_unicode is None:
                self._read_encoding(font.get("/Encoding"))
            first = int(font.get("/FirstChar", 0))
            for offset, width in enumerate(_resolved(font.get("/Widths", []))):
                self.width[bytes([first + offset])] = float(width)
            if "/Widths" not in font:
                self.default_width = _standard_width(str(font.get("/BaseFont", "")))
        self.code = {text: code for code, text in self.text.items() if len(text) == 1}

    def _read_cmap(self, data: bytes) -> None:
        hex_ = rb"<([0-9A-Fa-f]*)>"
        for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
            for source, target in re.findall(hex_ + rb"\s*" + hex_, block):
                self._map(bytes.fromhex(source.decode()), target)
        for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
            for low, high, target in re.findall(
                hex_ + rb"\s*" + hex_ + rb"\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])", block
            ):
                start, end = int(low, 16), int(high, 16)
                size = len(low) // 2
                if target.startswith(b"["):
                    for offset, item in enumerate(re.findall(hex_, target)):
                        self._map((start + offset).to_bytes(size, "big"), item)
                    continue
                base = bytes.fromhex(target[1:-1].decode()).decode("utf-16-be", "replace")
                if len(base) != 1 or end - start > 0xFFFF:
                    continue
                for offset in range(end - start + 1):
                    code = (start + offset).to_bytes(size, "big")
                    self.text[code] = chr(ord(base) + offset)
                    self.code_length = size

    def _read_encoding(self, encoding: Any) -> None:
        """A simple font read through its encoding: the standard and WinAnsi encodings agree on
        printable ASCII, and `/Differences` renames codes by glyph name."""
        encoding = encoding.get_object() if hasattr(encoding, "get_object") else encoding
        named = (
            str(encoding)
            if not hasattr(encoding, "get")
            else str(encoding.get("/BaseEncoding", ""))
        )
        if named in ("", "/StandardEncoding", "/WinAnsiEncoding", "/MacRomanEncoding"):
            for code in range(0x20, 0x7F):
                self.text[bytes([code])] = chr(code)
        differences = (
            _resolved(encoding.get("/Differences", [])) if hasattr(encoding, "get") else []
        )
        code = 0
        for item in differences:
            if isinstance(item, int):
                code = int(item)
                continue
            name = str(item).lstrip("/")
            char = _GLYPHS.get(name) or (name if len(name) == 1 else None)
            if char is None:
                self.text.pop(bytes([code]), None)
            else:
                self.text[bytes([code])] = char
            code += 1

    def _map(self, code: bytes, target: bytes) -> None:
        try:
            self.text[code] = bytes.fromhex(target.decode()).decode("utf-16-be")
        except (UnicodeDecodeError, ValueError):
            return
        self.code_length = len(code)

    def _read_cid_widths(self, array: Any) -> None:
        items = [item.get_object() if hasattr(item, "get_object") else item for item in array]
        index = 0
        while index + 1 < len(items):
            first = int(items[index])
            following = items[index + 1]
            if isinstance(following, list):
                for offset, width in enumerate(following):
                    self.width[(first + offset).to_bytes(2, "big")] = float(width)
                index += 2
            else:
                last, width = int(following), float(items[index + 2])
                for cid in range(first, last + 1):
                    self.width[cid.to_bytes(2, "big")] = width
                index += 3

    def split(self, data: bytes) -> list[bytes]:
        step = self.code_length
        return [data[i : i + step] for i in range(0, len(data), step)]

    def measure(self, codes: list[bytes]) -> float:
        return sum(self.width.get(code, self.default_width) for code in codes) / 1000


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
            line, mover, begin = list(_IDENTITY), None, index
        elif name in (b"Tf", b"TL", b"Tz", b"Tc"):
            text.set(name, operands)
        elif name in _MOVE:
            line, text.leading = _moved(name, operands, line, text.leading)
            mover, shown_since_move = index, False
        elif name in _SHOW:
            if name in (b"'", b'"'):
                line = _multiply([1, 0, 0, 1, 0, -text.leading], line)
                mover, shown_since_move = index, False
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
            _decode(run, strings, fonts.get(text.font))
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


def _decode(run: _Run, strings: list[Any], decoder: _Font | None) -> None:
    for item in strings:
        if isinstance(item, (int, float)) or decoder is None:
            continue
        for code in decoder.split(_raw(item)):
            run.codes.append(code)
            run.chars.append(decoder.text.get(code, "\ufffd"))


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


def _find(runs: list[_Run], pattern: re.Pattern[str], height: float) -> _Found | None:
    """The match nearest the top or bottom edge, within the page's margins: a label, not the
    same words in the body."""
    joined, where = "", []
    for r_index, run in enumerate(runs):
        for c_index, char in enumerate(run.chars):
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


def _resources(page: Any) -> Any:
    from pypdf.generic import DictionaryObject, NameObject

    resources = page.get("/Resources")
    if resources is None:
        resources = DictionaryObject()
        page[NameObject("/Resources")] = resources
    return resources.get_object()


def _fonts_of(page: Any) -> dict[str, _Font]:
    fonts = _resources(page).get("/Font")
    if fonts is None:
        return {}
    return {str(name): _Font(ref.get_object()) for name, ref in fonts.get_object().items()}


def _base(font: Any) -> str:
    """A font's name without the subset tag (ABCDEF+), which differs between subsets of one font."""
    return str(font.get("/BaseFont", "")).split("+")[-1]


class _FontPool:
    """Every font the document uses, so a digit missing from one subset can come from another
    subset of the same font."""

    def __init__(self, pages: list[Any]) -> None:
        self.fonts: list[tuple[Any, str, _Font]] = []
        seen: set[Any] = set()
        for page in pages:
            fonts = _resources(page).get("/Font")
            for ref in fonts.get_object().values() if fonts is not None else []:
                key = getattr(ref, "idnum", id(ref))
                if key in seen:
                    continue
                seen.add(key)
                font = ref.get_object()
                self.fonts.append((ref, _base(font), _Font(font)))

    def pick(self, page: Any, fonts: dict[str, _Font], name: str, char: str) -> str | None:
        """The resource name on `page` of a font that draws `char` like font `name` does."""
        from pypdf.generic import DictionaryObject, NameObject

        if char in fonts[name].code:
            return name
        table = _resources(page).get("/Font")
        table = table.get_object() if table is not None else None
        base = _base(table[name].get_object()) if table is not None else ""
        for other, font in fonts.items():
            if char in font.code and table is not None and _base(table[other].get_object()) == base:
                return other
        for ref, ref_base, font in self.fonts:
            if ref_base != base or char not in font.code:
                continue
            resources = _resources(page)
            if resources.get("/Font") is None:
                resources[NameObject("/Font")] = DictionaryObject()
            table = resources["/Font"].get_object()
            new, count = "/Fn1", 1
            while new in table:
                count += 1
                new = f"/Fn{count}"
            table[NameObject(new)] = ref
            fonts[new] = font
            return new
        return None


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


def _height(page: Any) -> float:
    box = page.mediabox
    return float(box.top) + float(box.bottom)


class _Pages:
    """Each page's content stream and where the label is on it, read again after a change."""

    def __init__(self, writer: Any, pattern: re.Pattern[str]) -> None:
        from pypdf.generic import ContentStream

        self.writer, self.pattern = writer, pattern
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
        return _find(runs, self.pattern, _height(self.pages[index])), ctms, fonts

    def copy(self, source: int, index: int) -> tuple[bool, str]:
        """The label copied from page `source` onto page `index`: whether it was, and why it
        can't be found there after, or why it wasn't."""
        from pypdf.generic import ContentStream

        s_found, s_ctms, _ = self.found[source]
        assert s_found is not None
        if not s_found.alone:
            return False, f"page {source + 1} draws it in one piece with other text"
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


def apply_running_text(writer: Any, chosen: list[int], text: str, first: int) -> dict[str, Any]:
    """`text` on each chosen page (0-based) found and, where it holds `{n}`, set to that page's
    number (`first` for page 1); a chosen page that lacks it gets the nearest page's copy."""
    if not text.strip():
        raise ValueError("text is empty")
    if text.count(_NUMBER) > 1:
        raise ValueError("text holds {n} more than once")
    chosen = sorted(set(chosen))  # overlapping ranges name a page once
    state = _Pages(writer, _pattern(text))
    holders = [i for i, (found, _, _) in enumerate(state.found) if found is not None]
    report: dict[str, Any] = {"text": text, "changed": [], "copied_to": [], "not_changed": {}}
    if not holders:
        report["not_changed"] = {"all": "no page draws this text"}
        return report
    # Every copy is made before any page is renumbered, so a copy reads its source as it was.
    for index in [i for i in chosen if state.found[i][0] is None]:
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


def page_label(writer: Any) -> str | None:
    """How the document labels its page numbers ("第 {n} 页", "Page {n}"), when most pages draw
    their own number in the same words near the top or bottom edge."""
    from pypdf.generic import ContentStream

    seen: dict[str, int] = {}
    pages = list(writer.pages)
    for index, page in enumerate(pages):
        contents = page.get_contents()
        if contents is None:
            continue
        runs, _ = _runs(ContentStream(contents, writer).operations, _fonts_of(page))
        height = _height(page)
        lines: dict[int, str] = {}
        for run in runs:
            if 0.1 * height < run.y < 0.9 * height:
                continue
            key = round(run.y)
            lines[key] = lines.get(key, "") + "".join(run.chars)
        number = re.compile(rf"(?<!\d){index + 1}(?!\d)")
        for text in lines.values():
            words = " ".join(text.split())
            if len(words) <= 40 and len(number.findall(words)) == 1:
                label = number.sub(_NUMBER, words)
                seen[label] = seen.get(label, 0) + 1
    if not seen:
        return None
    label, count = max(seen.items(), key=lambda item: item[1])
    return label if count >= 2 and count * 2 >= len(pages) else None
