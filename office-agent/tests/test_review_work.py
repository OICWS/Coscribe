"""Tests for runtime_lg/subagents.py's build_review_work_tool -- the
reviewer's real read-only tools and its multimodal (text + rendered-
preview-image) content construction, added to give ReviewWork real
teeth (previously: empty tool list, text-only, see subagents.py's own
docstring for the full "why" and the live-Gemini verification this
session that found and fixed the pre-existing checkpointer/thread_id bug
ReviewWork had never actually been exercised against before).

Needs the langgraph_spike extra installed -- skips cleanly via
importorskip rather than failing collection when it isn't present.
"""

from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from coscribe.runtime import current_agent
from coscribe.runtime_lg.review_report import NO_ERRORS_NEXT
from coscribe.runtime_lg.subagents import build_review_work_tool
from coscribe.tools import WorkspaceScope, _thumbnail


def _preview(state: Path, png: bytes) -> str:
    scope = WorkspaceScope(state / "workspace")
    deck = scope.root / "slides.pptx"
    deck.touch()
    with WorkspaceScope.track_extra_folders([], preview_owner=("chat", lambda: scope)):
        return _thumbnail._publish(state, png, {deck})


def _review(model: Any, state: Path) -> Any:
    return build_review_work_tool(
        model,
        [],
        state,
        scope_for=lambda owner: WorkspaceScope(state / "workspace") if owner == "chat" else None,
    )


class _FakeModel(BaseChatModel):
    """Minimal scripted chat model -- ReviewWork always goes through a
    single sync `.invoke()`, so only `_generate` is needed. Records every
    call's messages so a test can inspect exactly what the reviewer saw."""

    responses: list[AIMessage]
    i: int = 0
    calls: list[list[BaseMessage]] = []

    def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(messages)
        message = self.responses[self.i]
        self.i += 1
        return ChatResult(generations=[ChatGeneration(message=message)])

    @property
    def _llm_type(self) -> str:
        return "fake-review-work-model"


class _VisualReviewer(_FakeModel):
    model_name: str = "gpt-5.4"
    openai_api_base: str = "https://api.openai.com/v1"


class _TextReviewer(_FakeModel):
    model_name: str = "deepseek-v4-pro"
    openai_api_base: str = "https://api.deepseek.com/v1"


def _last_human_message(messages: list[BaseMessage]) -> HumanMessage:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return message
    raise AssertionError("no HumanMessage found")


def test_review_work_uses_the_reviewer_tools_it_was_built_with(tmp_path: Path) -> None:
    calls: list[str] = []
    readers: list[str] = []

    def read_thing(path: str) -> str:
        """A fake read-only tool."""
        readers.append(current_agent.get())
        calls.append(path)
        return "file contents"

    model = _FakeModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"name": "read_thing", "args": {"path": "a.docx"}, "id": "c1"}],
            ),
            AIMessage(content="Looks fine."),
        ]
    )
    review_work = build_review_work_tool(model, [read_thing], tmp_path)

    result = review_work(
        original_request="write a report", summary_of_work="wrote report.docx", file_path="a.docx"
    )

    assert calls == ["a.docx"]
    assert readers[0] != current_agent.get()
    assert result == "Looks fine."


def test_review_work_plain_text_content_without_preview_name(tmp_path: Path) -> None:
    model = _FakeModel(responses=[AIMessage(content="ok")])
    review_work = build_review_work_tool(model, [], tmp_path)

    review_work(original_request="req", summary_of_work="summary")

    sent = _last_human_message(model.calls[0]).content
    assert isinstance(sent, str)
    assert "req" in sent
    assert "summary" in sent


def test_text_review_cannot_clear_a_requested_layout_check(tmp_path: Path) -> None:
    import json

    from langchain_core.messages import ToolMessage
    from PIL import Image

    from coscribe.runtime_lg.review_report import last_review_found_no_errors

    buffer = BytesIO()
    Image.new("RGB", (48, 32), "white").save(buffer, format="PNG")
    name = _preview(tmp_path, buffer.getvalue())
    reply = '{"summary":"Amounts agree.","findings":[]}'
    model = _TextReviewer(responses=[AIMessage(content=reply)])
    result = _review(model, tmp_path)("Check the deck", "Totals", "slides.pptx", name)

    assert isinstance(_last_human_message(model.calls[0]).content, str)
    assert result["checked"] == ["the file"]
    assert result["not_checked"]["layout"]
    assert result["summary"] == "Amounts agree." and result["findings"] == []
    assert "next" not in result
    history = [
        _review_call("check", "slides.pptx"),
        ToolMessage(json.dumps(result), name="ReviewWork", tool_call_id="check"),
    ]
    assert not last_review_found_no_errors(history, "slides.pptx")


def test_prose_review_keeps_the_finding_and_discloses_the_missing_layout(tmp_path: Path) -> None:
    from unittest.mock import patch

    model = _TextReviewer(responses=[AIMessage(content="The total is wrong.")])
    name = _preview(tmp_path, b"preview")
    with patch.object(_thumbnail._Preview, "read", return_value=b"preview") as read:
        result = _review(model, tmp_path)("Check the deck", "Totals", preview_name=name)
    read.assert_not_called()
    assert isinstance(_last_human_message(model.calls[0]).content, str)
    assert "Layout not checked" in result and "The total is wrong." in result


def test_skipped_layout_preserves_a_structured_error(tmp_path: Path) -> None:
    reply = '{"findings":[{"severity":"error","where":{"page":2},"problem":"Wrong date"}]}'
    model = _TextReviewer(responses=[AIMessage(content=reply)])
    result = _review(model, tmp_path)("Check dates", "Draft", preview_name="page.png")
    assert result["findings"] == [
        {"severity": "error", "where": {"page": 2}, "problem": "Wrong date"}
    ]
    assert result["not_checked"]["layout"] and "next" not in result


def test_text_review_without_a_requested_preview_can_still_finish(tmp_path: Path) -> None:
    model = _TextReviewer(responses=[AIMessage(content='{"findings":[]}')])
    result = _review(model, tmp_path)("Check the wording", "Draft", preview_name=" , ")
    assert result["checked"] == ["the summary"]
    assert result["not_checked"] == {} and result["next"] == NO_ERRORS_NEXT


def test_review_work_builds_multimodal_content_when_preview_exists(tmp_path: Path) -> None:
    image_bytes = b"\x89PNG\r\n\x1a\nfake png bytes for this test"
    name = _preview(tmp_path, image_bytes)

    model = _VisualReviewer(responses=[AIMessage(content="ok")])
    review_work = _review(model, tmp_path)

    review_work(original_request="req", summary_of_work="summary", preview_name=name)

    sent = _last_human_message(model.calls[0]).content
    assert isinstance(sent, list)
    assert sent[0]["type"] == "text"
    assert "req" in sent[0]["text"]
    assert sent[1]["type"] == "image_url"
    expected_data_url = f"data:image/png;base64,{base64.b64encode(image_bytes).decode('ascii')}"
    assert sent[1]["image_url"]["url"] == expected_data_url


def test_review_work_accepts_comma_separated_preview_names_for_a_multi_slide_deck(
    tmp_path: Path,
) -> None:
    slide1 = b"fake png bytes slide 1"
    slide2 = b"fake png bytes slide 2"
    first = _preview(tmp_path, slide1)
    second = _preview(tmp_path, slide2)

    model = _VisualReviewer(responses=[AIMessage(content="ok")])
    review_work = _review(model, tmp_path)

    review_work(
        original_request="req",
        summary_of_work="summary",
        preview_name=f"{first}, {second}",
    )

    sent = _last_human_message(model.calls[0]).content
    assert isinstance(sent, list)
    assert sent[0]["type"] == "text"
    image_blocks = [block for block in sent[1:] if block["type"] == "image_url"]
    assert len(image_blocks) == 2
    assert image_blocks[0]["image_url"]["url"] == (
        f"data:image/png;base64,{base64.b64encode(slide1).decode('ascii')}"
    )
    assert image_blocks[1]["image_url"]["url"] == (
        f"data:image/png;base64,{base64.b64encode(slide2).decode('ascii')}"
    )


def test_review_work_falls_back_to_text_only_when_preview_file_missing(tmp_path: Path) -> None:
    model = _VisualReviewer(responses=[AIMessage(content="ok")])
    review_work = _review(model, tmp_path)

    # No file actually written at tmp_path/previews/missing.png.
    result = review_work(
        original_request="req", summary_of_work="summary", preview_name="missing.png"
    )
    assert "Layout not checked" in result and "unavailable" in result

    sent = _last_human_message(model.calls[0]).content
    assert isinstance(sent, str)


def test_review_work_downscales_a_preview_past_the_max_dimension(tmp_path: Path) -> None:
    """Real, live-reported cost problem: LibreOffice's own PNG export has
    no explicit width/height cap, so a real slide preview commonly lands
    well past what a reviewer actually needs to judge layout/legibility
    -- and vision APIs charge roughly per pixel (see subagents.py's own
    _downscale_preview_for_review docstring), so sending it at full
    resolution is real, avoidable token cost. This is the regression
    test: a preview past _REVIEW_PREVIEW_MAX_DIMENSION on either side
    comes out smaller, not byte-identical to the original."""
    from PIL import Image

    from coscribe.runtime_lg.subagents import _REVIEW_PREVIEW_MAX_DIMENSION

    oversized = Image.new("RGB", (3200, 1800), color=(200, 50, 50))
    buffer = BytesIO()
    oversized.save(buffer, format="PNG")
    original_bytes = buffer.getvalue()
    name = _preview(tmp_path, original_bytes)

    model = _VisualReviewer(responses=[AIMessage(content="ok")])
    review_work = _review(model, tmp_path)

    review_work(original_request="req", summary_of_work="summary", preview_name=name)

    sent = _last_human_message(model.calls[0]).content
    assert isinstance(sent, list)
    data_url = sent[1]["image_url"]["url"]
    assert data_url != f"data:image/png;base64,{base64.b64encode(original_bytes).decode('ascii')}"
    sent_bytes = base64.b64decode(data_url.removeprefix("data:image/png;base64,"))
    with Image.open(BytesIO(sent_bytes)) as resized:
        assert resized.width <= _REVIEW_PREVIEW_MAX_DIMENSION
        assert resized.height <= _REVIEW_PREVIEW_MAX_DIMENSION
        # Aspect ratio preserved (3200:1800 = 16:9).
        assert abs(resized.width / resized.height - 3200 / 1800) < 0.01


def test_review_work_leaves_a_small_preview_untouched(tmp_path: Path) -> None:
    from PIL import Image

    small = Image.new("RGB", (400, 225), color=(50, 100, 200))
    buffer = BytesIO()
    small.save(buffer, format="PNG")
    original_bytes = buffer.getvalue()
    name = _preview(tmp_path, original_bytes)

    model = _VisualReviewer(responses=[AIMessage(content="ok")])
    review_work = _review(model, tmp_path)

    review_work(original_request="req", summary_of_work="summary", preview_name=name)

    sent = _last_human_message(model.calls[0]).content
    expected_data_url = f"data:image/png;base64,{base64.b64encode(original_bytes).decode('ascii')}"
    assert sent[1]["image_url"]["url"] == expected_data_url


def test_review_work_extracts_plain_text_from_a_thinking_style_reply(tmp_path: Path) -> None:
    """A real Gemini "thinking" reply's .content is a list of blocks
    including a large opaque signature blob, not a plain string -- this
    session's live testing confirmed returning that raw would leak the
    whole blob into the caller. ReviewWork must return clean text."""
    model = _FakeModel(
        responses=[
            AIMessage(
                content=[
                    {"type": "text", "text": "Looks good."},
                    {"type": "thinking", "extras": {"signature": "not-real-but-huge"}},
                ]
            )
        ]
    )
    review_work = build_review_work_tool(model, [], tmp_path)

    result = review_work(original_request="req", summary_of_work="summary")

    assert result == "Looks good."


def test_review_work_reports_no_reply_gracefully(tmp_path: Path) -> None:
    model = _FakeModel(responses=[AIMessage(content="")])
    review_work = build_review_work_tool(model, [], tmp_path)

    result = review_work(original_request="req", summary_of_work="summary")

    assert result == "(reviewer produced no text reply)"


def test_a_reviewer_that_keeps_digging_is_stopped_after_a_few_model_calls(tmp_path: Path) -> None:
    def look(path: str) -> str:
        """A fake read-only tool."""
        return "nothing here"

    digging = [
        AIMessage(
            content="",
            tool_calls=[{"name": "look", "args": {"path": f"{i}.docx"}, "id": f"c{i}"}],
        )
        for i in range(40)
    ]
    model = _FakeModel(responses=digging)
    review_work = build_review_work_tool(model, [look], tmp_path)

    review_work(original_request="write a report", summary_of_work="wrote it")

    assert len(model.calls) <= 8


def test_the_reviewer_sees_what_the_work_actually_observed(tmp_path: Path) -> None:
    """A data-problems sheet listed trailing spaces in a customer file that
    no script had found; reading only the request, the summary and the file,
    the reviewer had nothing to tell an invented finding from a real one."""
    from langchain_core.messages import ToolMessage

    from coscribe.runtime_lg.agent import build_langgraph_agent

    def run_python_script(description: str, script: str) -> str:
        """A fake script runner."""
        return "{'exit_code': 0, 'stdout': 'orders with a padded region: 10'}"

    run_python_script.__name__ = "RunPython"
    reviewer_model = _FakeModel(responses=[AIMessage(content="ok")])
    review_work = build_review_work_tool(reviewer_model, [], tmp_path)
    worker = _FakeModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "RunPython",
                        "args": {"description": "find data problems", "script": "..."},
                        "id": "s1",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "ReviewWork",
                        "args": {"original_request": "clean it", "summary_of_work": "done"},
                        "id": "r1",
                    }
                ],
            ),
            AIMessage(content="finished"),
        ]
    )
    agent = build_langgraph_agent(worker, [run_python_script, review_work], "work")
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        config={"configurable": {"thread_id": "t"}},
    )

    prompt = _last_human_message(reviewer_model.calls[0]).content
    assert "RunPython(find data problems)" in prompt
    assert "orders with a padded region: 10" in prompt
    tool_results = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert tool_results[-1].content == "ok"


async def test_the_reviewer_streams_nothing_into_the_parents_chat(tmp_path: Path) -> None:
    """The parent's chat is its "messages" stream: the reviewer's reply
    showed there as the parent's own words, and its token count was added
    to the parent's response, so the context counter jumped mid-review."""
    from coscribe.runtime_lg.agent import build_langgraph_agent

    reviewer_model = _FakeModel(responses=[AIMessage(content="REVIEWER VERDICT")])
    review_work = build_review_work_tool(reviewer_model, [], tmp_path)
    worker = _FakeModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "ReviewWork",
                        "args": {"original_request": "clean it", "summary_of_work": "done"},
                        "id": "r1",
                    }
                ],
            ),
            AIMessage(content="finished"),
        ]
    )
    agent = build_langgraph_agent(worker, [review_work], "work")

    streamed = [
        message
        async for message, _metadata in agent.astream(
            {"messages": [{"role": "user", "content": "go"}]},
            config={"configurable": {"thread_id": "t"}},
            stream_mode="messages",
        )
        if isinstance(message, AIMessage)
    ]

    assert reviewer_model.i == 1
    assert [m.content for m in streamed if m.content] == ["finished"]


def _review_call(call_id: str, file_path: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "ReviewWork",
                "args": {"original_request": "r", "summary_of_work": "s", "file_path": file_path},
                "id": call_id,
            }
        ],
    )


def test_a_file_gets_a_review_and_one_recheck_per_turn(tmp_path: Path) -> None:
    """Fixing and re-reviewing had no end but the prompt's say-so; the main
    loop's call cap restarts at every approval, so in Auto mode nothing
    else stopped it."""
    from langchain_core.messages import ToolMessage

    from coscribe.runtime_lg.agent import build_langgraph_agent

    reviewer_model = _FakeModel(responses=[AIMessage(content="fix the legend")] * 3)
    review_work = build_review_work_tool(reviewer_model, [], tmp_path)
    worker = _FakeModel(
        responses=[
            _review_call("r1", "输出/deck.pptx"),
            _review_call("r2", "./输出/deck.pptx"),
            _review_call("r3", "输出\\deck.pptx"),
            AIMessage(content="finished"),
        ]
    )
    agent = build_langgraph_agent(worker, [review_work], "work")

    result = agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        config={"configurable": {"thread_id": "t"}},
    )

    replies = [m.content for m in result["messages"] if isinstance(m, ToolMessage)]
    assert reviewer_model.i == 2
    assert replies[:2] == ["fix the legend", "fix the legend"]
    assert replies[2].startswith("Not reviewed: this turn has used its reviews")


def test_reviews_are_capped_per_turn_and_counted_from_the_users_last_message(
    tmp_path: Path,
) -> None:
    from langchain_core.messages import ToolMessage

    from coscribe.runtime_lg.subagents import reviews_this_turn

    reviewer_model = _FakeModel(responses=[AIMessage(content="ok")] * 2)
    review_work = build_review_work_tool(reviewer_model, [], tmp_path)
    earlier = [HumanMessage("first"), _review_call("old", "a.docx")]
    earlier.append(ToolMessage("ok", name="ReviewWork", tool_call_id="old"))
    this_turn: list[BaseMessage] = [HumanMessage("again")]
    for i in range(6):
        this_turn += [
            _review_call(f"c{i}", f"f{i}.docx"),
            ToolMessage("ok", name="ReviewWork", tool_call_id=f"c{i}"),
        ]

    assert reviews_this_turn([*earlier, HumanMessage("again")]) == []
    assert reviews_this_turn(earlier) == ["a.docx"]
    refused = review_work("r", "s", file_path="g.docx", state={"messages": earlier + this_turn})
    assert refused.startswith("Not reviewed: this turn has used its reviews")
    assert reviewer_model.i == 0
    assert review_work("r", "s", file_path="a.docx", state={"messages": earlier}) == "ok"
    assert reviewer_model.i == 1


def test_evidence_log_keeps_what_was_read_or_found_under_either_id() -> None:
    from langchain_core.messages import ToolMessage

    from coscribe.runtime_lg.subagents import evidence_log

    names = ["Grep", "Glob", "list_files", "search_files", "ReadDocument", "read_docx_review"]
    calls = [{"name": n, "args": {"path": f"f{i}"}, "id": f"c{i}"} for i, n in enumerate(names)]
    messages = [
        AIMessage(content="", tool_calls=calls),
        *(ToolMessage(content="hit", name=c["name"], tool_call_id=c["id"]) for c in calls),
    ]

    log = evidence_log(messages)

    assert all(f"({f'f{i}'})" in log for i in range(len(names))), log


def test_evidence_log_leaves_out_bookkeeping_and_fits_its_budget() -> None:
    from langchain_core.messages import ToolMessage

    from coscribe.runtime_lg.subagents import _EVIDENCE_CHARS, evidence_log

    calls = [
        {"name": name, "args": {"path": f"f{i}"}, "id": f"c{i}"}
        for i, name in enumerate(["TaskCreate", "ToolSearch", "ReadSpreadsheet", "ReadSpreadsheet"])
    ]
    messages = [
        AIMessage(content="", tool_calls=calls),
        *(
            ToolMessage(content="x" * 50_000, name=call["name"], tool_call_id=call["id"])
            for call in calls
        ),
    ]

    log = evidence_log(messages)

    assert "TaskCreate" not in log and "ToolSearch" not in log
    assert "[1] ReadSpreadsheet(f2)" in log and "[2] ReadSpreadsheet(f3)" in log
    assert len(log) < _EVIDENCE_CHARS + 200
    assert evidence_log([]) == ""


def test_a_review_comes_back_in_check_documents_shape(tmp_path: Path) -> None:
    reply = (
        "```json\n"
        '{"summary": "Two problems.", "findings": ['
        '{"severity": "error", "where": {"slide": 3}, "problem": "the chart has no labels",'
        ' "fix": "label both axes"},'
        '{"where": {"sheet": "Data", "cell": "B4", "page": 0}, "problem": "a typed total",'
        ' "evidence": "=SUM was replaced by 120"},'
        '{"severity": "error", "problem": "nothing the work ran shows: 3 regions"}]}\n```'
    )
    review_work = build_review_work_tool(
        _FakeModel(responses=[AIMessage(content=reply)]), [], tmp_path
    )

    result = review_work(
        original_request="req", summary_of_work="summary", file_path="out/deck.pptx"
    )

    assert result == {
        "path": "out/deck.pptx",
        "checked": ["the file"],
        "not_checked": {},
        "summary": "Two problems.",
        "findings": [
            {
                "severity": "error",
                "where": {"slide": 3},
                "problem": "the chart has no labels",
                "fix": "label both axes",
            },
            # No severity reads as a warning; a page that is not a page number is dropped.
            {
                "severity": "warning",
                "where": {"sheet": "Data", "cell": "B4"},
                "problem": "a typed total",
                "evidence": "=SUM was replaced by 120",
            },
            {
                "severity": "error",
                "where": {"part": "the work"},
                "problem": "nothing the work ran shows: 3 regions",
            },
        ],
    }


def test_a_review_with_no_findings_is_an_empty_list_and_a_prose_review_stays_text(
    tmp_path: Path,
) -> None:
    ok = build_review_work_tool(
        _FakeModel(responses=[AIMessage(content='{"summary": "Correct.", "findings": []}')]),
        [],
        tmp_path,
    )
    assert ok(original_request="req", summary_of_work="summary") == {
        "path": "",
        "checked": ["the summary"],
        "not_checked": {},
        "summary": "Correct.",
        "findings": [],
        "next": NO_ERRORS_NEXT,
    }
    # Prose, or JSON without a findings list, is passed on as written: an empty report would
    # read as "nothing wrong".
    for text in (
        "Slide 3 has no labels.",
        '{"summary": "Slide 3 has no labels."}',
        "{broken",
        # Prose beside the object is review too.
        'The chart on slide 3 has no labels.\n```json\n{"findings": []}\n```',
        # A finding in another shape is a finding all the same.
        '{"findings": ["Slide 3 has no labels."]}',
        '{"findings": [{"slide": 3, "issue": "no labels"}]}',
    ):
        prose = build_review_work_tool(
            _FakeModel(responses=[AIMessage(content=text)]), [], tmp_path
        )
        assert prose(original_request="req", summary_of_work="summary") == text


def test_a_review_names_what_the_reviewer_was_given(tmp_path: Path) -> None:
    name = _preview(tmp_path, b"\x89PNG\r\n\x1a\nfake png bytes for this test")
    reply = '{"summary": "Fine.", "findings": []}'
    review_work = _review(_VisualReviewer(responses=[AIMessage(content=reply)]), tmp_path)

    result = review_work(original_request="req", summary_of_work="summary", preview_name=name)

    assert isinstance(result, dict) and result["checked"] == ["the previews"]
    assert result["not_checked"] == {} and result["next"] == NO_ERRORS_NEXT


def test_a_review_with_only_warnings_says_not_to_rebuild(tmp_path: Path) -> None:
    """Each warnings-only review still cost a whole edit, rebuild and preview round."""
    warnings = '{"summary": "Fine.", "findings": [{"severity": "warning", "problem": "dense"}]}'
    review_work = build_review_work_tool(
        _FakeModel(responses=[AIMessage(content=warnings)]), [], tmp_path
    )

    result = review_work(original_request="req", summary_of_work="s", file_path="deck.pptx")

    assert result["next"] == NO_ERRORS_NEXT


def test_a_file_is_reviewed_again_only_after_a_review_that_found_an_error(
    tmp_path: Path,
) -> None:
    import json

    from langchain_core.messages import ToolMessage

    def reviewed(findings: list[Any]) -> list[BaseMessage]:
        report = {"path": "out/deck.pptx", "findings": findings, "next": NO_ERRORS_NEXT}
        return [
            HumanMessage("make the deck"),
            _review_call("r1", "out/deck.pptx"),
            ToolMessage(json.dumps(report), name="ReviewWork", tool_call_id="r1"),
        ]

    reviewer_model = _FakeModel(responses=[AIMessage(content="ok")] * 6)
    review_work = build_review_work_tool(reviewer_model, [], tmp_path)
    warning = {"severity": "warning", "problem": "dense"}
    error = {"severity": "error", "problem": "a wrong total"}

    clean = {"messages": reviewed([warning])}
    refused = review_work("r", "s", file_path="./out/deck.pptx", state=clean)
    assert refused.startswith("Not reviewed: this turn's last review of this file found no errors")
    assert reviewer_model.i == 0
    # Another file, and the same file after a review that found an error, are still reviewed.
    assert review_work("r", "s", file_path="out/notes.docx", state=clean) == "ok"
    # Work with no file is never "the same file" as an earlier review without one.
    unnamed = reviewed([warning])
    unnamed[1] = _review_call("r1", "")
    assert review_work("r", "s", state={"messages": unnamed}) == "ok"
    assert review_work("r", "s", file_path="out/deck.pptx", state={"messages": reviewed([error])})
    # Findings in another shape, or a report this tool did not mark, never count as clean.
    assert review_work("r", "s", file_path="out/deck.pptx", state={"messages": reviewed(["x"])})
    unmarked = reviewed([warning])
    unmarked[2] = ToolMessage('{"findings": []}', name="ReviewWork", tool_call_id="r1")
    assert review_work("r", "s", file_path="out/deck.pptx", state={"messages": unmarked})
    # A prose review may hold an error, so it never counts as clean.
    prose = reviewed([])[:2]
    prose.append(ToolMessage("Slide 3 is wrong.", name="ReviewWork", tool_call_id="r1"))
    assert review_work("r", "s", file_path="out/deck.pptx", state={"messages": prose}) == "ok"
    assert reviewer_model.i == 6


def test_review_requires_the_whole_batch_before_opening_any_picture(tmp_path: Path) -> None:
    from unittest.mock import patch

    model = _VisualReviewer(responses=[AIMessage(content="ok")])
    first = _preview(tmp_path, b"synthetic")
    other = WorkspaceScope(tmp_path / "second")
    source = other.root / "slide.pptx"
    source.touch()
    with WorkspaceScope.track_extra_folders([], preview_owner=("second", lambda: other)):
        second = _thumbnail._publish(tmp_path, b"synthetic", {source})
    with patch.object(_thumbnail._Preview, "read") as reader:
        _review(model, tmp_path)(
            original_request="req", summary_of_work="summary", preview_name=f"{first},{second}"
        )
        reader.assert_not_called()
    assert isinstance(_last_human_message(model.calls[0]).content, str)
