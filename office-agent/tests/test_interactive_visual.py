import pytest

from coscribe.runtime import get_tool_metadata
from coscribe.tools import build_interaction_tools


def _visual_tool():
    tools = {tool.__name__: tool for tool in build_interaction_tools()}
    return tools["ShowInteractiveVisual"]


def test_interactive_visual_has_a_versioned_read_only_result():
    tool = _visual_tool()
    metadata = get_tool_metadata(tool)
    assert metadata.risk_category == "READ"
    assert not metadata.requires_approval
    assert tool(kind="receptive_field", title=" Canvas ", settings={"kernel": 5, "layers": 2}) == {
        "version": 1,
        "kind": "receptive_field",
        "title": "Canvas",
        "settings": {"kernel": 5, "layers": 2},
    }


@pytest.mark.parametrize(
    ("settings", "message"),
    [({"body": "a" * 24_001}, "24 KB"), ({"value": float("inf")}, "finite JSON")],
)
def test_interactive_visual_rejects_unbounded_or_invalid_data(settings, message):
    with pytest.raises(ValueError, match=message):
        _visual_tool()(kind="chart", title="Data", settings=settings)
