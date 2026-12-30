"""A SmartArt data part must belong to one shape before a scoped edit can change it."""

from copy import deepcopy
from pathlib import Path

import pytest
from coscribe_pptx.verification import VerificationError
from pptx import Presentation

from coscribe.tools.office.pptx.template_slides import duplicate_slide_part
from tests.pptx_fixtures import write_smartart_fixture

from .helpers import _tools_by_name


@pytest.mark.parametrize("across_slides", [True, False])
def test_editing_one_shared_smartart_refuses_before_saving(
    tmp_path: Path, across_slides: bool
) -> None:
    path = tmp_path / "process.pptx"
    write_smartart_fixture(path)
    prs = Presentation(str(path))
    slide = prs.slides[0]
    if across_slides:
        prs.slides._sldIdLst.add_sldId(duplicate_slide_part(prs, slide))
    else:
        frame = deepcopy(slide.shapes[0].element)
        frame.xpath(".//p:cNvPr")[0].set("id", "100")
        slide.shapes._spTree.append(frame)
    prs.save(str(path))
    original = path.read_bytes()
    tools = _tools_by_name(tmp_path)
    page, shape = (2, 0) if across_slides else (1, 1)
    for index, obj in ((1, 0), (page, shape)):
        info = tools["ListShapes"](path=path.name, slide=index)["shapes"][obj]
        assert info["smartart_text"] == ["Plan", "Build phase", "Ship"]
    with pytest.raises(VerificationError, match="shared SmartArt"):
        tools["EditSlideXml"](
            path=path.name,
            slide=page,
            shape_index=shape,
            xpath=".//dgm:t[.//a:t='Plan']//a:t",
            new_text="Copy only",
        )
    assert path.read_bytes() == original
