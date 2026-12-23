"""A visible PDF form control must not prompt the user to delete the page."""

from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject, RectangleObject
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools._check_document import build_check_document_tools


def _checks(path: Path) -> list[int]:
    before = path.read_bytes()
    (check,) = build_check_document_tools(path.parent, state_dir=path.parent / "state")
    result = check(path=path.name)
    assert path.read_bytes() == before and result["checked"] == ["layout"]
    assert not result["not_checked"]
    assert all(f["problem"] == "the page is empty" for f in result["findings"])
    return [f["where"]["page"] for f in result["findings"]]


def _form(path: Path) -> None:
    canvas = Canvas(str(path), pagesize=(400, 500), invariant=1)
    canvas.acroForm.textfield(
        name="dispatch_approval",
        x=35,
        y=235,
        width=330,
        height=36,
        value="Dispatch approved: Bay A",
        forceBorder=False,
    )
    canvas.showPage()
    canvas.showPage()
    canvas.drawString(35, 250, "Dispatch approved: Bay B")
    canvas.showPage()
    canvas.save()


@pytest.mark.parametrize(
    "flags,rect,crop,rotate,seen",
    [
        (4, (35, 235, 365, 271), None, 0, True),
        (4, (35, 235, 365, 271), None, 90, True),
        (4, (-10, 235, 20, 271), None, 0, True),
        (4, (35, 235, 365, 271), (300, 240, 400, 400), 270, True),
        (4, (35, 235, 365, 271), (375, 0, 400, 500), 0, False),
        (4, (410, 235, 760, 271), None, 0, False),
        (4, (35, 235, 35, 271), None, 0, False),
        (4 | 1, (35, 235, 365, 271), None, 0, False),
        (4 | 2, (35, 235, 365, 271), None, 0, False),
        (4 | 32, (35, 235, 365, 271), None, 0, False),
    ],
)
def test_only_visible_widgets_protect_pages_from_a_blank_finding(
    tmp_path: Path,
    flags: int,
    rect: tuple[int, ...],
    crop: tuple[int, ...] | None,
    rotate: int,
    seen: bool,
) -> None:
    original, source = tmp_path / "template.pdf", tmp_path / "dispatch.pdf"
    _form(original)
    writer = PdfWriter(clone_from=str(original))
    page = writer.pages[0]
    widget = page.annotations[0].get_object()
    widget[NameObject("/F")] = NumberObject(flags)
    widget[NameObject("/Rect")] = RectangleObject(rect)
    if crop is not None:
        page.cropbox = RectangleObject(crop)
    page.rotate(rotate)
    writer.write(source)
    assert PdfReader(source).get_fields()["dispatch_approval"]["/V"] == "Dispatch approved: Bay A"
    assert _checks(source) == ([2] if seen else [1, 2])


def test_a_transparent_link_is_not_form_content(tmp_path: Path) -> None:
    path = tmp_path / "link.pdf"
    canvas = Canvas(str(path), pagesize=(400, 500), invariant=1)
    canvas.linkURL("https://example.org", (35, 235, 365, 271), thickness=0)
    canvas.showPage()
    canvas.save()
    assert _checks(path) == [1]
