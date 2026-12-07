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
    settings = {"items": [{"label": " Revenue ", "value": 1200, "change": 8.5, "extra": "x"}]}
    assert tool(kind="metrics", title=" Q3 ", settings=settings) == {
        "version": 1,
        "kind": "metrics",
        "title": "Q3",
        "settings": {"items": [{"label": "Revenue", "value": 1200, "change": 8.5, "better": "up"}]},
    }


def test_each_kind_returns_only_the_fields_it_draws():
    tool = _visual_tool()
    comparison = tool(
        kind="comparison",
        title="Plans",
        settings={
            "options": ["A", "B"],
            "rows": [{"label": "Cost", "values": ["10", 8], "best": 1}],
            "recommended": 1,
        },
    )["settings"]
    assert comparison == {
        "options": ["A", "B"],
        "rows": [{"label": "Cost", "values": ["10", "8"], "best": 1}],
        "recommended": 1,
    }
    findings = tool(
        kind="findings",
        title="Check",
        settings={"path": "q3.xlsx", "items": [{"title": "Total off", "location": "C12"}]},
    )["settings"]
    assert findings == {
        "items": [{"severity": "info", "title": "Total off", "location": "C12"}],
        "path": "q3.xlsx",
    }
    diagram = tool(
        kind="diagram",
        title="Flow",
        settings={
            "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
            "edges": [{"from": "a", "to": "b"}],
        },
    )["settings"]
    assert diagram["edges"] == [{"from": "a", "to": "b"}]
    board = tool(
        kind="board", title="Topics", settings={"groups": [{"label": "G", "items": ["x"]}]}
    )
    assert board["settings"] == {"groups": [{"label": "G", "items": [{"label": "x"}]}]}
    steps = tool(
        kind="timeline", title="Plan", settings={"items": [{"label": "Kickoff", "time": "May"}]}
    )
    assert steps["settings"] == {"items": [{"label": "Kickoff", "time": "May"}]}


@pytest.mark.parametrize(
    ("kind", "settings", "message"),
    [
        ("chart", {"body": "a" * 24_001}, "24 KB"),
        ("chart", {"value": float("inf")}, "finite JSON"),
        ("metrics", {"items": []}, "items must be a list of 1 to 8"),
        (
            "comparison",
            {"options": ["A", "B"], "rows": [{"label": "x", "values": ["1"]}]},
            r"rows\[0\].values must be a list of 2 to 2",
        ),
        (
            "comparison",
            {
                "options": ["A", "B"],
                "rows": [{"label": "x", "values": ["1", "2"]}],
                "recommended": 2,
            },
            "recommended must be a zero-based index",
        ),
        ("findings", {"items": [{"title": "x", "severity": "urgent"}]}, "severity must be one of"),
        (
            "chart",
            {"style": "pie", "labels": ["a", "b"], "series": [{"name": "s", "values": [1, -1]}]},
            "non-negative",
        ),
        (
            "chart",
            {
                "style": "pie",
                "labels": list("abcdefghi"),
                "series": [{"name": "s", "values": [1] * 9}],
            },
            "1 to 8",
        ),
        ("chart", {"labels": ["a"], "series": [{"name": "s", "values": [1]}]}, "2 to 24"),
        ("chart", {"style": "area", "labels": ["a", "b"]}, "style must be"),
        (
            "diagram",
            {"nodes": [{"id": "a", "label": "A"}], "edges": [{"from": "a", "to": "z"}]},
            "join two different node ids",
        ),
        (
            "diagram",
            {"nodes": [{"id": "a", "label": "A"}, {"id": "a", "label": "B"}]},
            "appears twice",
        ),
        ("steps", {"items": [{"label": ""}]}, r"items\[0\].label needs 1 to 160"),
        ("receptive_field", {}, "Unknown visual kind"),
    ],
)
def test_a_visual_the_app_cannot_draw_comes_back_as_an_error(kind, settings, message):
    with pytest.raises(ValueError, match=message):
        _visual_tool()(kind=kind, title="Data", settings=settings)
