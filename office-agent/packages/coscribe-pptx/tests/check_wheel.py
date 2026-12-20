"""Exercise the installed PowerPoint command without the app or MCP adapter."""

import hashlib
import json
import shutil
import subprocess
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from coscribe_pptx import DeckSnapshot, check_file, compile_pages, compile_sections, inspect_deck
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu


def test_inspect_an_imported_deck(tmp_path: Path) -> None:
    path = tmp_path / "customer.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Emu(3000000), Emu(400000))
    box.text = "Before"
    other = prs.slides.add_slide(prs.slide_layouts[6])
    other.shapes.add_textbox(0, 0, Emu(3000000), Emu(400000)).text = "Second"
    other.shapes[0].text_frame.paragraphs[0].add_run().text = " run"
    ids = prs._element.sldIdLst
    ids.insert(0, ids[1])
    prs.save(path)
    original = path.read_bytes()
    snapshot = inspect_deck(original)
    assert isinstance(snapshot, DeckSnapshot) and snapshot.reason is None
    assert snapshot.revision == hashlib.sha256(original).hexdigest()
    assert (snapshot.width_emu, snapshot.height_emu) == (prs.slide_width, prs.slide_height)
    first, second = snapshot.slides
    assert (first.id, second.id) == (257, 256)
    assert first.objects[0].id == second.objects[0].id == 2
    assert "text" in first.objects[0].refusals and "text" not in first.objects[0].actions
    assert second.objects[0].text == "Before"
    assert second.objects[0].actions == ("text", "fill", "delete")
    assert second.actions == ("picture",)
    assert path.read_bytes() == original

    slide._element.set("show", "0")
    prs.save(path)
    hidden = inspect_deck(path.read_bytes())
    assert hidden.reason and not hidden.slides
    with ZipFile(path, "a") as package:
        package.writestr("_xmlsignatures/sig1.xml", b"<signature/>")
    protected = inspect_deck(path.read_bytes())
    assert "Signed" in protected.reason and not protected.slides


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
    assert report.ok and any(
        "may overlap" in warning for warning in report.pages[0].warnings
    ), report.as_dict()


def _edit_copy(command: str, folder: Path) -> None:
    def call(*args: str, code: int = 0) -> dict:
        run = subprocess.run([command, *args], cwd=folder, capture_output=True)
        assert run.returncode == code, (run.stdout, run.stderr)
        return json.loads(run.stdout)

    path = folder / "input.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Emu(3000000), Emu(400000)).text = "Before"
    slide.shapes.add_table(1, 2, 0, Emu(500000), Emu(3000000), Emu(400000))
    Image.new("RGB", (16, 8), "red").save(folder / "old.png")
    Image.new("RGB", (8, 16), "blue").save(folder / "new.png")
    slide.shapes.add_picture(str(folder / "old.png"), 0, Emu(1000000))
    prs.save(path)
    original = path.read_bytes()
    snapshot = call("inspect", path.name)
    page = snapshot["slides"][0]
    change = {
        "slide_id": page["id"], "shape_id": page["objects"][0]["id"],
        "action": "text", "value": "深圳",
    }
    batch = folder / "changes.json"
    table = page["objects"][1]
    assert "cell" in table["actions"]
    cell = {
        "action": "cell", "slide_id": page["id"], "shape_id": table["id"],
        "row": 0, "col": 1, "value": "125",
    }
    assert "bounds" in page["objects"][0]["actions"]
    bounds = {
        "slide_id": page["id"], "shape_id": change["shape_id"],
        "action": "bounds", "bounds_emu": {"left": 123, "width": 2900000},
    }
    picture = page["objects"][2]
    assert "replace_picture" in picture["actions"]
    swap = {
        "slide_id": page["id"], "shape_id": picture["id"],
        "action": "replace_picture", "image": "new.png",
    }
    batch.write_text(json.dumps([change, cell, bounds, swap]), encoding="utf-8")
    args = ("edit", path.name, "new.pptx", "--operations", batch.name, "--revision")
    output = folder / "new.pptx"
    assert not call(*args, "0" * 64, code=2)["ok"] and not output.exists()
    result = call(*args, snapshot["revision"])
    assert result["ok"] and result["affected"] == [
        [page["id"], change["shape_id"]], [page["id"], table["id"]], [page["id"], picture["id"]]
    ]
    shapes = Presentation(output).slides[0].shapes
    assert shapes[2].image.blob == (folder / "new.png").read_bytes()
    assert shapes[1].table.cell(0, 1).text == "125"
    assert (shapes[0].left, shapes[0].width) == (123, 2900000)
    reopened = call("inspect", output.name)
    assert reopened["revision"] == result["revision"] != snapshot["revision"]
    assert reopened["slides"][0]["objects"][0]["text"] == "深圳"
    output.write_bytes(b"keep")
    assert not call(*args, snapshot["revision"], code=2)["ok"]
    assert path.read_bytes() == original and output.read_bytes() == b"keep"


def check() -> None:
    assert find_spec("coscribe") is None and find_spec("coscribe_mcp") is None
    assert callable(compile_pages) and callable(compile_sections)
    command = shutil.which("coscribe-pptx")
    assert command is not None, "The standalone wheel did not install its command"

    with TemporaryDirectory(prefix="coscribe pptx ") as folder:
        _edit_copy(command, Path(folder))
        test_inspect_an_imported_deck(Path(folder))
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
    from coscribe_ooxml import CHART_SCHEMA, WORD_SCHEMA
    from coscribe_pptx.rendering import chart_color

    assert CHART_SCHEMA.is_file() and WORD_SCHEMA.is_file()
    assert len(chart_color(0)) == 6
    check()
