"""`ToolSearch` finds a hidden tool from the words a model would ask with.

The queries run against the real catalog: every tool a conversation registers that is not bound
to the model. A tool that cannot be found does not exist for the model, which then tells the
person the thing cannot be done. The first list was written before the word table
(`runtime_lg/search_words.py`), the second after it and without looking at it; the misses of
both are kept at the end so the number is not flattered.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from coscribe.coordinator import CORE_TOOL_NAMES
from coscribe.runtime_lg import build_search_tools_tool, tool_name
from coscribe.runtime_lg.search_words import query_words, tokenize
from coscribe.runtime_lg.tool_deferral import _build_entry, _ranked

from .test_prompt_cache import _RecordingModel, _session

_FOUND = [
    ("excel formula", "WriteCells"),
    ("spreadsheet", "WriteCells"),
    ("create excel workbook", "WriteCells"),
    ("edit excel cell", "EditSpreadsheet"),
    ("recalculate formulas", "RecalculateSpreadsheet"),
    ("create word document", "WriteDocument"),
    ("word report", "WriteDocument"),
    ("track changes", "AcceptTrackedChanges"),
    ("word comment", "EditDocumentReview"),
    ("find and replace in word", "ReplaceDocumentText"),
    ("insert picture into document", "AddDocumentImage"),
    ("embed ppt in word document", "EmbedDocumentFile"),
    ("attach file to word document", "EmbedDocumentFile"),
    ("create presentation", "WritePresentation"),
    ("make slides", "WritePresentation"),
    ("make a chart", "AddDocumentChart"),
    ("make a chart", "AddSlideChart"),
    ("powerpoint", "WritePresentation"),
    ("slide deck", "WritePresentation"),
    ("speaker notes", "SetSpeakerNotes"),
    ("slide chart", "AddSlideChart"),
    ("delete slide", "DeleteSlide"),
    ("slide preview image", "PreviewSlides"),
    ("use template", "FillTemplate"),
    ("create pdf", "WritePdf"),
    ("convert to pdf", "ConvertFile"),
    ("export pdf", "ConvertFile"),
    ("javascript", "RunNode"),
    ("shell command", "RunCommandInBackground"),
    ("delete file", "DeleteFile"),
    ("rename file", "MoveFile"),
    ("remove file", "DeleteFile"),
    ("schedule", "CreateScheduledTask"),
    ("recurring task every morning", "CreateScheduledTask"),
    ("reminder", "WaitUntil"),
    ("wait until tomorrow", "WaitUntil"),
    ("sub-agent", "Agent"),
    ("delegate research", "Agent"),
    ("parallel workers", "Agent"),
    ("save preference", "Remember"),
    ("memory", "Remember"),
    ("download image", "DownloadImage"),
    ("find photo", "SearchImages"),
    ("stock photo", "SearchLicensedImages"),
    ("api call", "HttpRequest"),
    ("POST request", "HttpRequest"),
    ("previous conversation", "ReadConversation"),
    ("chat history", "ListConversations"),
    ("screenshot of page", "ViewPage"),
    ("生成PPT", "WritePresentation"),
    ("定时任务", "CreateScheduledTask"),
    ("表格", "WriteCells"),
    # Written after the word table, without looking at it.
    ("add a chart to the slides", "AddSlideChart"),
    ("presentation template", "FillTemplate"),
    ("change slide text", "EditSlideText"),
    ("make boxes match another shape's format", "CopyShapeFormat"),
    ("animation", "AddAnimation"),
    ("insert a video into the slide", "AddVideo"),
    ("slide transition", "SetTransition"),
    ("icons", "AddIcon"),
    ("workbook formulas", "WriteCells"),
    ("update spreadsheet cells", "EditSpreadsheet"),
    ("accept revisions", "AcceptTrackedChanges"),
    ("add heading to word file", "EditDocumentStructure"),
    ("docx chart", "AddDocumentChart"),
    ("pdf report", "WritePdf"),
    ("node", "RunNode"),
    ("long running command", "RunCommandInBackground"),
    ("copy a file", "CopyFile"),
    ("move files into folder", "MoveFile"),
    ("batch edit", "MultiEdit"),
    ("every monday", "CreateScheduledTask"),
    ("pause schedule", "PauseScheduledTask"),
    ("background agent", "Agent"),
    ("check on agent", "CheckAgent"),
    ("second opinion review", "ReviewWork"),
    ("remember this", "Remember"),
    ("image search", "SearchImages"),
    ("licensed images", "SearchLicensedImages"),
    ("other conversations", "ListConversations"),
    ("design system", "SaveDesignSystem"),
    ("render slide", "PreviewSlides"),
    ("做一个演示文稿", "WritePresentation"),
    ("把Word转换成PDF", "ConvertFile"),
    ("每天定时运行", "CreateScheduledTask"),
    ("写Excel公式", "WriteCells"),
    # Missed by the second list when it was first run; the table has their words since.
    ("wake me later", "Wait"),
    ("call REST endpoint", "HttpRequest"),
    ("credentials", "ListSecrets"),
]

# Tasks these queries used to require ToolSearch for now have the tool up front.
_ALREADY_BOUND = [
    ("run python", "RunPython"),
    ("execute code", "RunPython"),
    ("data analysis script", "RunPython"),
    ("运行Python脚本", "RunPython"),
]


# Still not found: "to" is dropped as a filler word, and nothing else says a conversion.
_NOT_FOUND = [("word to pdf", "ConvertFile")]


@pytest.fixture(scope="module")
def search(tmp_path_factory: pytest.TempPathFactory) -> Callable[[str], list[str]]:
    root = tmp_path_factory.mktemp("recall")
    with pytest.MonkeyPatch.context() as patch:
        model = _RecordingModel(responses=[AIMessage(content="ok")])
        session = _session(root, patch, model, "recall", root / "folder")
        hidden = [
            tool
            for tool in session._build_lg_tools(model)  # noqa: SLF001
            if tool_name(tool) not in CORE_TOOL_NAMES
        ]
    search_tools = build_search_tools_tool(hidden)
    return lambda query: [match["name"] for match in json.loads(search_tools(query))]


@pytest.mark.parametrize(("query", "tool"), _FOUND, ids=[query for query, _ in _FOUND])
def test_a_tool_is_found_by_the_words_a_model_would_ask_with(
    search: Callable[[str], list[str]], query: str, tool: str
) -> None:
    assert tool in search(query)


@pytest.mark.parametrize(
    ("query", "tool"), _ALREADY_BOUND, ids=[query for query, _ in _ALREADY_BOUND]
)
def test_a_fixed_tool_needs_no_search(
    search: Callable[[str], list[str]], query: str, tool: str
) -> None:
    assert tool in CORE_TOOL_NAMES
    assert tool not in search(query)


def test_every_hidden_tool_comes_back_first_and_in_full_by_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A weaker match comes back as a name and a line, and the model searches that name for
    its parameters; a tool that is not then first, in full, cannot be run correctly."""
    model = _RecordingModel(responses=[AIMessage(content="ok")])
    session = _session(tmp_path, monkeypatch, model, "names", tmp_path / "folder")
    tools = session._build_lg_tools(model)  # noqa: SLF001
    hidden = [t for t in tools if tool_name(t) not in CORE_TOOL_NAMES]
    entries = [_build_entry(t) for t in hidden]
    for entry in entries:
        assert _ranked(entries, entry.name)[0] == (entry, True)
    # The ranking holds for every name; real searches check that a named tool comes in full.
    run = build_search_tools_tool(hidden)
    assert "parameters" in json.loads(run(entries[0].name))[0]
    names = ["CopyFile", "ViewImage", "PreviewSlides", "ReadSlideXml"]
    several = json.loads(run("CopyFile, viewimage PreviewSlides ReadSlideXml"))
    assert [match["name"] for match in several if "parameters" in match] == names


# A renamed tool (decision 0063) leads for its own words, as its old id did.
_FIRST = [
    ("delete", "DeleteFile"),
    ("delete file", "DeleteFile"),
    ("move file", "MoveFile"),
    ("copy file", "CopyFile"),
    ("batch edit", "MultiEdit"),
]


@pytest.mark.parametrize(("query", "tool"), _FIRST, ids=[query for query, _ in _FIRST])
def test_a_renamed_tool_comes_first_for_its_own_words(
    search: Callable[[str], list[str]], query: str, tool: str
) -> None:
    assert search(query)[0] == tool, search(query)


@pytest.mark.parametrize(("query", "tool"), _NOT_FOUND, ids=[query for query, _ in _NOT_FOUND])
def test_the_known_misses_are_still_misses(
    search: Callable[[str], list[str]], query: str, tool: str
) -> None:
    """When this fails the search got better: move the query to the found list."""
    assert tool not in search(query)


@pytest.mark.parametrize(
    ("query", "tool"),
    [("ConvertFile docx to pdf", "ConvertFile"), ("EditSlideText speaker notes", "EditSlideText")],
)
def test_a_tools_name_among_other_words_leads(
    search: Callable[[str], list[str]], query: str, tool: str
) -> None:
    assert search(query)[0] == tool, search(query)


def test_a_query_about_nothing_in_the_catalog_finds_nothing(
    search: Callable[[str], list[str]],
) -> None:
    assert search("book a flight to Paris") == []


def test_plurals_fold_and_a_query_gains_the_catalogs_words() -> None:
    assert tokenize("Slides and cells") == ["slide", "cell"]
    assert query_words("PowerPoint decks") == {"powerpoint", "deck", "pptx", "presentation"}
    assert "xlsx" in query_words("做一个表格")
    assert query_words("帮我订机票") == set()
