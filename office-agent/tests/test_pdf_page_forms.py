"""Keep a fillable first page and check its render during the same turn."""

import json
import shutil
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, StreamObject
from reportlab.pdfgen.canvas import Canvas

from coscribe.conversation.page_tools import build_page_tools
from coscribe.runtime import current_agent
from coscribe.tools import WorkspaceScope, render_pdf_page
from coscribe.tools.exec import build_node_script_tools, build_script_tools, node_scripts
from coscribe.tools.office.document_tools import build_document_tools

from .web.helpers import _stub_script_env


def _form(source: Path) -> None:
    sheet = Canvas(str(source))
    for page in (1, 2):
        sheet.drawString(72, 745, f"Page {page}: https://example.org/form")
        sheet.linkURL("https://example.org/form", (72, 745, 245, 756))
        for index in range(2):
            name = f"{page}_{index}"
            sheet.acroForm.textfield(name=f"Name{name}", x=72, y=680 - 40 * index)
            sheet.acroForm.checkbox(name=f"Box{name}", x=270, y=680 - 40 * index)
        sheet.showPage()
    sheet.save()


def test_keep_first_page_retains_working_fields_and_annotations(tmp_path: Path) -> None:
    source = tmp_path / "form.pdf"
    _form(source)
    original = source.read_bytes()
    tools = {tool.__name__: tool for tool in build_document_tools(tmp_path)}
    result = tools["EditPdf"](source.name, [{"op": "keep", "pages": "1"}], "demo.pdf")
    assert result["pages"] == 1
    assert source.read_bytes() == original
    saved = PdfReader(tmp_path / "demo.pdf")
    assert len(saved.pages) == 1
    assert b"Box2" not in (tmp_path / "demo.pdf").read_bytes()
    page = saved.pages[0]
    assert page.get_contents().get_data() == PdfReader(source).pages[0].get_contents().get_data()
    widgets = [a.get_object() for a in page["/Annots"] if a.get_object()["/Subtype"] == "/Widget"]
    links = [a.get_object() for a in page["/Annots"] if a.get_object()["/Subtype"] == "/Link"]
    assert links[0]["/A"]["/URI"] == "https://example.org/form"
    values = {"Name1_0": "Lee", "Name1_1": "Chen", "Box1_0": "/Yes", "Box1_1": "/Yes"}
    assert set(saved.get_fields() or {}) == {w["/T"] for w in widgets} == set(values)
    assert all(w["/V"] in ("", "/Off") and w.get("/P") == page.indirect_reference for w in widgets)
    copy = PdfWriter(clone_from=saved)
    copy.update_page_form_field_values(copy.pages[0], values, auto_regenerate=False)
    copy.write(tmp_path / "filled.pdf")
    filled = PdfReader(tmp_path / "filled.pdf")
    assert {k: v["/V"] for k, v in (filled.get_fields() or {}).items()} == values
    for ref in filled.pages[0]["/Annots"]:
        field = ref.get_object()
        if field.get("/FT") == "/Btn":
            assert field["/AS"] == "/Yes" and field["/AP"]["/N"]["/Yes"].get_data()


@pytest.mark.parametrize("discarded", ["named", "direct"])
def test_keep_drops_references_to_discarded_form_data(tmp_path: Path, discarded: str) -> None:
    from pypdf.annotations import Link
    from pypdf.generic import TextStringObject

    source = tmp_path / "form.pdf"
    _form(source)
    writer = PdfWriter(clone_from=source)
    writer.update_page_form_field_values(
        writer.pages[1], {"Name2_0": "PrivateSecondPage"}, auto_regenerate=False
    )
    writer.add_named_destination("First", 0)
    writer.add_annotation(0, Link(rect=(10, 10, 50, 30), target_page_index=0))
    link = writer.add_annotation(0, Link(rect=(10, 40, 50, 60), target_page_index=1))
    if discarded == "named":
        writer.add_named_destination("Second", 1)
        link[NameObject("/Dest")] = TextStringObject("Second")
    writer.write(source)
    original = source.read_bytes()
    assert b"PrivateSecondPage" in original
    tools = {tool.__name__: tool for tool in build_document_tools(tmp_path)}
    tools["EditPdf"](source.name, [{"op": "keep", "pages": "1"}], "demo.pdf")
    output = tmp_path / "demo.pdf"
    assert b"PrivateSecondPage" not in output.read_bytes()
    assert source.read_bytes() == original
    saved = PdfReader(output)
    page = saved.pages[0]
    assert set(saved.named_destinations) == {"First"}
    assert saved.named_destinations["First"].raw_get("/Page") == page.indirect_reference
    links = [a.get_object() for a in page["/Annots"] if a.get_object()["/Subtype"] == "/Link"]
    web, local = links
    assert web["/A"]["/URI"] == "https://example.org/form"
    assert local["/Dest"][0] == page.indirect_reference
    copy = PdfWriter(clone_from=saved)
    copy.update_page_form_field_values(copy.pages[0], {"Name1_0": "Lee"}, auto_regenerate=False)
    copy.write(tmp_path / "filled.pdf")
    assert PdfReader(tmp_path / "filled.pdf").get_form_text_fields()["Name1_0"] == "Lee"


def test_keep_requires_a_copy_and_refuses_xfa_and_stale_selection(tmp_path: Path) -> None:
    source = tmp_path / "form.pdf"
    _form(source)
    original = source.read_bytes()
    tools = {tool.__name__: tool for tool in build_document_tools(tmp_path)}
    keep = [{"op": "keep", "pages": "1"}]
    with pytest.raises(ValueError, match="save_as"):
        tools["EditPdf"](source.name, keep, source.name)
    assert source.read_bytes() == original
    tools["ReadPdf"](source.name)
    writer = PdfWriter(clone_from=source)
    writer.root_object["/AcroForm"][NameObject("/XFA")] = StreamObject()
    writer.write(source)
    changed = source.read_bytes()
    with pytest.raises(ValueError, match="changed since"):
        tools["EditPdf"](source.name, keep, "demo.pdf")
    tools["ReadPdf"](source.name)
    with pytest.raises(ValueError, match="XFA"):
        tools["EditPdf"](source.name, keep, "demo.pdf")
    assert source.read_bytes() == changed
    assert not (tmp_path / "demo.pdf").exists()


@pytest.mark.parametrize(
    "runner",
    [
        "RunPython",
        pytest.param(
            "RunNode", marks=pytest.mark.skipif(not shutil.which("node"), reason="no Node")
        ),
    ],
)
def test_view_image_opens_only_this_turn_scratch_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runner: str
) -> None:
    _stub_script_env(monkeypatch)
    monkeypatch.setattr(node_scripts, "ensure_node_env", lambda state: state)
    root, state = tmp_path / "workspace", tmp_path / "state"
    scope = WorkspaceScope(root)
    _form(root / "form.pdf")
    (root / "render.png").write_bytes(render_pdf_page(root / "form.pdf", 1, 120))
    tools = [
        *build_script_tools(root, state),
        *build_node_script_tools(root, state),
        *build_page_tools(lambda: scope, state),
    ]
    by_name = {tool.__name__: tool for tool in tools}
    script = (
        "import tempfile, pathlib, shutil\n"
        "p = pathlib.Path(tempfile.gettempdir()) / 'src-1.png'\n"
        "shutil.copyfile('render.png', p)\nprint(p)"
        if runner == "RunPython"
        else "const p = require('path').join(process.env.TMPDIR, 'src-1.png');"
        "require('fs').copyFileSync('render.png', p); console.log(p)"
    )
    with WorkspaceScope.track_extra_folders([]):
        result = by_name[runner](script, "Save a scratch render")
        assert result["exit_code"] == 0, result
        image = result["stdout"].strip()
        note, picture = by_name["ViewImage"](image)
        assert json.loads(note["text"])["size"].startswith("120x")
        assert picture["type"] == "image_url"
        with pytest.raises(PermissionError):
            scope.resolve(image)
        with pytest.raises(PermissionError):
            scope.resolve(image, image=True, write=True)
        other = current_agent.set("another-reader")
        try:
            with pytest.raises(PermissionError):
                by_name["ViewImage"](image)
        finally:
            current_agent.reset(other)
        with WorkspaceScope.track_extra_folders([]), pytest.raises(PermissionError):
            by_name["ViewImage"](image)
    assert not Path(image).parent.exists()
