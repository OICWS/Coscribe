"""The fonts a page draws text in, read for what each code shows and how wide it is, and the
other subsets of the same font a missing digit can come from."""

from __future__ import annotations

import re
from typing import Any

_STANDARD_ROMAN = frozenset(
    f"/{family}{suffix}"
    for family in ("Helvetica", "Courier")
    for suffix in ("", "-Bold", "-Oblique", "-BoldOblique")
) | {"/Times-Roman", "/Times-Bold", "/Times-Italic", "/Times-BoldItalic"}


def _implicit_standard_font(font: Any) -> bool:
    # Without a descriptor these are the predefined Type 1 faces, not a custom font program.
    return (
        font.get("/Subtype") == "/Type1"
        and "/FontDescriptor" not in font
        and font.get("/BaseFont") in _STANDARD_ROMAN
    )


_DIGIT_NAMES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_GLYPHS = {name: str(i) for i, name in enumerate(_DIGIT_NAMES)} | {"space": " "}


def _resolved(value: Any) -> Any:
    return value.get_object() if hasattr(value, "get_object") else value


def _standard_width(base: str) -> float:
    """A digit's width in one of the standard fonts, which a PDF may name without widths. It stands
    for a character whose own width is unknown."""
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
                self._read_encoding(font)
            first = int(font.get("/FirstChar", 0))
            for offset, width in enumerate(_resolved(font.get("/Widths", []))):
                self.width[bytes([first + offset])] = float(width)
            if "/Widths" not in font:
                self.default_width = _standard_width(str(font.get("/BaseFont", "")))
                if font.get("/BaseFont") in _STANDARD_ROMAN:
                    from reportlab.pdfbase.pdfmetrics import stringWidth

                    face = str(font["/BaseFont"])[1:]
                    self.width = {c: stringWidth(t, face, 1000) for c, t in self.text.items()}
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

    def _read_encoding(self, font: Any) -> None:
        """A simple font read through its encoding: the standard and WinAnsi encodings agree on
        printable ASCII, and `/Differences` renames codes by glyph name."""
        encoding = font.get("/Encoding")
        if encoding is None and _implicit_standard_font(font):
            # StandardEncoding differs from ASCII at the two quote positions.
            self.text.update({bytes([i]): chr(i) for i in range(0x20, 0x7F)})
            self.text.update({b"'": "’", b"`": "‘"})
            return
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
