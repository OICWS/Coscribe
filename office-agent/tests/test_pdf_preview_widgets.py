"""Saved field appearances are part of a static PDF preview, not interactive form actions."""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pypdfium2.raw as pdfium_c
import pytest
from PIL import Image, ImageChops
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools._pdfium import init_static_forms
from coscribe.tools._thumbnail import render_single_page_preview
from coscribe.tools.pdf_pages import render_pdf_page


def _dispatch(path: Path, value: str) -> None:
    doc = Canvas(str(path), pagesize=(400, 500), invariant=True)
    doc.acroForm.textfield(name="destination", x=35, y=235, width=330, height=36, value=value)
    doc.showPage()
    doc.showPage()  # A genuinely blank page.
    doc.drawString(35, 250, "Normal page content")
    doc.showPage()
    doc.save()


@pytest.mark.parametrize("route", ["attachment", "thumbnail"])
def test_preview_shows_the_saved_value_not_just_the_widget_border(
    tmp_path: Path, route: str
) -> None:
    def draw(path: Path, page: int) -> Image.Image:
        if route == "attachment":
            return Image.open(BytesIO(render_pdf_page(path, page, 400))).convert("RGB")
        name, reason = render_single_page_preview(path, tmp_path, page)
        assert reason is None and name
        return Image.open(tmp_path / "previews" / name).convert("RGB")

    a, b = tmp_path / "dispatch-a.pdf", tmp_path / "dispatch-b.pdf"
    _dispatch(a, "Dispatch approved: Bay A")
    _dispatch(b, "Dispatch approved: Bay B")
    originals = [path.read_bytes() for path in (a, b)]
    first, second = draw(a, 1), draw(b, 1)
    difference = ImageChops.difference(first, second).getbbox()
    assert difference  # Without the form layer both are white; borders alone cannot pass.
    left, top, right, bottom = difference
    scale = first.width / 400
    assert 35 * scale < left < right < 365 * scale
    assert 229 * scale < top < bottom < 265 * scale
    blank, body = draw(a, 2), draw(a, 3)
    assert blank.getextrema() == ((255, 255),) * 3
    assert ImageChops.difference(blank, body).getbbox()
    assert [path.read_bytes() for path in (a, b)] == originals


@pytest.mark.parametrize(
    "kind", [pdfium_c.FORMTYPE_NONE, pdfium_c.FORMTYPE_XFA_FULL, pdfium_c.FORMTYPE_XFA_FOREGROUND]
)
def test_non_acroforms_do_not_start_a_form_environment(kind: int) -> None:
    document = Mock()
    document.get_formtype.return_value = kind
    init_static_forms(document)
    document.init_forms.assert_not_called()


def test_static_acroforms_have_no_script_platform_or_uri_callbacks() -> None:
    document = Mock()
    document.get_formtype.return_value = pdfium_c.FORMTYPE_ACRO_FORM
    init_static_forms(document)
    config = document.init_forms.call_args.kwargs["config"]
    assert config.xfa_disabled and not config.m_pJsPlatform and not config.FFI_DoURIAction
