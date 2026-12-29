"""Exercise the standalone form scripts through the commands in FORMS.md."""

import json
import subprocess
import sys
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools import load_skills

SKILL = Path(__file__).resolve().parents[2] / "plugins/pdf/skills/pdf-forms"


def test_both_marketplaces_offer_the_single_pdf_forms_skill() -> None:
    repo = SKILL.parents[3]
    for path in (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json"):
        market = json.loads((repo / path).read_text(encoding="utf-8"))
        (plugin,) = [p for p in market["plugins"] if p["name"] == "pdf"]
        source = plugin["source"]
        assert (source if isinstance(source, str) else source["path"]) == "./plugins/pdf"

    (skill,) = [s for s in load_skills(repo / "plugins") if s.plugin == "pdf"]
    assert skill.name == "pdf-forms" and skill.dir == SKILL
    assert "fill" in skill.description.lower() and "form" in skill.description.lower()


def _run(script: str, *paths: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", SKILL / "scripts" / script, *paths],
        capture_output=True,
        text=True,
        check=False,
    )


def _extract(source: Path) -> list[dict]:
    info = source.with_suffix(".json")
    result = _run("extract_form_field_info.py", source, info)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(info.read_text(encoding="utf-8"))


def _fill(source: Path, output: Path, values: list[dict]) -> subprocess.CompletedProcess[str]:
    data = source.parent / "values.json"
    data.write_text(json.dumps(values), encoding="utf-8")
    return _run("fill_fillable_fields.py", source, data, output)


def test_choice_keeps_whole_strings_and_distinct_export_values(tmp_path: Path) -> None:
    source, output = tmp_path / "choice.pdf", tmp_path / "filled.pdf"
    pdf = Canvas(str(source))
    pdf.acroForm.choice(name="city", options=["Paris", ("London", "GB"), "X"], value="Paris")
    pdf.showPage()
    pdf.save()

    (city,) = _extract(source)
    assert city["choice_options"] == [
        {"value": "Paris", "text": "Paris"},
        {"value": "GB", "text": "London"},
        {"value": "X", "text": "X"},
    ]
    result = _fill(source, output, [{**city, "value": "X"}])
    assert result.returncode == 0, result.stdout + result.stderr
    assert PdfReader(output).get_fields()["city"]["/V"] == "X"


def _annotate(
    source: Path, output: Path, text: str, *, pixels: bool = False
) -> subprocess.CompletedProcess[str]:
    page = (
        {"image_width": 600, "image_height": 400}
        if pixels
        else {
            "pdf_width": 300,
            "pdf_height": 200,
        }
    )
    field = {
        "page_number": 1,
        "entry_bounding_box": [80, 40, 480, 90] if pixels else [40, 20, 240, 45],
        "entry_text": {"text": text, "font_size": 14, "font_color": "FF0000"},
    }
    data = source.parent / "annotations.json"
    data.write_text(
        json.dumps({"pages": [{"page_number": 1, **page}], "form_fields": [field]}),
        encoding="utf-8",
    )
    return _run("fill_pdf_form_with_annotations.py", source, data, output)


def _render(path: Path, page: int = 0) -> Image.Image:
    with pdfium.PdfDocument(path) as document:
        document.init_forms()
        return document[page].render(draw_annots=True).to_pil().copy()


@pytest.mark.parametrize("pixels", [False, True])
def test_nonfillable_text_is_visible_inside_the_entry_box(tmp_path: Path, pixels: bool) -> None:
    source, output = tmp_path / "blank.pdf", tmp_path / "filled.pdf"
    pdf = PdfWriter()
    pdf.add_blank_page(width=300, height=200)
    pdf.write(source)
    text = "Lee (B) \\ West"
    result = _annotate(source, output, text, pixels=pixels)
    assert result.returncode == 0, result.stdout + result.stderr
    filled = _render(output)
    change = ImageChops.difference(_render(source), filled).getbbox()
    assert change
    left, top, right, bottom = change
    assert 40 <= left < right <= 240 and 20 <= top < bottom <= 45
    red, green, blue = filled.crop(change).getextrema()
    assert red[0] == 255 and green[0] == blue[0] == 0
    note = PdfReader(output).pages[0]["/Annots"][0].get_object()
    assert note["/Contents"] == text
    assert note["/AP"]["/N"].get_data()
