"""Exercise the shared PDF forms plugin through the commands in FORMS.md."""

import json
import runpy
import subprocess
import sys
from functools import partial
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    ByteStringObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    RectangleObject,
    TextStringObject,
)
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools import (
    all_skills,
    build_skill_tools,
    enabled_skill_names,
    load_builtin_skills,
    load_skills,
    set_skill_enabled,
)

PLUGIN = Path(__file__).resolve().parents[2] / "plugins/pdf"
SKILL = PLUGIN / "skills/pdf-forms"


def test_builtin_pdf_plugin_matches_the_whole_standalone_folder() -> None:
    (skill,) = [s for s in load_builtin_skills() if s.plugin == "pdf"]
    assert skill.builtin and skill.name == "pdf-forms" and not skill.builtin_tools()
    builtin = skill.plugin_dir
    assert builtin is not None and builtin.resolve() != PLUGIN.resolve()

    def files(root: Path) -> dict[Path, bytes]:
        return {
            path.relative_to(root): path.read_bytes()
            for path in root.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        }

    assert files(builtin) == files(PLUGIN)


def test_builtin_forms_and_optional_pdf_have_separate_names_and_switches(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    original = root / "pdf"
    original.mkdir(parents=True)
    (original / "SKILL.md").write_text(
        "---\nname: pdf\ndescription: PDF work\n---\nOriginal PDF skill.", encoding="utf-8"
    )

    skills = all_skills(root, state_dir=tmp_path)
    commands = skills.lookup(commands=True)
    assert commands["pdf"].dir == original
    assert commands["pdf-forms"].identity == "pdf:pdf-forms"
    load, read = build_skill_tools(skills)
    assert "Original PDF skill." in load("pdf")
    assert load("pdf-forms") == load("pdf:pdf-forms")
    assert read("pdf-forms", "FORMS.md") == (SKILL / "FORMS.md").read_text(encoding="utf-8")

    for off, on in (("pdf", "pdf-forms"), ("pdf-forms", "pdf")):
        set_skill_enabled(tmp_path, commands[off].identity, False)
        assert enabled_skill_names(root, tmp_path) & {"pdf", "pdf-forms"} == {on}
        set_skill_enabled(tmp_path, commands[off].identity, True)


def test_both_marketplaces_offer_the_single_pdf_forms_skill() -> None:
    repo = PLUGIN.parents[1]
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
    data.write_text(json.dumps(values, ensure_ascii=False), encoding="utf-8")
    return _run("fill_fillable_fields.py", source, data, output)


@pytest.mark.parametrize("control", ["choice", "listbox"])
def test_choice_keeps_whole_strings_and_distinct_export_values(
    tmp_path: Path, control: str
) -> None:
    source, output = tmp_path / "choice.pdf", tmp_path / "filled.pdf"
    pdf = Canvas(str(source))
    create = pdf.acroForm.choice if control == "choice" else pdf.acroForm.listbox
    create(name="city", options=["Paris", ("London", "GB"), "X"], value="Paris")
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
    saved = PdfReader(output)
    assert saved.get_fields()["city"]["/V"] == "X"
    assert b"(X) Tj" in saved.pages[0]["/Annots"][0].get_object()["/AP"]["/N"].get_data()


@pytest.mark.parametrize("script", ["check_bounding_boxes.py", "create_validation_image.py"])
def test_validation_reads_utf8_labels_on_a_legacy_windows_code_page(
    script: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    field = {
        "page_number": 1,
        "description": "姓名",
        "label_bounding_box": [1, 1, 20, 20],
        "entry_bounding_box": [25, 1, 80, 20],
    }
    fields = tmp_path / "fields.json"
    fields.write_text(json.dumps({"form_fields": [field]}, ensure_ascii=False), encoding="utf-8")
    page, output = tmp_path / "page.png", tmp_path / "boxes.png"
    Image.new("RGB", (90, 30), "white").save(page)
    args = [fields] if script == "check_bounding_boxes.py" else [1, fields, page, output]
    monkeypatch.setattr(sys, "argv", [script, *map(str, args)])
    # Reproduce the Windows default for this script alone, including on Linux CI.
    runpy.run_path(
        str(SKILL / "scripts" / script),
        run_name="__main__",
        init_globals={"open": partial(open, encoding="cp1252")},
    )
    if script == "check_bounding_boxes.py":
        assert "SUCCESS" in capsys.readouterr().out
    else:
        with Image.open(output) as image:
            assert image.getpixel((1, 1)) == (0, 0, 255)
            assert image.getpixel((25, 1)) == (255, 0, 0)


def test_extracted_json_preserves_non_ascii_names_even_on_an_ascii_locale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = tmp_path / "form.pdf"
    canvas = Canvas(str(pdf))
    canvas.drawString(20, 180, "Café")
    canvas.acroForm.textfield(name="Café", x=40, y=25, width=150, height=20)
    canvas.showPage()
    canvas.save()

    for name in ("field_info", "structure"):
        script = SKILL / "scripts" / f"extract_form_{name}.py"
        output = tmp_path / f"{name}.json"
        monkeypatch.setattr(sys, "argv", [str(script), str(pdf), str(output)])
        runpy.run_path(
            str(script), run_name="__main__", init_globals={"open": partial(open, encoding="ascii")}
        )
        data = json.loads(output.read_text(encoding="utf-8"))
        if name == "field_info":
            assert data[0]["field_id"] == "Café"
        else:
            assert data["labels"][0]["text"] == "Café"
            assert "Found:\n  - 1 pages\n  - 1 text labels" in capsys.readouterr().out


def _annotate(
    source: Path, output: Path, text: str, *, pixels: bool = False, page_number: int = 1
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
        "page_number": page_number,
        "entry_bounding_box": [80, 40, 480, 90] if pixels else [40, 20, 240, 45],
        "entry_text": {"text": text, "font_size": 14, "font_color": "FF0000"},
    }
    data = source.parent / "annotations.json"
    data.write_text(
        json.dumps(
            {"pages": [{"page_number": page_number, **page}], "form_fields": [field]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return _run("fill_pdf_form_with_annotations.py", source, data, output)


def _render(path: Path, page: int = 0) -> Image.Image:
    with pdfium.PdfDocument(path) as document:
        document.init_forms()
        return document[page].render(draw_annots=True).to_pil().copy()


@pytest.mark.parametrize(("pixels", "cropped"), [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_nonfillable_text_is_visible_inside_the_entry_box(
    tmp_path: Path, pixels: bool, cropped: bool, rotation: int
) -> None:
    source, output = tmp_path / "blank.pdf", tmp_path / "filled.pdf"
    pdf = PdfWriter()
    width, height = (200, 300) if rotation in (90, 270) else (300, 200)
    if cropped:
        page = pdf.add_blank_page(width=612, height=792).rotate(rotation)
        page.cropbox = RectangleObject((100, 200, 100 + width, 200 + height))
    else:
        pdf.add_blank_page(width=width, height=height).rotate(rotation)
    pdf.write(source)
    text = "Lee (B) \\ West"
    result = _annotate(source, output, text, pixels=pixels)
    assert result.returncode == 0, result.stdout + result.stderr
    filled = _render(output)
    assert filled.size == (300, 200)
    change = ImageChops.difference(_render(source), filled).getbbox()
    assert change
    left, top, right, bottom = change
    assert 40 <= left < right <= 240 and 20 <= top < bottom <= 45
    assert right - left > 3 * (bottom - top)
    red, green, blue = filled.crop(change).getextrema()
    assert red[0] == 255 and green[0] == blue[0] == 0
    page = PdfReader(output).pages[0]
    assert page.rotation == rotation
    note = page["/Annots"][0].get_object()
    assert note["/Contents"] == text
    assert note["/AP"]["/N"].get_data()


def _text_form(source: Path, value: str = "") -> None:
    pdf = Canvas(str(source), pagesize=(300, 200), invariant=True)
    pdf.acroForm.textfield(name="name", value=value, x=40, y=155, width=200, height=25)
    pdf.showPage()
    pdf.setPageSize((612, 792))
    pdf.showPage()
    pdf.save()


def test_conversion_needs_no_poppler_and_draws_both_kinds_of_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")
    source, output = tmp_path / "form.pdf", tmp_path / "copy.pdf"
    _text_form(source, "Visible")
    result = _annotate(source, output, "Red", page_number=2)
    assert result.returncode == 0, result.stdout + result.stderr
    images = tmp_path / "images"
    images.mkdir()
    result = _run("convert_pdf_to_images.py", output, images)
    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(p.name for p in images.iterdir()) == ["page_1.png", "page_2.png"]
    with Image.open(images / "page_1.png") as page:
        assert page.size == (834, 556)
        assert page.convert("L").crop((122, 66, 225, 113)).getextrema()[0] < 100
    with Image.open(images / "page_2.png") as page:
        assert page.height == 1000 and abs(page.width - 1000 * 612 / 792) < 1
        red, green, blue = page.convert("RGB").getextrema()
        assert red[0] == 255 and green[0] == blue[0] < 100


def _repeated_form(source: Path, *, checkbox: bool = False) -> None:
    pdf = Canvas(str(source), pagesize=(300, 200), invariant=True)
    for x in (20, 50):
        if checkbox:
            pdf.acroForm.checkbox(name="name", x=x, y=155)
        else:
            pdf.acroForm.textfield(name="name", x=x, y=155, width=200, height=25)
        pdf.showPage()
    pdf.save()
    writer = PdfWriter(clone_from=source)
    form = writer.root_object["/AcroForm"]
    widgets = form["/Fields"]
    parent = DictionaryObject({NameObject("/Kids"): widgets})
    ref = writer._add_object(parent)
    for widget in widgets:
        for key in ("/FT", "/T", "/Ff", "/V", "/DV"):
            if key in widget.get_object():
                parent[NameObject(key)] = widget.get_object().pop(key)
        widget.get_object()[NameObject("/Parent")] = ref
    form[NameObject("/Fields")] = ArrayObject([ref])
    writer.write(source)


@pytest.mark.parametrize("page", [1, 2])
def test_one_value_updates_both_widgets_of_a_shared_field(tmp_path: Path, page: int) -> None:
    source, output = tmp_path / "two.pdf", tmp_path / "filled.pdf"
    _repeated_form(source)
    fields = _extract(source)
    assert [(f["field_id"], f["page"], f["rect"][0]) for f in fields] == [
        ("name", 1, 20),
        ("name", 2, 50),
    ]
    result = _fill(source, output, [{**fields[page - 1], "value": "River"}])
    assert result.returncode == 0, result.stdout + result.stderr
    saved = PdfReader(output)
    assert saved.get_fields()["name"]["/V"] == "River"
    for index, sheet in enumerate(saved.pages):
        widget = sheet["/Annots"][0].get_object()
        assert b"River" in widget["/AP"]["/N"].get_data()
        assert ImageChops.difference(_render(source, index), _render(output, index)).getbbox()


def test_shared_checkbox_can_be_checked_and_cleared_from_either_page(tmp_path: Path) -> None:
    source, checked, cleared = (tmp_path / p for p in ("two.pdf", "checked.pdf", "cleared.pdf"))
    _repeated_form(source, checkbox=True)
    first, second = _extract(source)
    assert first["type"] == second["type"] == "checkbox"
    assert (first["page"], second["page"]) == (1, 2)
    for src, dst, field, state in (
        (source, checked, second, "checked_value"),
        (checked, cleared, first, "unchecked_value"),
    ):
        result = _fill(src, dst, [{**field, "value": field[state]}])
        assert result.returncode == 0, result.stdout + result.stderr
        saved = PdfReader(dst)
        assert saved.get_fields()["name"]["/V"] == field[state]
        for i, page in enumerate(saved.pages):
            assert page["/Annots"][0].get_object()["/AS"] == field[state]
            assert ImageChops.difference(_render(src, i), _render(dst, i)).getbbox()


def test_radio_options_keep_the_page_where_they_appear(tmp_path: Path) -> None:
    source, output = tmp_path / "radio.pdf", tmp_path / "selected.pdf"
    pdf = Canvas(str(source), pagesize=(300, 200))
    for value in ("North", "West"):
        pdf.acroForm.radio(name="where", value=value, selected=value == "North", x=45, y=100)
        pdf.showPage()
    pdf.save()
    fields = _extract(source)
    assert [(f["page"], f["radio_options"][0]["value"]) for f in fields] == [
        (1, "/North"),
        (2, "/West"),
    ]
    result = _fill(source, output, [{**fields[1], "value": "/West"}])
    assert result.returncode == 0, result.stdout + result.stderr
    saved = PdfReader(output)
    assert saved.get_fields()["where"]["/V"] == "/West"
    assert [p["/Annots"][0].get_object()["/AS"] for p in saved.pages] == ["/Off", "/West"]


def test_no_success_for_empty_or_conflicting_repeated_field_values(tmp_path: Path) -> None:
    source, output = tmp_path / "two.pdf", tmp_path / "filled.pdf"
    _repeated_form(source)
    empty = _fill(source, output, [])
    assert empty.returncode != 0 and not output.exists()
    assert "value" in (empty.stdout + empty.stderr).lower()
    first = {"field_id": "name", "page": 1, "value": "River"}
    conflict = _fill(source, output, [first, {**first, "page": 2, "value": "Lake"}])
    assert conflict.returncode != 0 and not output.exists()
    assert "conflict" in (conflict.stdout + conflict.stderr).lower()


def _write_answer(
    source: Path, output: Path, annotate: bool, value: str = "García"
) -> subprocess.CompletedProcess[str]:
    if annotate:
        return _annotate(source, output, value)
    return _fill(source, output, [{"field_id": "name", "page": 1, "value": value}])


@pytest.mark.parametrize("annotate", [False, True])
def test_refuse_unrenderable_text_instead_of_saving_question_marks(
    tmp_path: Path, annotate: bool
) -> None:
    source, output = tmp_path / "source.pdf", tmp_path / "filled.pdf"
    if annotate:
        pdf = PdfWriter()
        pdf.add_blank_page(width=300, height=200)
        pdf.write(source)
    else:
        _text_form(source)
    original = source.read_bytes()
    result = _write_answer(source, output, annotate, "李小明")
    assert result.returncode != 0 and not output.exists()
    assert "font" in result.stderr.lower() and "appearance" in result.stderr.lower()
    assert "Traceback" not in result.stderr and source.read_bytes() == original

    result = _write_answer(source, output, annotate, "García")
    assert result.returncode == 0, result.stdout + result.stderr
    widget = PdfReader(output).pages[0]["/Annots"][0].get_object()
    assert widget["/Contents" if annotate else "/V"] == "García"
    assert b"?" not in widget["/AP"]["/N"].get_data()


def test_numeric_form_answer_still_renders(tmp_path: Path) -> None:
    source, output = tmp_path / "amount.pdf", tmp_path / "filled.pdf"
    _text_form(source)
    result = _fill(source, output, [{"field_id": "name", "page": 1, "value": 42}])
    assert result.returncode == 0, result.stdout + result.stderr
    saved = PdfReader(output).pages[0]["/Annots"][0].get_object()
    assert saved["/V"] == "42" and b"42" in saved["/AP"]["/N"].get_data()


@pytest.mark.parametrize("shared", [False, True])
def test_read_only_field_is_identified_and_refused_by_name(tmp_path: Path, shared: bool) -> None:
    source, output = tmp_path / "locked.pdf", tmp_path / "filled.pdf"
    (_repeated_form if shared else _text_form)(source)
    writer = PdfWriter(clone_from=source)
    field = writer.root_object["/AcroForm"]["/Fields"][0].get_object()
    field[NameObject("/Ff")] = NumberObject(1)
    writer.write(source)
    original = source.read_bytes()

    result = _write_answer(source, output, False)
    assert result.returncode != 0 and not output.exists()
    message = result.stdout + result.stderr
    assert "read-only" in message.lower() and "name" in message
    assert source.read_bytes() == original
    assert [f["read_only"] for f in _extract(source)] == [True] * (2 if shared else 1)


@pytest.mark.parametrize("annotate", [False, True])
@pytest.mark.parametrize("password", ["", "open-test-file"])
def test_neither_writer_drops_encryption_even_when_the_input_opens_freely(
    tmp_path: Path, annotate: bool, password: str
) -> None:
    source, output = tmp_path / "protected.pdf", tmp_path / "filled.pdf"
    _text_form(source)
    writer = PdfWriter(clone_from=source)
    writer.encrypt(password, owner_password="test-owner", algorithm="AES-256")
    writer.write(source)
    original = source.read_bytes()
    assert PdfReader(source).is_encrypted

    result = _write_answer(source, output, annotate)
    assert result.returncode != 0 and not output.exists()
    assert "encrypted" in result.stderr.lower() and "Traceback" not in result.stderr
    assert source.read_bytes() == original


def _signature_form(source: Path, kind: str) -> None:
    _text_form(source)
    writer = PdfWriter(clone_from=source)
    form = writer.root_object["/AcroForm"]
    signature = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Sig"),
                NameObject("/ByteRange"): ArrayObject(map(NumberObject, [0, 10, 20, 30])),
                NameObject("/Contents"): ByteStringObject(b"test signature"),
            }
        )
    )
    field = DictionaryObject(
        {
            NameObject("/FT"): NameObject("/Sig"),
            NameObject("/T"): TextStringObject("Approval"),
        }
    )
    if kind == "approval":
        field[NameObject("/V")] = signature
    else:
        writer.root_object[NameObject("/Perms")] = DictionaryObject({NameObject(kind): signature})
    form[NameObject("/SigFlags")] = NumberObject(2)
    form["/Fields"].append(writer._add_object(field))
    if kind == "/UR3":
        template = DecodedStreamObject()
        template.set_data(b'<template xmlns="http://www.xfa.org/schema/xfa-template/3.3/"/>')
        form[NameObject("/XFA")] = ArrayObject(
            [TextStringObject("template"), writer._add_object(template)]
        )
    writer.write(source)


@pytest.mark.parametrize("annotate", [False, True])
@pytest.mark.parametrize("kind", ["approval", "/DocMDP"])
def test_neither_writer_invalidates_a_signature(tmp_path: Path, annotate: bool, kind: str) -> None:
    source, output = tmp_path / "signed.pdf", tmp_path / "filled.pdf"
    _signature_form(source, kind)
    original = source.read_bytes()
    result = _write_answer(source, output, annotate)
    assert result.returncode != 0 and not output.exists()
    assert "signed" in result.stderr.lower() and "Traceback" not in result.stderr
    assert source.read_bytes() == original


@pytest.mark.parametrize("annotate", [False, True])
def test_empty_signature_box_and_reader_usage_rights_still_allow_filling(
    tmp_path: Path, annotate: bool
) -> None:
    source, output = tmp_path / "unsigned.pdf", tmp_path / "filled.pdf"
    _signature_form(source, "/UR3")
    original = source.read_bytes()
    result = _write_answer(source, output, annotate, "River")
    assert result.returncode == 0, result.stdout + result.stderr
    assert source.read_bytes() == original
    assert output.read_bytes().startswith(original)  # /UR3 authenticates the original byte ranges.
    saved = PdfReader(output)
    assert "/UR3" in saved.root_object["/Perms"]
    assert (
        saved.root_object["/AcroForm"]["/XFA"][1].get_object().get_data().startswith(b"<template")
    )
    if annotate:
        assert saved.pages[0]["/Annots"][-1].get_object()["/Contents"] == "River"
    else:
        assert saved.get_fields()["name"]["/V"] == "River"
