"""measure_picture reads a drawn flowchart back in page coordinates."""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from coscribe.tools.office.pptx.picture_measure import measure_picture


def _flowchart(path: Path) -> None:
    # 1600x900 on a 1280x720 page: everything comes back at 0.8 of its pixel size.
    picture = Image.new("RGB", (1600, 900), "#FFFFFF")
    draw = ImageDraw.Draw(picture)
    draw.rounded_rectangle(
        (100, 200, 400, 350), radius=20, fill="#E3F2FD", outline="#1E88E5", width=4
    )
    draw.polygon(
        [(900, 150), (1050, 275), (900, 400), (750, 275)], fill="#FFF3E0", outline="#FB8C00"
    )
    draw.line((420, 275, 700, 275), fill="#37474F", width=5)
    draw.polygon([(700, 260), (730, 275), (700, 290)], fill="#37474F")
    draw.text((150, 600), "Start here", fill="#212121", font=ImageFont.load_default(size=40))
    picture.save(path)


def _numbers(line: str) -> list[int]:
    return [int(v) for v in re.findall(r"(?<![#\w])\d+", line)]


def test_a_flowchart_comes_back_measured_in_page_coordinates(tmp_path: Path) -> None:
    _flowchart(tmp_path / "chart.png")

    report = measure_picture(tmp_path / "chart.png").splitlines()

    assert report[0].startswith("Picture 1600x900 px, drawn at x=0 y=0 size 1280x720")
    box = next(line for line in report if "fill #E3F2FD" in line)
    x, y, width, height = _numbers(box)[:4]
    assert (
        abs(x - 80) <= 3 and abs(y - 160) <= 3 and abs(width - 240) <= 4 and abs(height - 120) <= 4
    )
    assert "border #1E88E5" in box and "corner radius" in box
    diamond = next(
        line for line in report if line.strip().startswith("centre") and "#FFF3E0" in line
    )
    assert _numbers(diamond)[:2] == [720, 220]
    assert any("arrow at right" in line and "#37474F" in line for line in report)
    text = report[report.index(next(line for line in report if line.startswith("Text lines"))) + 1]
    x, y, width, height = _numbers(text)[:4]
    assert abs(x - 120) <= 4 and abs(y - 488) <= 8 and 120 <= width <= 190 and 18 <= height <= 30
    assert "#212121" in text


def test_a_frame_round_the_page_is_an_unfilled_box_on_the_background(tmp_path: Path) -> None:
    # A blue frame a few pixels in from the edge encloses everything, so the area it encloses is
    # the largest; the background is still the white inside it.
    picture = Image.new("RGB", (1600, 900), "#FFFFFF")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((8, 8, 1591, 891), outline="#275FAC", width=4)
    draw.rectangle((300, 300, 600, 450), fill="#167AD7", outline="#142D4D", width=4)
    picture.save(tmp_path / "framed.png")

    report = measure_picture(tmp_path / "framed.png").splitlines()

    assert report[1] == "Background #FFFFFF"
    frame = next(line for line in report if "fill none border" in line)
    x, y, width, height = _numbers(frame)[:4]
    assert abs(x - 8) <= 3 and abs(y - 8) <= 3 and abs(width - 1266) <= 6 and abs(height - 706) <= 6
    assert re.search(r"border #275FAC 3\.\d$", frame)  # 4 pixels at 0.8
    box = next(line for line in report if "fill #167AD7" in line)
    assert "border #142D4D" in box
