"""A video placed on a slide as PowerPoint embeds it: the file's own bytes, a poster frame, and
optionally an entrance that shows it and starts playback, chained after the one before. Scripts
that did this re-encoded the file, played every video at once or needed a click for each."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from ..._file_locks import locked_by_path
from ..._ooxml_validate import assert_ooxml_valid
from .animation import TRIGGERS, add_animation_step, next_timing_id
from .toolkit_base import ToolkitBase
from .xmlns import P_NS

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


def mp4_duration_ms(data: bytes) -> int | None:
    """Playing time from the movie header (`moov/mvhd`), or None for a file that has none."""
    for kind, body, end in _boxes(data, 0, len(data)):
        if kind != b"moov":
            continue
        for inner, at, _ in _boxes(data, body, end):
            if inner != b"mvhd":
                continue
            if data[at] == 1:
                scale, length = struct.unpack(">IQ", data[at + 20 : at + 32])
            else:
                scale, length = struct.unpack(">II", data[at + 12 : at + 20])
            return round(length * 1000 / scale) if scale else None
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
    ) -> dict[str, object]:
        if start and start not in TRIGGERS:
            raise ValueError(f"start must be one of {sorted(TRIGGERS)}, or empty")
        video_file = self._check_readable(video_path)
        mime = VIDEO_TYPES.get(video_file.suffix.lower())
        if mime is None:
            raise ValueError(f"{video_file.name}: use one of {', '.join(sorted(VIDEO_TYPES))}")
        poster = str(self._check_readable(poster_path)) if poster_path else None
        prs, file_path, target_slide = self._open_slide(path, slide)
        from pptx.util import Inches

        movie = target_slide.shapes.add_movie(
            str(video_file),
            Inches(left_in),
            Inches(top_in),
            Inches(width_in),
            Inches(height_in),
            poster_frame_image=poster,
            mime_type=mime,
        )
        if rounded:
            _round_corners(movie)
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
        assert_ooxml_valid(target_slide.element, "add_pptx_video")
        prs.save(str(file_path))
        result: dict[str, object] = {
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": len(target_slide.shapes) - 1,
            "name": movie.name,
            "bytes": video_file.stat().st_size,
            "duration_s": None if duration_ms is None else duration_ms / 1000,
            "start": start or "click the video to play",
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
