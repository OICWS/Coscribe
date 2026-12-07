import importlib.util
import re
from pathlib import Path

import pytest

from coscribe import tool_titles
from coscribe.tool_titles import (
    TOOL_TITLES,
    current_tool_name,
    former_tool_names,
    is_browser_tool,
    original_tool_id,
    tool_title,
)

_SCRIPT = Path(__file__).parents[1] / "scripts" / "gen_tool_titles.py"


def _generator():
    spec = importlib.util.spec_from_file_location("gen_tool_titles", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_checked_in_ui_titles_match_the_table() -> None:
    generator = _generator()
    for output, text in ((generator.OUTPUT, generator.render()),
                         (generator.ORIGINS, generator.render_origins())):  # fmt: skip
        assert output.read_text(encoding="utf-8") == text, (
            f"{output.name} is out of date; run `{generator.REGENERATE}` from office-agent/"
        )


def test_a_title_is_one_pascal_case_word() -> None:
    for name, title in TOOL_TITLES.items():
        assert re.fullmatch(r"(?:[A-Z][a-z0-9]*)+", title), f"{name}: {title}"
        assert len(re.findall(r"[A-Z]", title)) <= 4, f"{name}: {title}"


def test_two_tools_share_a_title_only_where_they_do_the_same() -> None:
    by_title: dict[str, list[str]] = {}
    for name, title in TOOL_TITLES.items():
        by_title.setdefault(title, []).append(name)
    assert {t: n for t, n in by_title.items() if len(n) > 1} == {}


def test_an_unknown_tool_is_spelled_out_from_its_id() -> None:
    assert tool_title("read_xlsx") == "Read"
    assert tool_title("gmail_search_messages") == "Gmail search messages"
    assert tool_title("edit_xlsx_cells") == "Edit Excel cells"
    assert tool_title("") == ""


def test_an_old_id_stands_for_the_tool_it_was_renamed_to(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(tool_titles.TOOL_TITLES, "make_report", "MakeReport")
    monkeypatch.setitem(tool_titles.RENAMED, "read_sheet", "make_report")
    monkeypatch.setitem(tool_titles.RENAMED, "sheet_reader", "read_sheet")
    monkeypatch.setitem(tool_titles.RENAMED, "loop_a", "loop_b")
    monkeypatch.setitem(tool_titles.RENAMED, "loop_b", "loop_a")

    assert current_tool_name("sheet_reader") == "make_report", "follows every rename"
    assert current_tool_name("make_report") == "make_report"
    assert current_tool_name("gmail_search") == "gmail_search"
    assert current_tool_name("loop_a") in {"loop_a", "loop_b"}, "a mistaken cycle ends"
    assert sorted(former_tool_names("make_report")) == ["read_sheet", "sheet_reader"]
    assert former_tool_names("gmail_search") == []
    assert tool_title("sheet_reader") == "MakeReport"


def test_the_ui_titles_carry_old_ids_too(monkeypatch: pytest.MonkeyPatch) -> None:
    generator = _generator()
    monkeypatch.setitem(tool_titles.RENAMED, "read_sheet", "read_xlsx")
    assert '"read_sheet": "Read"' in generator.render()


def test_a_tool_keeps_the_snake_case_id_its_kind_is_read_from(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(tool_titles.RENAMED, "draw_xlsx_chart", "DrawChart")
    monkeypatch.setitem(tool_titles.RENAMED, "DrawGraph", "DrawChart")

    assert original_tool_id("DrawChart") == "draw_xlsx_chart"
    assert original_tool_id("DrawGraph") == "draw_xlsx_chart", "an id between renames finds it too"
    assert original_tool_id("draw_xlsx_chart") == "draw_xlsx_chart"
    assert original_tool_id("Grep") == "search_files"
    assert original_tool_id("ReadSpreadsheet") == "read_file", "a folded tool reads as its host"
    assert original_tool_id("gmail_search") == "gmail_search"
    assert '"DrawChart": "draw_xlsx_chart"' in _generator().render_origins()


def test_the_evidence_log_reads_a_renamed_tool_by_its_original_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from coscribe.runtime_lg.subagents import _is_evidence

    monkeypatch.setitem(tool_titles.RENAMED, "run_python_script", "RunPython")
    monkeypatch.setitem(tool_titles.RENAMED, "read_web_page", "WebFetch")

    assert _is_evidence("RunPython") and _is_evidence("WebFetch") and _is_evidence("Glob")
    assert not _is_evidence("Write")


def test_a_browser_tool_is_known_by_its_new_id_and_its_old_one() -> None:
    assert is_browser_tool("Click") and is_browser_tool("browser_click")
    assert is_browser_tool("ReadPage") and is_browser_tool("RunPageScript")
    assert not is_browser_tool("Read") and not is_browser_tool("read_web_page")
