"""Both read-only and local clients can verify a chart target in a saved deck."""

import json
from pathlib import Path

import pytest
from coscribe_mcp.server import create_server
from mcp.shared.memory import create_connected_server_and_client_session
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches


@pytest.mark.anyio
async def test_check_deck_binds_the_supplied_chart_target(tmp_path: Path) -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["East", "West"]
    data.add_series("Revenue", (135, 80))
    slide.shapes.add_chart(XL_CHART_TYPE.LINE, 0, 0, Inches(8), Inches(5), data)
    path = tmp_path / "input.pptx"
    deck.save(path)
    original = path.read_bytes()
    target = {
        "slide": 1,
        "shape": 2,
        "chart": "ppt/charts/chart1.xml",
        "workbook": "ppt/embeddings/Microsoft_Excel_Sheet1.xlsx",
        "series": 1,
        "role": "val",
        "formula": "Sheet1!$B$2:$B$3",
        "values": [135, 80],
    }
    async with create_connected_server_and_client_session(create_server(tmp_path)) as session:
        for wanted, status in [
            ([], "not supplied"),
            ([target], "matched"),
            ([target | {"values": [125, 80]}], "failed"),
        ]:
            args = {"path": path.name}
            if wanted:
                args["expected_charts"] = json.dumps(wanted)
            result = await session.call_tool("check_deck", args)
            assert not result.isError and result.structuredContent
            report = result.structuredContent
            assert report["ok"] is (status != "failed")
            assert report["charts"][0]["target"] == status
    assert path.read_bytes() == original
