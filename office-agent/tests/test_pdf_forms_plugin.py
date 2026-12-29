"""Exercise the standalone form scripts through the commands in FORMS.md."""

import json
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader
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
