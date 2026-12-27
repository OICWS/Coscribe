"""An extracted theme's chosen East Asian faces survive filling its slides."""

from io import BytesIO
from pathlib import Path

import pytest
from coscribe_pptx.theme import apply_cjk_font_fix
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn

from coscribe.tools.presentations import build_presentation_tools


def _source(heading: str, body: str) -> bytes:
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[1])
    theme = deck.slide_masters[0].part.part_related_by(RT.THEME)
    root = etree.fromstring(theme.blob)
    for role, face in (("majorFont", heading), ("minorFont", body)):
        ea = root.find(f".//{qn('a:fontScheme')}/{qn(f'a:{role}')}/{qn('a:ea')}")
        assert ea is not None
        ea.set("typeface", face)
    theme._blob = etree.tostring(root)  # noqa: SLF001
    buffer = BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


def _scheme(deck: bytes) -> bytes:
    theme = Presentation(BytesIO(deck)).slide_masters[0].part.part_related_by(RT.THEME)
    scheme = etree.fromstring(theme.blob).find(f".//{qn('a:fontScheme')}")
    assert scheme is not None
    return etree.tostring(scheme, method="c14n")


@pytest.mark.parametrize(
    ("heading", "body"),
    [
        ("Source Han Serif JP", "Source Han Sans KR"),
        ("", "Source Han Sans CN"),
        ("Source Han Serif TW", ""),
        ("", ""),
    ],
)
def test_only_missing_east_asian_faces_are_filled(heading: str, body: str) -> None:
    deck = Presentation(BytesIO(_source(heading, body)))
    apply_cjk_font_fix(deck)
    result = BytesIO()
    deck.save(result)

    expected = _source(heading or "Microsoft YaHei", body or "Microsoft YaHei")
    assert _scheme(result.getvalue()) == _scheme(expected)


def test_fill_uses_the_extracted_theme(tmp_path: Path) -> None:
    original = _source("Source Han Serif JP", "")
    (tmp_path / "source.pptx").write_bytes(original)
    library = tmp_path / "templates"
    tools = {
        t.__name__: t for t in build_presentation_tools(tmp_path, custom_templates_dir=library)
    }
    tools["ExtractTemplate"](
        source_path="source.pptx", template_id="port", name="Port", description="Port handover"
    )
    tools["FillTemplate"](
        path="delivery.pptx", template_id="port", content="# 港区交付\n- 検査完了"
    )

    delivered = (tmp_path / "delivery.pptx").read_bytes()
    assert _scheme(delivered) == _scheme(_source("Source Han Serif JP", "Microsoft YaHei"))
    assert Presentation(BytesIO(delivered)).slides[0].shapes.title.text == "港区交付"
    assert (tmp_path / "source.pptx").read_bytes() == original
    assert (library / "port" / "template.pptx").read_bytes() == original
