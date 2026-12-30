"""Videos embedded as PowerPoint does: the file's bytes kept, and a chain that shows and plays
each one when the one before has finished, from a single click."""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor

from coscribe.tools.office.pptx.toolkit import PresentationToolkit
from coscribe.tools.office.pptx.video import mp4_duration_ms

_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(body), kind) + body


def _mp4(seconds: int, tag: bytes) -> bytes:
    """A minimal file with a movie header: 1000 units a second, `seconds` long."""
    header = bytes(12) + struct.pack(">II", 1000, seconds * 1000) + bytes(80)
    return _box(b"ftyp", b"isom" + bytes(4)) + _box(b"moov", _box(b"mvhd", header)) + tag


def _deck(root: Path) -> None:
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(str(root / "d.pptx"))
    for name, seconds in (("a", 6), ("b", 4), ("c", 6)):
        (root / f"{name}.mp4").write_bytes(_mp4(seconds, name.encode() * 50))


def test_the_length_is_read_from_the_movie_header():
    assert mp4_duration_ms(_mp4(6, b"x")) == 6000
    assert mp4_duration_ms(b"not a video") is None


def _fragmented(tracks: list[tuple[int, int, list[bytes]]]) -> bytes:
    """A file whose movie header says one second, with `(scale, usual length, runs)` a track."""
    word = struct.Struct(">I").pack
    moov = _box(b"mvhd", bytes(12) + struct.pack(">II", 1000, 1000))
    fragments = b""
    for number, (scale, usual, runs) in enumerate(tracks, 1):
        header = _box(b"mdhd", bytes(12) + struct.pack(">II", scale, scale))
        track = _box(b"tkhd", bytes(12) + word(number)) + _box(b"mdia", header)
        moov += _box(b"trak", track) + _box(
            b"mvex", _box(b"trex", bytes(4) + struct.pack(">III", number, 1, usual))
        )
        for run in runs:
            head = _box(b"tfhd", bytes(4) + word(number))
            fragments += _box(b"moof", _box(b"traf", head + _box(b"trun", run)))
    return _box(b"ftyp", b"iso5" + bytes(4)) + _box(b"moov", moov) + fragments


def test_the_length_of_a_fragmented_video_counts_its_fragments():
    usual = struct.pack(">II", 0, 10)  # Ten samples of the track's usual length.
    own = struct.pack(">IIi", 0x301, 2, 0) + struct.pack(">IIII", 500, 9, 700, 9)
    video, sound = (1000, 100, [usual, usual]), (1000, 100, [own])
    assert mp4_duration_ms(_fragmented([video])) == 3000
    assert mp4_duration_ms(_fragmented([sound])) == 2200
    assert mp4_duration_ms(_fragmented([sound, video])) == 3000
    assert mp4_duration_ms(_fragmented([video])[:-4]) is None


def test_three_videos_play_one_after_another_from_one_click(tmp_path: Path):
    _deck(tmp_path)
    toolkit = PresentationToolkit(tmp_path)
    for index, (name, start) in enumerate(
        (("a", "on-click"), ("b", "after-previous"), ("c", "after-previous"))
    ):
        result = toolkit.add_pptx_video(
            "d.pptx", 1, f"{name}.mp4", 1 + 3 * index, 1, 2, 4, start=start, rounded=True
        )
        assert result["duration_s"] in (6.0, 4.0)

    slide = Presentation(str(tmp_path / "d.pptx")).slides[0]
    timing = slide.element.find(f"{_P}timing")
    main = timing.find(f".//{_P}cTn[@nodeType='mainSeq']")
    clicks = [c for c in main.iter(f"{_P}cond") if c.get("delay") == "indefinite"]
    assert len(clicks) == 1
    starts = {}
    for command in main.iter(f"{_P}cmd"):
        assert command.get("cmd") == "playFrom(0.0)"
        step = command.getparent().getparent().getparent().getparent().getparent()
        delay = step.find(f"{_P}stCondLst/{_P}cond").get("delay")
        starts[command.find(f".//{_P}spTgt").get("spid")] = int(delay)
    assert sorted(starts.values()) == [0, 6000, 10000]
    for shape in slide.shapes:
        assert (
            shape._element.find(f"{_P}spPr")
            .find("{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom")
            .get("prst")
            == "roundRect"
        )
    with zipfile.ZipFile(tmp_path / "d.pptx") as package:
        media = sorted(
            n for n in package.namelist() if n.startswith("ppt/media/") and n.endswith(".mp4")
        )
        embedded = sorted(package.read(n) for n in media)
    assert embedded == sorted((tmp_path / f"{n}.mp4").read_bytes() for n in "abc")


def test_an_unknown_start_or_format_is_refused(tmp_path: Path):
    _deck(tmp_path)
    before = (tmp_path / "d.pptx").read_bytes()
    toolkit = PresentationToolkit(tmp_path)
    with pytest.raises(ValueError, match="start must be"):
        toolkit.add_pptx_video("d.pptx", 1, "a.mp4", 1, 1, 2, 4, start="later")
    (tmp_path / "a.gif").write_bytes(b"GIF89a")
    with pytest.raises(ValueError, match="use one of"):
        toolkit.add_pptx_video("d.pptx", 1, "a.gif", 1, 1, 2, 4)
    assert (tmp_path / "d.pptx").read_bytes() == before


def test_a_phone_frame_is_drawn_round_the_video_with_an_even_bezel(tmp_path: Path):
    _deck(tmp_path)
    toolkit = PresentationToolkit(tmp_path)

    result = toolkit.add_pptx_video("d.pptx", 1, "a.mp4", 2, 1, 2, 4, frame="phone")

    shapes = list(Presentation(str(tmp_path / "d.pptx")).slides[0].shapes)
    names = [s.name for s in shapes]
    video = shapes[result["shape_index"]]
    body = shapes[names.index("Phone body")]
    # Body and keys under the video, the earpiece over it.
    assert names.index("Phone body") < result["shape_index"] < names.index("Phone earpiece")
    assert names.count("Phone key") == 4
    bezels = {
        video.left - body.left,
        video.top - body.top,
        body.left + body.width - video.left - video.width,
        body.top + body.height - video.top - video.height,
    }
    assert len(bezels) == 1 and bezels.pop() > 0
    assert body.fill.fore_color.rgb == RGBColor.from_string("111111")
    assert video._element.find(f"{_P}spPr/{_A}prstGeom").get("prst") == "roundRect"
    assert result["frame"]["width_in"] == pytest.approx(body.width / 914400, abs=0.001)
    earpiece = shapes[names.index("Phone earpiece")]
    assert body.top <= earpiece.top < video.top + video.height * 0.1


def test_an_unknown_frame_is_refused(tmp_path: Path):
    _deck(tmp_path)

    with pytest.raises(ValueError, match="frame"):
        PresentationToolkit(tmp_path).add_pptx_video("d.pptx", 1, "a.mp4", 1, 1, 2, 4, frame="tv")
