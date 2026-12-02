import importlib.util
import re
from pathlib import Path

from coscribe.tool_titles import TOOL_TITLES, tool_title

_PROPER = r"Word|PowerPoint|Excel|PDF|XML|Python|Node|Code"
_SCRIPT = Path(__file__).parents[1] / "scripts" / "gen_tool_titles_ts.py"


def _generator():
    spec = importlib.util.spec_from_file_location("gen_tool_titles_ts", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_checked_in_ui_titles_match_the_table() -> None:
    generator = _generator()
    assert generator.OUTPUT.read_text(encoding="utf-8") == generator.render(), (
        f"{generator.OUTPUT.name} is out of date; run `{generator.REGENERATE}` from office-agent/"
    )


def test_a_title_is_a_short_phrase_in_sentence_case() -> None:
    for name, title in TOOL_TITLES.items():
        assert title == title.strip() and title[0].isupper(), name
        assert not title.endswith("."), name
        assert len(title.split()) <= 5, name
        assert "_" not in title, name
        # Only proper nouns and file kinds keep a capital after the first word.
        for word in title.split()[1:]:
            assert word.islower() or re.fullmatch(_PROPER, word), f"{name}: {title}"


def test_an_unknown_tool_is_spelled_out_from_its_id() -> None:
    assert tool_title("read_xlsx") == "Read spreadsheet"
    assert tool_title("gmail_search_messages") == "Gmail search messages"
    assert tool_title("edit_xlsx_cells") == "Edit Excel cells"
    assert tool_title("") == ""
