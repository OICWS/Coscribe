"""Read the display style of an editable, single-run PowerPoint shape.

Point sizes and insets belong to the slide, independent of the preview's pixel
density. Only the slide's own text is editable, even when its style is inherited.
"""

from __future__ import annotations

from typing import Any

from coscribe_pptx.shown_text import ShownTexts
from pptx.oxml.simpletypes import ST_Coordinate, ST_Percentage

_INSETS = (("tIns", 3.6), ("rIns", 7.2), ("bIns", 3.6), ("lIns", 7.2))


class NativeTextStyles:
    def __init__(self, prs: Any) -> None:
        self._texts = ShownTexts(prs)

    def read(self, shape: Any) -> dict[str, Any] | None:
        try:
            return self._read(shape)
        except (KeyError, ValueError, OverflowError):
            # Unavailable templates or invalid style values must not hide the Office preview.
            return None

    def _read(self, shape: Any) -> dict[str, Any]:
        body = self._texts.of_shape(shape)
        box = body.box
        if not 0 < ST_Percentage.from_xml(box.get("fontScale", "100000")) <= 1:
            raise ValueError("Invalid PowerPoint font scale")
        paragraph = body.paragraphs[0]
        look = paragraph.runs[0].look if paragraph.runs else {}
        face = look.get("face", "")
        return {
            "fontSizePt": float(look.get("size", "18")),
            "fontFamily": "" if face.startswith("+") else face,
            "bold": bool(look.get("bold")),
            "italic": bool(look.get("italic")),
            "wrap": box.get("wrap") != "none",
            "align": {"ctr": "center", "r": "right"}.get(paragraph.look.get("align", ""), "left"),
            "anchor": {"ctr": "middle", "b": "bottom"}.get(box.get("anchor", ""), "top"),
            "insetsPt": [
                ST_Coordinate.from_xml(box[name]).pt if name in box else default
                for name, default in _INSETS
            ],
        }
