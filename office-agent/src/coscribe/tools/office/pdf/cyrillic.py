"""Use an installed, embeddable face instead of Helvetica's missing Cyrillic glyphs."""

import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

_CYRILLIC = re.compile(r"[\u0400-\u052f]+")
# Only known system locations, never a font supplied in the workspace.
_FACES = (
    (Path("C:/Windows/Fonts"), ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf")),
    (
        Path("/System/Library/Fonts/Supplemental"),
        ("Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf", "Arial Bold Italic.ttf"),
    ),
    *[
        (
            Path("/usr/share/fonts/truetype") / folder,
            tuple(f"LiberationSans-{s}.ttf" for s in ("Regular", "Bold", "Italic", "BoldItalic")),
        )
        for folder in ("liberation2", "liberation")
    ],
    (
        Path("/usr/share/fonts/truetype/dejavu"),
        (
            "DejaVuSans.ttf",
            "DejaVuSans-Bold.ttf",
            "DejaVuSans-Oblique.ttf",
            "DejaVuSans-BoldOblique.ttf",
        ),
    ),
)


@lru_cache(maxsize=24)
def _load(path: Path, name: str) -> Any:
    from reportlab.pdfbase.ttfonts import TTFError, TTFont

    if not path.is_absolute() or not path.is_file():
        return None
    try:
        font = TTFont(name, str(path))
        get_table: Callable[[str], bytes] = font.face.get_table
        rights = get_table("OS/2")
        # Only installable or editable embedding; never override no-subset restrictions.
        if len(rights) >= 10 and int.from_bytes(rights[8:10], "big") in (0, 8):
            return font
    except (OSError, KeyError, TTFError):
        pass
    return None


def cyrillic_runs(escaped: str, *, bold: bool, italic: bool) -> str:
    """Wrap only Cyrillic runs; Latin text keeps its original face and markup."""

    def wrap(match: re.Match[str]) -> str:
        from reportlab.pdfbase import pdfmetrics

        style = int(bold) + 2 * int(italic)
        for family, (folder, files) in enumerate(_FACES):
            font = _load(folder / files[style], f"CoscribeCyrillic-{family}-{style}")
            if font and all(font.face.charToGlyph.get(ord(c)) for c in match[0]):
                pdfmetrics.registerFont(font)
                return f'<font name="{font.fontName}">{match[0]}</font>'
        raise ValueError(
            "No installed PDF font can embed these Cyrillic characters in the requested style."
        )

    return _CYRILLIC.sub(wrap, escaped)
