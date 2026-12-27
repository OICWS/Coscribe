"""The record of how a turn went (`conversation/turn_record.py`, decision 0045)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from coscribe.conversation import turn_record
from coscribe.conversation.turn_record import TurnRecorder, turns_path
from coscribe.runtime_lg import chat_turn


def _recorder(tmp_path: Path) -> TurnRecorder:
    return TurnRecorder(
        tmp_path, thread_id="t1", model="fake:model", effort="low", mode="manual", notice=False
    )


def _lines(tmp_path: Path) -> list[dict[str, Any]]:
    text = turns_path(tmp_path).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def test_a_turn_is_one_line_with_its_calls_tokens_and_tools(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.usage(
        {"input_tokens": 100, "output_tokens": 20, "input_token_details": {"cache_read": 60}}
    )
    recorder.model_call()
    recorder.tool("Read", is_error=False, result="the file's text")
    recorder.tool("Read", is_error=True, result="No such file: plan.docx")
    recorder.usage(
        {"input_tokens": 150, "output_tokens": 5, "input_token_details": {"cache_read": 0}}
    )
    recorder.model_call()
    recorder.finish(stopped=False)

    [line] = _lines(tmp_path)
    assert (line["thread_id"], line["model"], line["effort"], line["mode"], line["notice"]) == (
        "t1",
        "fake:model",
        "low",
        "manual",
        False,
    )
    assert line["outcome"] == "completed" and line["error"] is None
    assert line["model_calls"] == 2
    assert (line["input_tokens"], line["cached_tokens"], line["output_tokens"]) == (250, 60, 25)
    assert line["tools"] == {"Read": {"calls": 2, "errors": 1}}
    assert line["tool_errors"] == [{"tool": "Read", "text": "No such file: plan.docx"}]
    assert line["seconds"] >= 0
    assert line["started"].endswith("+00:00")


def test_missing_usage_is_unknown_even_when_another_call_reported_it(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.usage(None)
    recorder.model_call()
    recorder.finish(stopped=False)
    [line] = _lines(tmp_path)
    assert line["model_calls"] == 1
    assert line["outcome"] == "completed"
    assert (line["input_tokens"], line["cached_tokens"], line["output_tokens"]) == (None,) * 3

    recorder = _recorder(tmp_path)
    recorder.usage(
        {"input_tokens": 9, "output_tokens": 3, "input_token_details": {"cache_read": 4}}
    )
    recorder.model_call()
    recorder.usage({"input_tokens": 6, "output_tokens": 0})
    recorder.model_call()
    recorder.finish(stopped=False)
    line = _lines(tmp_path)[-1]
    assert (line["input_tokens"], line["cached_tokens"], line["output_tokens"]) == (15, None, 3)


@pytest.mark.parametrize("streamed", [False, True])
def test_usage_in_the_model_update_is_counted_once(tmp_path: Path, streamed: bool) -> None:
    recorder = _recorder(tmp_path)
    usage = {"input_tokens": 8, "output_tokens": 2, "total_tokens": 10}
    if streamed:
        recorder.count("messages", (AIMessageChunk(content="a"), {}))
        recorder.count("messages", (AIMessageChunk(content="b", usage_metadata=usage), {}))
    reply = AIMessage(content="ab", usage_metadata=usage)
    recorder.count("updates", {"model": {"messages": [reply]}})
    recorder.finish(stopped=False)
    [line] = _lines(tmp_path)
    assert (line["model_calls"], line["input_tokens"], line["output_tokens"]) == (1, 8, 2)


@pytest.mark.parametrize("stopped", [False, True])
def test_unfinished_chunks_keep_reported_usage_without_claiming_success(
    tmp_path: Path, stopped: bool
) -> None:
    recorder = _recorder(tmp_path)
    for amount in (2, 3):
        usage = {"input_tokens": 0, "output_tokens": amount, "total_tokens": amount}
        recorder.count("messages", (AIMessageChunk(content="partial", usage_metadata=usage), {}))
    recorder.finish(stopped=stopped)
    [line] = _lines(tmp_path)
    assert line["outcome"] == ("stopped" if stopped else "error")
    assert line["error"] == (None if stopped else "EOFError")
    assert (line["model_calls"], line["input_tokens"], line["output_tokens"]) == (1, 0, 5)


def test_stop_counts_a_second_request_started_before_the_first_update(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.count(chat_turn.MODEL_START, "first")
    recorder.count(chat_turn.MODEL_START, "second")
    usage = {"input_tokens": 8, "output_tokens": 2, "total_tokens": 10}
    reply = AIMessage(content="first reply", usage_metadata=usage)
    recorder.count("updates", {"model": {"messages": [reply]}})
    recorder.finish(stopped=True)

    [line] = _lines(tmp_path)
    assert (line["outcome"], line["model_calls"]) == ("stopped", 2)
    assert (line["input_tokens"], line["cached_tokens"], line["output_tokens"]) == (None,) * 3


def test_tool_only_turn_in_a_new_state_directory_has_no_model_usage(tmp_path: Path) -> None:
    state = tmp_path / "new" / "state"
    recorder = _recorder(state)
    recorder.tool("Read", is_error=False)
    recorder.finish(stopped=False)

    [line] = _lines(state)
    assert line["tools"] == {"Read": {"calls": 1, "errors": 0}}
    assert line["model_calls"] == 0
    assert (line["input_tokens"], line["cached_tokens"], line["output_tokens"]) == (None,) * 3


def test_a_successful_result_is_never_written(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.tool("Read", is_error=False, result="salary of Ana: 5000")
    recorder.finish(stopped=False)
    assert "salary" not in turns_path(tmp_path).read_text(encoding="utf-8")


def test_an_error_text_is_cut_and_its_secrets_are_redacted(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    key = "sk-ant-" + "a" * 30
    recorder.tool("HttpRequest", is_error=True, result=f"401 for {key} " + "x" * 1000)
    recorder.tool("use_connector", is_error=True, result={"error": "timeout"})
    recorder.finish(stopped=False)

    [line] = _lines(tmp_path)
    first, second = line["tool_errors"]
    assert key not in first["text"]
    assert "[REDACTED]" in first["text"]
    assert len(first["text"]) <= 300
    assert second["text"] == '{"error": "timeout"}'


def test_only_the_first_twenty_error_texts_are_kept_but_all_are_counted(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    for index in range(25):
        recorder.tool("run_script", is_error=True, result=f"failed {index}")
    recorder.finish(stopped=False)
    [line] = _lines(tmp_path)
    assert line["tools"]["run_script"] == {"calls": 25, "errors": 25}
    assert len(line["tool_errors"]) == 20


def test_a_turn_that_failed_keeps_the_exception_type_not_its_text(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.failed(RuntimeError("the user's sentence, quoted by a provider"))
    recorder.finish(stopped=False)
    [line] = _lines(tmp_path)
    assert line["outcome"] == "error"
    assert line["error"] == "RuntimeError"
    assert "sentence" not in turns_path(tmp_path).read_text(encoding="utf-8")


def test_a_retry_that_answered_is_not_an_error(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.failed(RuntimeError("first try"))
    recorder.model_call()
    recorder.finish(stopped=False)
    [line] = _lines(tmp_path)
    assert line["outcome"] == "completed"
    assert line["error"] is None


def test_a_stopped_turn_says_so(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.model_call()
    recorder.finish(stopped=True)
    [line] = _lines(tmp_path)
    assert line["outcome"] == "stopped"


def test_a_turn_in_which_nothing_ran_writes_nothing(tmp_path: Path) -> None:
    _recorder(tmp_path).finish(stopped=False)
    assert not turns_path(tmp_path).exists()


def test_a_full_file_is_put_aside_and_a_new_one_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(turn_record, "_MAX_BYTES", 10)
    for stopped in (False, True):
        recorder = _recorder(tmp_path)
        recorder.model_call()
        recorder.finish(stopped=stopped)

    assert [line["outcome"] for line in _lines(tmp_path)] == ["stopped"]
    older = json.loads((tmp_path / "turns.1.jsonl").read_text(encoding="utf-8"))
    assert older["outcome"] == "completed"


def test_a_file_that_cannot_be_written_does_not_fail_the_turn(tmp_path: Path) -> None:
    blocked = tmp_path / "state"
    blocked.write_text("a file where the folder should be", encoding="utf-8")
    recorder = TurnRecorder(blocked, thread_id="t1")
    recorder.model_call()
    recorder.finish(stopped=False)
    assert blocked.read_text(encoding="utf-8") == "a file where the folder should be"


async def test_a_run_that_raises_is_counted_and_marked_failed(tmp_path: Path) -> None:
    async def run() -> Any:
        yield "updates", {"model": {"messages": [AIMessage(content="")]}}
        yield (
            "messages",
            (ToolMessage("boom", name="edit_docx", tool_call_id="c", status="error"), {}),
        )
        raise ConnectionError("provider went away")

    recorder = _recorder(tmp_path)
    seen = []
    with pytest.raises(ConnectionError):
        async for mode, _chunk in turn_record.observed(run(), recorder):
            seen.append(mode)
    recorder.finish(stopped=False)

    assert seen == ["updates", "messages"]
    [line] = _lines(tmp_path)
    assert (line["outcome"], line["error"], line["model_calls"]) == ("error", "ConnectionError", 1)
    assert line["tools"] == {"edit_docx": {"calls": 1, "errors": 1}}


def test_stopped_script_counts_only_work_after_last_pdf_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import WorkspaceScope

    scope = WorkspaceScope(tmp_path)
    now = 0
    monkeypatch.setattr(turn_record, "time", type("Clock", (), {"monotonic": lambda: now}))
    recorder = _recorder(tmp_path)
    recorder.model_call()
    pdf = "shipping-packet-rotated.pdf"
    qa = ".qa/page.png"
    (tmp_path / pdf).touch()
    (tmp_path / qa).parent.mkdir()
    (tmp_path / qa).touch()
    now = 100
    recorder.result("RunPython", {"files_written": [pdf]}, False, scope)
    recorder.result("CheckDocument", {}, False, scope)
    now = 120
    recorder.wrote(tmp_path / pdf)
    now = 125
    recorder.result("RunNode", {"files_written": [pdf]}, False, scope)
    recorder.result("CheckDocument", {}, False, scope)
    recorder.result("PreviewSlides", {}, False, scope)
    recorder.result("ConvertFile", {"path": qa}, False, scope)
    for i in range(18):
        recorder.result("RunPython", {"files_written": [qa]}, i == 0, scope)
    for i in range(11):
        recorder.result("ViewImage", {}, i < 2, scope)
    now = 374
    recorder.finish(stopped=True, scope=scope)
    [line] = _lines(tmp_path)
    assert line["seconds"] == 374 and line["final_reply"] is None
    assert "delivered" not in line
    [file] = line["candidates"]
    assert (file["first_write"], file["last_change"]) == (100, 120)
    assert file["after"] == {"checks": 1, "renders": 2, "image_views": 11, "commands": 18}


def test_file_timing_uses_the_last_write_to_a_delivered_path_even_after_handoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import WorkspaceScope

    scope = WorkspaceScope(tmp_path)
    now = 0
    monkeypatch.setattr(turn_record, "time", type("Clock", (), {"monotonic": lambda: now}))
    recorder = _recorder(tmp_path)
    recorder.model_call()
    path = tmp_path / "report.pdf"
    now = 10
    recorder.wrote(path)
    now = 15
    recorder.result("SendUserFile", {"sent": [{"path": path.name}]}, False, scope)
    recorder.result("CheckDocument", {}, False, scope)
    now = 22
    recorder.wrote(path)
    recorder.result("ViewImage", {}, False, scope)
    now = 30
    recorder.reply()
    recorder.finish(stopped=False, scope=scope)

    [line] = _lines(tmp_path)
    [file] = line["delivered"]
    assert (file["first_write"], file["last_change"], line["final_reply"]) == (10, 22, 30)
    assert file["after"] == {"checks": 0, "renders": 0, "image_views": 1, "commands": 0}
    assert line["file_timing"] == "last_observed_path_write_to_final_reply"


def test_handoff_order_and_per_file_counts_exclude_intermediate_workbook(tmp_path: Path) -> None:
    from coscribe.tools import WorkspaceScope

    scope = WorkspaceScope(tmp_path)
    recorder = _recorder(tmp_path)
    recorder.model_call()
    deck, pdf = "regional-chart-review.pptx", "chart.pdf"
    recorder.result("RunNode", {"files_written": [deck, "__tmp_embedded.xlsx"]}, False, scope)
    recorder.result("ConvertFile", {"path": pdf}, False, scope)
    sent = {"sent": [{"path": p} for p in (pdf, deck, "existing.txt")]}
    recorder.result("SendUserFile", sent, False, scope)
    recorder.finish(stopped=False, scope=scope)
    [line] = _lines(tmp_path)
    chart, slides, existing = line["delivered"]
    assert chart["after"]["renders"] == 0
    assert slides["after"]["renders"] == 1
    assert existing == {"first_write": None, "last_change": None, "after": None}


@pytest.mark.parametrize("explicit", [True, False])
def test_conversion_in_allowed_folder_matches_absolute_handoff(
    tmp_path: Path, explicit: bool
) -> None:
    from coscribe.tools import WorkspaceScope

    folder = tmp_path / "allowed"
    folder.mkdir()
    scope = WorkspaceScope(tmp_path / "workspace", extra_writable=[folder])
    recorder = _recorder(tmp_path)
    recorder.model_call()
    source = folder / "deck.pptx"
    output = folder / ("copy.pdf" if explicit else "deck.pdf")
    args = {"path": str(source), "output_path": str(output) if explicit else ""}
    recorder.result("ConvertFile", {"path": output.name}, False, scope, args)
    sent = {"sent": [{"path": str(output)}, {"path": output.name}]}
    recorder.result("SendUserFile", sent, False, scope)
    recorder.finish(stopped=False, scope=scope)
    [line] = _lines(tmp_path)
    external, local = line["delivered"]
    assert external["first_write"] is not None
    assert local["first_write"] is None


def test_reused_results_neither_count_as_checks_nor_move_the_last_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import WorkspaceScope

    scope = WorkspaceScope(tmp_path)
    now = 0
    monkeypatch.setattr(turn_record, "time", type("Clock", (), {"monotonic": lambda: now}))
    recorder = _recorder(tmp_path)
    recorder.model_call()
    pdf = tmp_path / "chart.pdf"
    pdf.touch()
    recorder.result("ConvertFile", {"path": pdf.name}, False, scope)
    recorder.result("CheckDocument", {}, False, scope)
    now = 10
    for tool in ("ConvertFile", "CheckDocument", "PreviewSlides"):
        result = {"path": pdf.name, "reuse_note": "unchanged since your check at 12:00:00 UTC"}
        recorder.result(tool, result, False, scope)
    recorder.finish(stopped=False, scope=scope)
    [line] = _lines(tmp_path)
    [file] = line["candidates"]
    assert file["last_change"] == 0
    assert file["after"]["checks"] == 1 and file["after"]["renders"] == 0
