"""A video placed on a slide as PowerPoint embeds it: the file's own bytes, a poster frame, and
optionally an entrance that shows it and starts playback, chained after the one before. Scripts
that did this re-encoded the file, played every video at once or needed a click for each."""

from __future__ import annotations

import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from coscribe_ooxml import assert_ooxml_valid
from coscribe_pptx.animation import (
    TRIGGERS,
    add_animation_step,
    let_media_be_compared,
    next_timing_id,
)
from coscribe_pptx.xmlns import P_NS

from ..._file_locks import locked_by_path
from .toolkit_base import ToolkitBase

VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".wmv": "video/x-ms-wmv",
    ".avi": "video/avi",
}
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _boxes(data: bytes, start: int, end: int) -> list[tuple[bytes, int, int]]:
    """The ISO media boxes between `start` and `end`, as (type, body start, box end)."""
    found = []
    while start + 8 <= end:
        size, kind = struct.unpack(">I4s", data[start : start + 8])
        body = start + 8
        if size == 1:
            size = struct.unpack(">Q", data[body : body + 8])[0]
            body += 8
        elif size == 0:
            size = end - start
        if size < 8:
            break
        found.append((kind, body, start + size))
        start += size
    return found


def _inside(data: bytes, start: int, end: int, *kinds: bytes) -> list[tuple[int, int]]:
    """The (body start, end) of every box at this path of box types."""
    found = [(start, end)]
    for kind in kinds:
        found = [
            (body, stop)
            for at, limit in found
            for name, body, stop in _boxes(data, at, limit)
            if name == kind
        ]
    return found


def _length(data: bytes, at: int) -> tuple[int, int]:
    """(units a second, length in them) of a movie or media header."""
    if data[at] == 1:
        scale, length = struct.unpack(">IQ", data[at + 20 : at + 32])
        return scale, 0 if length == 2**64 - 1 else length
    scale, length = struct.unpack(">II", data[at + 12 : at + 20])
    return scale, 0 if length == 2**32 - 1 else length  # All ones means unknown.


def _fragment_length(data: bytes, start: int, end: int, usual: int) -> int:
    """The length of one track's samples in a movie fragment (`traf`). `usual` is the track's."""
    at, _ = _inside(data, start, end, b"tfhd")[0]
    flags = int.from_bytes(data[at + 1 : at + 4], "big")
    if flags & 0x8:
        skipped = 8 * bool(flags & 0x1) + 4 * bool(flags & 0x2)
        usual = struct.unpack(">I", data[at + 8 + skipped : at + 12 + skipped])[0]
    total = 0
    for at, _ in _inside(data, start, end, b"trun"):
        flags, count = struct.unpack(">II", data[at : at + 8])
        if not flags & 0x100:
            total += count * usual
            continue
        first = at + 8 + 4 * bool(flags & 0x1) + 4 * bool(flags & 0x4)
        size = 4 * sum(bool(flags & bit) for bit in (0x100, 0x200, 0x400, 0x800))
        # A sample's length is the first of its fields.
        total += sum(struct.unpack_from(">I", data, first + n * size)[0] for n in range(count))
    return total


def mp4_duration_ms(data: bytes) -> int | None:
    """Playing time, or None for a file that does not say it. A fragmented file, which phones and
    screen recorders write, has only its beginning in the movie header: the rest of each track is
    in the fragments after it."""
    try:
        for start, end in _inside(data, 0, len(data), b"moov"):
            lengths = [_length(data, at) for at, _ in _inside(data, start, end, b"mvhd")]
            usual = {}
            for at, _ in _inside(data, start, end, b"mvex", b"trex"):
                track, _, usual[track] = struct.unpack(">III", data[at + 4 : at + 16])
            for at, stop in _inside(data, start, end, b"trak") if usual else ():
                head, _ = _inside(data, at, stop, b"tkhd")[0]
                track = struct.unpack_from(">I", data, head + (20 if data[head] == 1 else 12))[0]
                scale, length = _length(data, _inside(data, at, stop, b"mdia", b"mdhd")[0][0])
                for part, limit in _inside(data, 0, len(data), b"moof", b"traf"):
                    owner = _inside(data, part, limit, b"tfhd")[0][0]
                    if struct.unpack_from(">I", data, owner + 4)[0] == track:
                        length += _fragment_length(data, part, limit, usual.get(track, 0))
                lengths.append((scale, length))
            return (
                max((round(n * 1000 / scale) for scale, n in lengths if scale), default=0) or None
            )
    except (struct.error, IndexError):
        pass  # Cut short or damaged.
    return None


def _play_command(shape_id: int, ctn_id: int, duration_ms: int) -> Any:
    """PowerPoint's own "Play" media effect: starts the video with the step it belongs to, and
    lasts as long as the video, so an after-previous step waits for it to end."""
    from lxml import etree

    par = etree.Element(f"{{{P_NS}}}par")
    ctn = etree.SubElement(
        par,
        f"{{{P_NS}}}cTn",
        id=str(ctn_id),
        presetID="1",
        presetClass="mediacall",
        presetSubtype="0",
        fill="hold",
        nodeType="withEffect",
    )
    etree.SubElement(etree.SubElement(ctn, f"{{{P_NS}}}stCondLst"), f"{{{P_NS}}}cond", delay="0")
    cmd = etree.SubElement(
        etree.SubElement(ctn, f"{{{P_NS}}}childTnLst"), f"{{{P_NS}}}cmd", type="call"
    )
    cmd.set("cmd", "playFrom(0.0)")
    behavior = etree.SubElement(cmd, f"{{{P_NS}}}cBhvr")
    etree.SubElement(
        behavior, f"{{{P_NS}}}cTn", id=str(ctn_id + 1), dur=str(max(duration_ms, 1)), fill="hold"
    )
    target = etree.SubElement(behavior, f"{{{P_NS}}}tgtEl")
    etree.SubElement(target, f"{{{P_NS}}}spTgt", spid=str(shape_id))
    return par


def _round_corners(movie: Any) -> None:
    geometry = movie._element.find(f"{{{P_NS}}}spPr/{{{_A}}}prstGeom")
    if geometry is not None:
        geometry.set("prst", "roundRect")


FRAMES = ("", "phone")
# The phone's look, as fractions of the screen (the video) width: an even bezel on every side,
# so the video fills the screen; an earpiece bar over the screen's top edge; side keys standing
# just off the body's edges.
_BEZEL = 0.05
_BODY_RADIUS = 0.16
_EARPIECE = (0.36, 0.035)
_KEY_WIDTH = 0.025


def _rounded_box(
    shapes: Any, left: int, top: int, width: int, height: int, fill: str, radius: float
) -> Any:
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE

    box = shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    box.adjustments[0] = radius
    box.fill.solid()
    # python-pptx leaves RGBColor untyped.
    box.fill.fore_color.rgb = cast(Callable[[str], Any], RGBColor.from_string)(fill)
    box.line.fill.background()
    return box


def _phone_frame(shapes: Any, movie: Any) -> list[Any]:
    """A drawn phone around `movie`: the body and side keys under it, the earpiece over it."""
    left, top, width, height = movie.left, movie.top, movie.width, movie.height
    bezel = round(width * _BEZEL)
    body_w, body_h = width + 2 * bezel, height + 2 * bezel
    body = _rounded_box(
        shapes,
        left - bezel,
        top - bezel,
        body_w,
        body_h,
        "111111",
        _BODY_RADIUS * width / min(body_w, body_h),
    )
    key_w = max(round(width * _KEY_WIDTH), 1)
    keys = [
        _rounded_box(
            shapes,
            left - bezel - key_w,
            top + round(height * y),
            key_w,
            round(height * h),
            "2B2B2B",
            0.5,
        )
        for y, h in ((0.16, 0.06), (0.26, 0.1), (0.38, 0.1))
    ]
    keys.append(
        _rounded_box(
            shapes,
            left + width + bezel,
            top + round(height * 0.24),
            key_w,
            round(height * 0.14),
            "2B2B2B",
            0.5,
        )
    )
    tree = movie._element.getparent()
    for part in (body, *keys):
        tree.remove(part._element)
        movie._element.addprevious(part._element)
    bar_w, bar_h = round(width * _EARPIECE[0]), round(width * _EARPIECE[1]) + bezel
    earpiece = _rounded_box(
        shapes, left + (width - bar_w) // 2, top - bezel, bar_w, bar_h, "111111", 0.5
    )
    for part, name in ((body, "Phone body"), (earpiece, "Phone earpiece")):
        part.name = name
    for key in keys:
        key.name = "Phone key"
    return [body, *keys, earpiece]


class VideoMixin(ToolkitBase):
    @locked_by_path
    def add_pptx_video(
        self,
        path: str,
        slide: int,
        video_path: str,
        left_in: float,
        top_in: float,
        width_in: float,
        height_in: float,
        poster_path: str = "",
        start: str = "",
        rounded: bool = False,
        frame: str = "",
    ) -> dict[str, object]:
        if frame not in FRAMES:
            raise ValueError(f"frame must be one of {list(FRAMES)}")
        if start and start not in TRIGGERS:
            raise ValueError(f"start must be one of {sorted(TRIGGERS)}, or empty")
        video_file = self._check_readable(video_path)
        mime = VIDEO_TYPES.get(video_file.suffix.lower())
        if mime is None:
            raise ValueError(f"{video_file.name}: use one of {', '.join(sorted(VIDEO_TYPES))}")
        poster = str(self._check_readable(poster_path)) if poster_path else None
        edit, file_path, target_slide = self._edit_slide(path, slide)
        from pptx.util import Inches

        let_media_be_compared(target_slide.part.package)
        with edit.related_parts(target_slide.part):
            movie = target_slide.shapes.add_movie(
                str(video_file),
                Inches(left_in),
                Inches(top_in),
                Inches(width_in),
                Inches(height_in),
                poster_frame_image=poster,
                mime_type=mime,
            )
        if rounded or frame:
            _round_corners(movie)
        drawn = _phone_frame(target_slide.shapes, movie) if frame == "phone" else []
        duration_ms = (
            mp4_duration_ms(Path(video_file).read_bytes()) if mime == "video/mp4" else None
        )
        if start:
            add_animation_step(
                target_slide.element, movie.shape_id, "entrance_appear", 1, start, 0, None
            )
            timing = target_slide.element.find(f"{{{P_NS}}}timing")
            main = timing.find(f".//{{{P_NS}}}cTn[@nodeType='mainSeq']/{{{P_NS}}}childTnLst")
            step = main[-1].find(f"{{{P_NS}}}cTn/{{{P_NS}}}childTnLst")[-1]
            step.find(f"{{{P_NS}}}cTn/{{{P_NS}}}childTnLst").append(
                _play_command(movie.shape_id, next_timing_id(timing), duration_ms or 0)
            )
        assert_ooxml_valid(target_slide.element, "AddVideo")
        for shape in (movie, *drawn):
            edit.scope.request(slide, shape.shape_id, "shape")
        edit.scope.slide_field(slide, "timing")
        result: dict[str, object] = {
            **edit.commit(edit.files),
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": list(target_slide.shapes).index(movie),
            "name": movie.name,
            "bytes": video_file.stat().st_size,
            "duration_s": None if duration_ms is None else duration_ms / 1000,
            "start": start or "click the video to play",
        }
        if drawn:
            body = drawn[0]
            result["frame"] = {
                "left_in": round(body.left / 914400, 3),
                "top_in": round(body.top / 914400, 3),
                "width_in": round(body.width / 914400, 3),
                "height_in": round(body.height / 914400, 3),
            }
        if poster is None:
            result["note"] = (
                "The poster is a generic placeholder; pass poster_path with a frame of the video "
                "so the slide shows it before it plays."
            )
        if start == "after-previous" and duration_ms is None:
            result["note"] = (
                "This file's length could not be read, so the next after-previous video will "
                "not wait for it to end."
            )
        return result
