"""Reuse a redraw's report and text geometry without retaining images or pixel runs."""

from __future__ import annotations

import hashlib
import io
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Lock


@dataclass(frozen=True)
class TextLine:
    """A line of text in the picture, in the page's coordinates: its ink's box, and how many
    separate marks it is made of (one mark is a symbol or a stray, not a line of text)."""

    x: float
    y: float
    width: float
    height: float
    marks: int

    @property
    def font_size(self) -> float:
        # Chinese ink fills about 0.85 of the em, as MeasurePicture reckons it.
        return self.height / 0.85


@dataclass
class Placement:
    """Where the picture lands on the page: proportions kept, centred."""

    scale: float
    x: float
    y: float

    def point(self, x: float, y: float) -> tuple[int, int]:
        return round(self.x + x * self.scale), round(self.y + y * self.scale)

    def length(self, value: float) -> float:
        return value * self.scale


@dataclass(frozen=True)
class Reference:
    report: str
    lines: tuple[TextLine, ...]


_recent: OrderedDict[tuple[bytes, float, float], Reference] = OrderedDict()
_lock = Lock()
_MAX_BYTES = 2 * 1024 * 1024


def reference(
    path: Path,
    width: float,
    height: float,
    measure: Callable[[Path | io.BytesIO, float, float], Reference],
) -> Reference:
    # The user can replace the file in place. Hash the exact bytes we decode.
    if path.stat().st_size > _MAX_BYTES:
        return measure(path, width, height)
    with path.open("rb") as stream:
        data = stream.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        return measure(path, width, height)
    key = hashlib.sha256(data).digest(), width, height
    with _lock:
        if key in _recent:
            _recent.move_to_end(key)
            return _recent[key]
    # Measuring one reference must not hold up another conversation.
    result = measure(io.BytesIO(data), width, height)
    with _lock:
        _recent[key] = result
        if len(_recent) > 8:
            _recent.popitem(last=False)
    return result
