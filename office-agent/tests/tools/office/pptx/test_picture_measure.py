"""MeasurePicture reads a drawn flowchart back in page coordinates."""

from __future__ import annotations

import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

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


def _icon_and_words(path: Path) -> None:
    picture = Image.new("RGB", (1280, 720), "#FFFFFF")
    draw = ImageDraw.Draw(picture)
    font = ImageFont.load_default(size=24)
    draw.text((300, 100), "Server room check", fill="#202020", font=font)
    draw.text((300, 400), "Restore the site", fill="#202020", font=font)
    # A star: no box, ellipse or line, and three times as tall as the words.
    star = [
        (200 + 34 * math.cos(math.radians(a)), 450 + 34 * math.sin(math.radians(a)))
        for a in range(-90, 270, 36)
    ]
    points = [
        p if i % 2 == 0 else (200 + (p[0] - 200) * 0.45, 450 + (p[1] - 450) * 0.45)
        for i, p in enumerate(star)
    ]
    draw.polygon(points, fill="#F2551A")
    # A title set one large letter per line, which is text, not icons.
    for i, letter in enumerate("KWX"):
        draw.text(
            (1100, 150 + 90 * i), letter, fill="#C00000", font=ImageFont.load_default(size=80)
        )
    picture.save(path)


def test_an_icon_is_listed_with_its_box_and_a_column_of_letters_is_not(tmp_path: Path) -> None:
    _icon_and_words(tmp_path / "icon.png")

    report = measure_picture(tmp_path / "icon.png").splitlines()

    start = next(i for i, line in enumerate(report) if line.startswith("Icons"))
    end = next(i for i, line in enumerate(report) if line.startswith("Text lines"))
    icons = report[start + 1 : end]
    assert len(icons) == 1, icons
    x, y, width, height = _numbers(icons[0])[:4]
    assert abs(x - 167) <= 4 and abs(y - 416) <= 4 and 60 <= width <= 72 and 56 <= height <= 68
    assert "#F2551A" in icons[0]


def test_a_pale_circle_whose_edge_fades_in_is_still_found(tmp_path: Path) -> None:
    # Drawn large and shrunk, the edge between the pale tint and white steps in less than the
    # neighbour test parts, so only its distance from the background sets it apart.
    big = Image.new("RGB", (3200, 1800), "#FFFFFF")
    ImageDraw.Draw(big).ellipse((400, 400, 800, 800), fill="#E3EEF3")
    big.resize((1600, 900), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(1.5)).save(
        tmp_path / "pale.png"
    )

    report = measure_picture(tmp_path / "pale.png").splitlines()

    circle = next(line for line in report if line.strip().startswith("centre"))
    cx, cy, rx, ry = _numbers(circle)[:4]
    assert abs(cx - 240) <= 3 and abs(cy - 240) <= 3 and abs(rx - 80) <= 4 and abs(ry - 80) <= 4
    assert "#E3EEF3" in circle or "#E3EEF4" in circle or "#E4EEF3" in circle


def _dashed_box(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], colour: str) -> None:
    left, top, right, bottom = box
    for x in range(left + 10, right - 10, 14):
        draw.rectangle((x, top, x + 7, top + 1), fill=colour)
        draw.rectangle((x, bottom - 1, x + 7, bottom), fill=colour)
    for y in range(top + 10, bottom - 10, 14):
        draw.rectangle((left, y, left + 1, y + 7), fill=colour)
        draw.rectangle((right - 1, y, right, y + 7), fill=colour)


def test_a_dashed_box_is_listed_with_its_pale_fill_and_not_as_tiny_text(tmp_path: Path) -> None:
    # Two dashed group frames on one row with a faint tint inside, the way a diagram groups its
    # steps: each dash is a mark of its own, so each side used to read as a line of 2 pt text.
    picture = Image.new("RGB", (1280, 720), "#FDFDFD")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((100, 100, 500, 400), fill="#FEF6EC")
    _dashed_box(draw, (100, 100, 500, 400), "#F2873A")
    _dashed_box(draw, (600, 100, 1000, 400), "#2FAAA5")
    draw.rounded_rectangle((180, 200, 420, 300), radius=12, fill="#FFFFFF", outline="#F2873A")
    picture.save(tmp_path / "groups.png")

    report = measure_picture(tmp_path / "groups.png").splitlines()

    start = report.index(next(line for line in report if line.startswith("Dashed boxes")))
    dashed = sorted(_numbers(line)[:4] + [line] for line in report[start + 1 : start + 3])
    assert all(line.startswith("  ") for *_, line in dashed)
    (x, y, width, height, orange), (x2, _, width2, _, teal) = dashed
    assert abs(x - 100) <= 2 and abs(y - 100) <= 2 and abs(width - 400) <= 3
    assert abs(height - 300) <= 3 and "fill #FEF6EC" in orange and "border #F" in orange
    assert abs(x2 - 600) <= 2 and abs(width2 - 400) <= 3 and "fill none" in teal
    assert not any(line.startswith("Text lines") for line in report)  # no side read as text


def test_a_soft_edged_line_and_a_slanted_curve_are_read_at_their_drawn_width(
    tmp_path: Path,
) -> None:
    # Drawn four times over and shrunk, as a renderer smooths edges: a 3 px legend line and a
    # 3 px cable sloping down. Counting ink pixels read them at 5 and 6 px.
    big = Image.new("RGB", (5120, 2880), "#FFFFFF")
    draw = ImageDraw.Draw(big)
    draw.line((400, 2402, 1200, 2402), fill="#111214", width=12)  # half a pixel off the grid
    curve = [(1600 + 8 * t, 600 + 1400 * math.sin(t / 100 * math.pi / 2)) for t in range(201)]
    draw.line(curve, fill="#33A83D", width=12, joint="curve")
    big.resize((1280, 720), Image.Resampling.BOX).save(tmp_path / "lines.png")

    report = measure_picture(tmp_path / "lines.png").splitlines()

    start = report.index(next(line for line in report if line.startswith("Thin strokes")))
    line, curve = sorted(
        (_numbers(line)[:2], float(line.split()[5]))
        for line in report[start + 1 :]
        if line.startswith("  ")
    )
    assert line[0] == [100, 599] and abs(line[1] - 3) <= 0.4, line
    assert curve[0] == [399, 150] and abs(curve[1] - 3) <= 0.5, curve


def test_boxes_a_diagram_repeats_come_back_in_one_style(tmp_path: Path) -> None:
    # Five step boxes drawn smooth (four times over, then shrunk); one reads a shade off and a
    # little thinner, as one copy often does.
    big = Image.new("RGB", (5120, 2880), "#FDFCFC")
    draw = ImageDraw.Draw(big)
    for i in range(5):
        odd = i == 2
        draw.rounded_rectangle(
            (80 + 1000 * i, 1200, 840 + 1000 * i, 1880),
            radius=32,
            fill="#F3F6FA",
            outline="#7EB3D9" if odd else "#8BBAD9",
            width=6 if odd else 8,
        )
    big.resize((1280, 720), Image.Resampling.BOX).save(tmp_path / "steps.png")

    report = measure_picture(tmp_path / "steps.png").splitlines()

    start = report.index(next(line for line in report if line.startswith("Boxes")))
    styles = {line.split(" fill ")[1] for line in report[start + 1 : start + 6]}
    sizes = {tuple(_numbers(line)[2:4]) for line in report[start + 1 : start + 6]}
    assert len(styles) == 1 and len(sizes) == 1, (styles, sizes)


def test_a_short_dashed_label_box_is_found_from_two_dashes_at_each_end(tmp_path: Path) -> None:
    # A one-line callout in a dashed box 50 px tall: each end holds only two dashes.
    picture = Image.new("RGB", (1280, 720), "#FFFFFF")
    draw = ImageDraw.Draw(picture)
    _dashed_box(draw, (400, 300, 640, 350), "#1B5AA8")
    draw.text((440, 312), "Signal capture", fill="#1B2B44", font=ImageFont.load_default(size=22))
    picture.save(tmp_path / "callout.png")

    report = measure_picture(tmp_path / "callout.png").splitlines()

    start = report.index(next(line for line in report if line.startswith("Dashed boxes")))
    x, y, width, height = _numbers(report[start + 1])[:4]
    assert abs(x - 400) <= 2 and abs(y - 300) <= 2 and abs(width - 240) <= 3
    assert abs(height - 50) <= 3 and "fill none" in report[start + 1]


def test_text_centred_in_its_box_is_said_to_be_and_left_set_text_is_not(tmp_path: Path) -> None:
    picture = Image.new("RGB", (1280, 720), "#FFFFFF")
    draw = ImageDraw.Draw(picture)
    font = ImageFont.load_default(size=22)
    for left, align in ((100, "center"), (700, "left")):
        draw.rounded_rectangle(
            (left, 200, left + 400, 400), radius=10, fill="#F3F6FA", outline="#8BBAD9", width=2
        )
        for row, words in enumerate(("Site down at 8:40", "Orders stop", "Team paged")):
            width = draw.textlength(words, font=font)
            x = left + (400 - width) / 2 if align == "center" else left + 20
            draw.text((x, 240 + 40 * row), words, fill="#151B2A", font=font)
    picture.save(tmp_path / "notes.png")

    report = measure_picture(tmp_path / "notes.png").splitlines()

    start = report.index(next(line for line in report if line.startswith("Text lines")))
    lines = [(_numbers(line)[0], line) for line in report[start + 1 :]]
    assert all(line.endswith("centred in its box") for x, line in lines if x < 600)
    assert not any("centred" in line for x, line in lines if x > 600)
    assert len(lines) == 6


def test_build_reuses_measurement_until_the_reference_changes(tmp_path: Path) -> None:
    from unittest.mock import patch

    from coscribe.tools.office.pptx.engine.picture_sizes import text_lines

    path = tmp_path / "example.png"
    Image.new("RGB", (150, 90), "#123ABC").save(path)
    with patch.object(Image, "open", wraps=Image.open) as opened:
        first = measure_picture(path)
        text_lines(path, 1280, 720)
        assert opened.call_count == 1
        assert measure_picture(path, 1920, 1080) != first
        Image.new("RGB", (150, 90), "#ABC123").save(path)
        assert measure_picture(path) != first


def test_large_references_bypass_measurement_cache(tmp_path: Path) -> None:
    from unittest.mock import patch

    path = tmp_path / "large.png"
    Image.new("RGB", (64, 64), "#123456").save(path)
    with path.open("ab") as stream:
        stream.truncate(2 * 1024 * 1024 + 1)
    with patch.object(Image, "open", wraps=Image.open) as opened:
        assert measure_picture(path) == measure_picture(path)
        assert opened.call_count == 2
