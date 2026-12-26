"""Independent Grep queries in one read of a Word document or PDF."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool

from coscribe.tools import _office_search

from .test_office_search import _docx, _in_table, _p, _search, _write_pdf
from .test_prompt_cache import _session, _Socket
from .test_tool_deferral import FakeToolCallingChatModel


def test_gemini_sees_a_required_string_and_an_optional_array_of_strings(tmp_path: Path) -> None:
    from langchain_google_genai._function_utils import convert_to_genai_function_declarations

    (tool,) = convert_to_genai_function_declarations([_search(tmp_path)])
    (grep,) = tool.function_declarations
    assert grep.name == "Grep" and grep.parameters.required == ["query"]
    first = grep.parameters.properties["query"]
    extra = grep.parameters.properties["additional_queries"]
    assert first.type == "STRING" and not first.any_of
    assert extra.type == "ARRAY" and extra.items.type == "STRING" and not extra.any_of


def test_empty_extra_terms_keep_single_search_defaults_and_result_shape(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("first", encoding="utf-8")
    tool = StructuredTool.from_function(_search(tmp_path))
    expected = {
        "matches": [{"path": "a.txt", "line": 1, "text": "first"}],
        "truncated": False,
        "files_searched": 1,
    }
    assert tool.invoke({"query": "first"}) == expected
    assert tool.invoke({"query": "first", "additional_queries": []}) == expected


async def test_chat_returns_the_same_results_as_individual_searches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    _docx(root / "a.docx", _p("Café [A.1]+") + _p("续约"))
    _write_pdf(root / "a.pdf", "Café [A.1]+", "second page")
    queries = ["[A.1]+", "Café", "missing", "续约", "Café"]
    names = ["a.docx", "a.pdf"]
    args = {"query": queries[0], "additional_queries": queries[1:], "context": 1}
    calls = [{"name": "Grep", "args": {**args, "path": name}, "id": name} for name in names]
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=calls), AIMessage(content="Done.")]
    )
    session = _session(tmp_path, monkeypatch, model, "search", root)
    await session.handle_user_message("Search both documents.", _Socket())

    messages = {m.tool_call_id: m for m in model.seen_messages[-1] if isinstance(m, ToolMessage)}
    grep = _search(root)
    for name in names:
        expected = [{"query": q, **grep(query=q, path=name, context=1)} for q in queries]
        assert messages[name].status == "success"
        assert json.loads(messages[name].content) == {"results": expected, "truncated": False}


@pytest.mark.parametrize("name", ["a.docx", "a.pdf"])
@pytest.mark.parametrize("mode", ["content", "count", "files_with_matches"])
def test_one_read_returns_each_single_search_in_order(tmp_path: Path, name: str, mode: str) -> None:
    path = tmp_path / name
    first, second = "Café A.1", "Café Ax1 E-02"
    if name.endswith(".docx"):
        _docx(path, _p(first) + _p("续约") + _in_table(_p(second)) + _p("end"))
    else:
        _write_pdf(path, first + "\nintro", second + "\nend")
    grep = _search(tmp_path)
    queries = ["CAFÉ", "A.1", "absent", "CAFÉ", "续约", "E-02"]
    options = dict(path=name, ignore_case=True, context=1, output_mode=mode)
    expected = [{"query": q, **grep(query=q, **options)} for q in queries]
    tool = StructuredTool.from_function(grep)
    with patch.object(_office_search, "_office_items", wraps=_office_search._office_items) as read:
        result = tool.invoke({"query": queries[0], "additional_queries": queries[1:], **options})
    read.assert_called_once_with(path)
    assert result == {"results": expected, "truncated": False}
    if mode == "content":
        assert [hit["text"] for hit in expected[0]["matches"]] == [first, second]
        assert expected[1]["matches"] == [expected[0]["matches"][0]]
        hit = expected[-1]["matches"][0]
        if name.endswith(".docx"):
            assert (hit["table"], hit["row"], hit["column"]) == (1, 1, 1)
            assert expected[4]["matches"][0]["paragraph"] == 2
        else:
            assert hit["page"] == 2 and hit["before"] == ["intro"] and hit["after"] == ["end"]


def test_regular_expressions_and_paging_are_independent(tmp_path: Path) -> None:
    _write_pdf(tmp_path / "a.pdf", "D-77\nD-99", "D-00\nFinal")
    grep = _search(tmp_path)
    queries = [r"(?P<digit>\d)(?P=digit)", "(?i)final", r"^D-(\d)\1$", "never"]
    for offset in (0, 1, 2, 3):
        options = dict(path="a.pdf", head_limit=1, offset=offset, context=1, regex=True)
        result = grep(query=queries[0], additional_queries=queries[1:], **options)
        assert result["results"] == [{"query": q, **grep(query=q, **options)} for q in queries]
        assert result["truncated"] == (offset < 2)
    with pytest.raises(ValueError, match="Invalid regex"):
        grep(query="D", additional_queries=["(bad"], regex=True, path="a.pdf")


def test_each_term_centres_its_own_snippet_even_when_a_whole_hit_will_not_fit(tmp_path: Path):
    path = _docx(tmp_path / "a.docx", _p("first" + "x" * 81_000 + "last"))
    grep = _search(tmp_path)
    result = grep(
        query="first.*last", additional_queries=["first", "last"], path=path.name, regex=True
    )
    omitted, first, last = result["results"]
    assert result["truncated"] and omitted["truncated"] and omitted["matches"] == []
    for group in (first, last):
        assert group == {"query": group["query"], **grep(query=group["query"], path=path.name)}
    assert first["matches"][0]["text"].startswith("first")
    assert last["matches"][0]["text"].endswith("last")


def test_partial_or_unreadable_is_not_a_miss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_office_search, "_MAX_PDF_PAGES", 1)
    _write_pdf(tmp_path / "a.pdf", "one", "two")
    _docx(tmp_path / "a.docx", _p("one") + '<w:altChunk w:val="x"/>')
    (tmp_path / "bad.docx").write_bytes(b"bad")
    grep = _search(tmp_path)
    for name in ("a.pdf", "a.docx", "bad.docx"):
        group = grep(query="one", additional_queries=["two"], path=name)
        assert not group["truncated"]
        for item in group["results"]:
            assert item["skipped" if name == "bad.docx" else "partly_searched"] == [name]
            assert item == {"query": item["query"], **grep(query=item["query"], path=name)}


def test_batch_shares_the_result_budget_and_keeps_whole_matches(tmp_path: Path) -> None:
    path = tmp_path / "a.docx"
    grep = _search(tmp_path)
    _docx(path, _p("common") * 501 + _p("rare"))
    options = dict(query="common", additional_queries=["common", "rare"], path=path.name)
    result = grep(**options, head_limit=500)
    groups = result["results"]
    assert result["truncated"] and [g["truncated"] for g in groups] == [True, True, False]
    assert sum(len(g["matches"]) for g in groups) == 500
    assert groups[-1]["matches"][0]["paragraph"] == 502

    _docx(path, _p("common" + "字" * 390) * 101 + _p("rare"))
    result = grep(**options, context=10)
    assert len(json.dumps(result, ensure_ascii=False)) <= 80_000
    assert result["truncated"]
    for group in result["results"]:
        shown = group["matches"]
        expected = grep(query=group["query"], path=path.name, context=10)["matches"]
        assert shown and shown == expected[: len(shown)]
        assert group["truncated"] == (len(shown) < len(expected))


def test_reject_bad_batches_and_keep_workspace_checks(tmp_path: Path) -> None:
    shared = tmp_path / "other"
    shared.mkdir()
    path = shared / "a.pdf"
    _write_pdf(path, "first")
    root = tmp_path / "workspace"
    with pytest.raises(PermissionError):
        _search(root)(query="first", additional_queries=["second"], path=str(path))
    grep = _search(root, shared)
    tool = StructuredTool.from_function(grep)
    args = {"query": "first", "path": str(path)}
    groups = tool.invoke({**args, "additional_queries": ["second"] * 19})["results"]
    assert len(groups) == 20 and groups[0]["matches"][0]["path"] == str(path)
    for invalid in ("second", [""], [1], ["x"] * 20, ["x" * 80_000]):
        with pytest.raises(ValueError, match="query|additional_queries"):
            tool.invoke({**args, "additional_queries": invalid})
    for invalid in ({}, {"query": ""}, {"query": ["first"]}):
        with pytest.raises(ValueError, match="query"):
            tool.invoke({**invalid, "additional_queries": ["second"], "path": str(path)})
    with pytest.raises(ValueError, match="additional_queries"):
        grep(**args, additional_queries="second")
    (root / "a.txt").write_text("first", encoding="utf-8")
    for name in (".", "a.txt"):
        with pytest.raises(ValueError, match="docx"):
            grep(query="first", additional_queries=["second"], path=name)
