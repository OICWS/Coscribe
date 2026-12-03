import importlib.util
import re
from pathlib import Path

import pytest

from coscribe import tool_titles
from coscribe.tool_titles import (
    TOOL_TITLES,
    current_tool_name,
    former_tool_names,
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
    assert generator.OUTPUT.read_text(encoding="utf-8") == generator.render(), (
        f"{generator.OUTPUT.name} is out of date; run `{generator.REGENERATE}` from office-agent/"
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
    assert tool_title("read_xlsx") == "ReadSpreadsheet"
    assert tool_title("gmail_search_messages") == "Gmail search messages"
    assert tool_title("edit_xlsx_cells") == "Edit Excel cells"
    assert tool_title("") == ""


def test_an_old_id_stands_for_the_tool_it_was_renamed_to(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(tool_titles.RENAMED, "read_sheet", "read_xlsx")
    monkeypatch.setitem(tool_titles.RENAMED, "sheet_reader", "read_sheet")
    monkeypatch.setitem(tool_titles.RENAMED, "loop_a", "loop_b")
    monkeypatch.setitem(tool_titles.RENAMED, "loop_b", "loop_a")

    assert current_tool_name("sheet_reader") == "read_xlsx", "a renamed id follows every rename"
    assert current_tool_name("read_xlsx") == "read_xlsx"
    assert current_tool_name("gmail_search") == "gmail_search"
    assert current_tool_name("loop_a") in {"loop_a", "loop_b"}, "a mistaken cycle ends"
    assert sorted(former_tool_names("read_xlsx")) == ["read_sheet", "sheet_reader"]
    assert former_tool_names("read_docx") == []
    assert tool_title("sheet_reader") == "ReadSpreadsheet"


def test_the_ui_titles_carry_old_ids_too(monkeypatch: pytest.MonkeyPatch) -> None:
    generator = _generator()
    monkeypatch.setitem(tool_titles.RENAMED, "read_sheet", "read_xlsx")
    assert '"read_sheet": "ReadSpreadsheet"' in generator.render()
