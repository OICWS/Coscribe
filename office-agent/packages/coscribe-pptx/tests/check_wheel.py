"""Exercise the installed PowerPoint command without the app or MCP adapter."""

import json
import shutil
import subprocess
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from coscribe_pptx import check_file, compile_pages, compile_sections
from pptx import Presentation
from pptx.util import Emu


def test_a_group_moved_on_the_slide_is_checked_where_it_is_drawn(tmp_path: Path) -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    box = group.shapes.add_textbox(Emu(500_000), Emu(3_000_000), Emu(3_000_000), Emu(400_000))
    box.text_frame.text = "A caption inside a group"
    group.left = prs.slide_width - Emu(1_000_000)
    path = tmp_path / "moved-group.pptx"
    prs.save(str(path))

    original = path.read_bytes()
    report = check_file(path)
    assert path.read_bytes() == original
    assert not report.ok and any(
        "A caption inside a group" in error and "runs past the right edge" in error
        for error in report.pages[0].errors
    ), report.as_dict()


def test_a_placeholder_placed_by_its_layout_is_checked(tmp_path: Path) -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    title = slide.shapes.title
    title.text = "Quarterly results"
    assert title._element.spPr.xfrm is None
    over = slide.shapes.add_textbox(title.left, title.top, title.width, title.height)
    over.text_frame.text = "Draft, do not circulate"
    path = tmp_path / "inherited-title.pptx"
    prs.save(str(path))

    original = path.read_bytes()
    report = check_file(path)
    assert path.read_bytes() == original
    assert not report.ok and any(
        "drawn over each other" in error for error in report.pages[0].errors
    ), report.as_dict()


def check() -> None:
    assert find_spec("coscribe") is None and find_spec("coscribe_mcp") is None
    assert callable(compile_pages) and callable(compile_sections)
    command = shutil.which("coscribe-pptx")
    assert command is not None, "The standalone wheel did not install its command"

    with TemporaryDirectory(prefix="coscribe pptx ") as folder:
        test_a_group_moved_on_the_slide_is_checked_where_it_is_drawn(Path(folder))
        test_a_placeholder_placed_by_its_layout_is_checked(Path(folder))

        pages = Path(folder) / "pages"
        pages.mkdir()
        (pages / "01.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">'
            '<text id="title" x="80" y="100" font-size="36" fill="#111111">Results</text></svg>',
            encoding="utf-8",
        )
        for args in (["build", "pages", "out.pptx"], ["check", "out.pptx"]):
            result = json.loads(subprocess.check_output([command, *args], cwd=folder))
            assert result["ok"] and result["slides"] == 1, result

        manifest = json.loads((pages / "build.json").read_text(encoding="utf-8"))
        assert [p["page"] for p in manifest["pages"]] == ["01.svg"]
        assert not (pages / ".history").exists()
        slides = Presentation(Path(folder) / "out.pptx").slides
        assert len(slides) == 1
        assert any(shape.has_text_frame and shape.text == "Results" for shape in slides[0].shapes)


if __name__ == "__main__":
    check()
