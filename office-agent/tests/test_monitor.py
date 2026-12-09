"""Monitor: the lines a running background task prints reach its conversation as they come."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from coscribe.conversation import monitor as monitor_module
from coscribe.conversation.monitor import build_monitor_tools
from coscribe.runtime import get_tool_metadata
from coscribe.tools import BackgroundTaskStore
from coscribe.tools.bookkeeping import background_tasks
from coscribe.tools.bookkeeping.background_tasks import BackgroundTask


def _running(
    state: Path, monkeypatch: pytest.MonkeyPatch, task_id: str = "ab12", thread: str = "t1"
) -> BackgroundTaskStore:
    store = BackgroundTaskStore(state)
    task = BackgroundTask(task_id, thread, "shell", "Export the decks", "running", "2026-12-09")
    store.save(task)
    store.log_path(task_id).write_bytes(b"before the watch\n")
    monkeypatch.setitem(background_tasks._LIVE, task_id, (task, None))
    return store


def _monitor(state: Path, told: list[tuple[str, str]], accept: list[bool] | None = None) -> Any:
    def tell(key: str, text: str) -> bool:
        ok = accept.pop(0) if accept else True
        if ok:
            told.append((key, text))
        return ok

    (tool,) = build_monitor_tools(state, "t1", tell, poll=0.01)
    return tool


async def _until(condition: Any) -> None:
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("never happened")


async def test_only_matching_lines_come_and_the_task_s_end_stops_the_watch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _running(tmp_path, monkeypatch)
    told: list[tuple[str, str]] = []
    tool = _monitor(tmp_path, told)

    assert (await tool(task_id="ab12", pattern="Saved"))["watching"] == "ab12"
    with store.log_path("ab12").open("ab") as log:
        log.write(b"working\nSaved q1.pdf\nworking\n")
    await _until(lambda: told)
    task = store.load("ab12")
    assert task is not None
    task.status = "succeeded"
    store.save(task)
    with store.log_path("ab12").open("ab") as log:
        log.write(b"Saved q2.pdf\n")
    await _until(lambda: "ab12" not in monitor_module._WATCHES)

    header = '[Background task output] "Export the decks" (task ab12) printed:'
    assert told == [("monitor:ab12", f"{header}\n\nSaved q1.pdf")]


async def test_lines_wait_while_an_update_is_undelivered_and_a_partial_line_waits_for_its_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _running(tmp_path, monkeypatch)
    told: list[tuple[str, str]] = []
    tool = _monitor(tmp_path, told, accept=[False, True])
    await tool(task_id="ab12")
    with store.log_path("ab12").open("ab") as log:
        log.write(b"one\ntw")
    await _until(lambda: told)
    with store.log_path("ab12").open("ab") as log:
        log.write(b"o\n")
    await _until(lambda: len(told) == 2)
    monitor_module._WATCHES["ab12"].cancel()

    assert told[0][1].endswith("printed:\n\none")
    assert told[1][1].endswith("printed:\n\ntwo")
    assert "before the watch" not in told[0][1]


async def test_the_watch_stops_after_its_last_update_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(monitor_module, "_MOST_UPDATES", 2)
    store = _running(tmp_path, monkeypatch)
    told: list[tuple[str, str]] = []
    tool = _monitor(tmp_path, told)
    await tool(task_id="ab12")
    for line in (b"a\n", b"b\n", b"c\n"):
        with store.log_path("ab12").open("ab") as log:
            log.write(line)
        await asyncio.sleep(0.05)
    await _until(lambda: "ab12" not in monitor_module._WATCHES)

    assert len(told) == 2
    assert told[1][1].endswith(
        "\n\nThis watch has sent its 2 updates and stopped; the task's end still comes as its "
        "own message."
    )
    assert told[1][1].startswith('[Background task output] "Export the decks" (task ab12)')


async def test_a_second_call_replaces_the_watch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _running(tmp_path, monkeypatch)
    tool = _monitor(tmp_path, [])
    await tool(task_id="ab12", pattern="x")
    first = monitor_module._WATCHES["ab12"]
    await tool(task_id="ab12", pattern="y")
    await asyncio.sleep(0)

    assert first.cancelled()
    monitor_module._WATCHES["ab12"].cancel()


async def test_it_refuses_another_conversation_s_task_an_ended_one_and_a_bad_pattern(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _running(tmp_path, monkeypatch)
    _running(tmp_path, monkeypatch, task_id="other", thread="t2")
    tool = _monitor(tmp_path, [])
    with pytest.raises(ValueError, match="No background task 'other'"):
        await tool(task_id="other")
    with pytest.raises(ValueError, match="Not a regular expression"):
        await tool(task_id="ab12", pattern="(")
    task = store.load("ab12")
    assert task is not None
    task.status = "succeeded"
    store.save(task)
    with pytest.raises(ValueError, match=r"already ended \(succeeded\)"):
        await tool(task_id="ab12")
    assert "ab12" not in monitor_module._WATCHES


async def test_an_update_keeps_the_last_40_lines_counts_the_rest_and_keeps_each_line_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _running(tmp_path, monkeypatch)
    told: list[tuple[str, str]] = []
    tool = _monitor(tmp_path, told, accept=[False])
    await tool(task_id="ab12")
    lines = b"".join(f"  line {n}\n".encode() for n in range(45)) + b"bad \xff byte\n"
    with store.log_path("ab12").open("ab") as log:
        log.write(lines)
    await _until(lambda: told)
    monitor_module._WATCHES["ab12"].cancel()

    header = '[Background task output] "Export the decks" (task ab12) printed:'
    kept = "\n".join(f"  line {n}" for n in range(6, 45))
    assert told[0][1] == (
        f"{header}\n\n{kept}\nbad � byte\n\n(6 earlier matching lines not shown.)"
    )


async def test_exactly_40_lines_drop_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = _running(tmp_path, monkeypatch)
    told: list[tuple[str, str]] = []
    tool = _monitor(tmp_path, told, accept=[False])
    await tool(task_id="ab12")
    with store.log_path("ab12").open("ab") as log:
        log.write(b"".join(f"{n}\n".encode() for n in range(40)))
    await _until(lambda: told)
    monitor_module._WATCHES["ab12"].cancel()

    assert "not shown" not in told[0][1]
    assert told[0][1].endswith("\n\n0\n1\n2" + "".join(f"\n{n}" for n in range(3, 40)))


async def test_a_task_that_has_printed_nothing_yet_is_read_from_its_first_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _running(tmp_path, monkeypatch)
    store.log_path("ab12").unlink()
    told: list[tuple[str, str]] = []
    tool = _monitor(tmp_path, told)

    assert await tool(task_id="ab12", pattern="") == {
        "watching": "ab12",
        "pattern": "",
        "note": "Lines come as messages of their own; end your turn or go on with other work.",
    }
    await asyncio.sleep(0.05)
    store.log_path("ab12").write_bytes(b"x\n")
    await _until(lambda: told)
    monitor_module._WATCHES["ab12"].cancel()

    assert told[0][1].endswith("printed:\n\nx")


def test_it_is_a_read_only_background_task_tool_named_monitor(tmp_path: Path) -> None:
    (tool,) = build_monitor_tools(tmp_path, "t1", lambda key, text: True)
    metadata = get_tool_metadata(tool)
    assert (tool.__name__, metadata.risk_category, metadata.category) == (
        "Monitor",
        "READ",
        "background_tasks",
    )


async def test_lines_dropped_while_two_batches_wait_are_counted_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _running(tmp_path, monkeypatch)
    told: list[str] = []
    tries = [0]

    def tell(key: str, text: str) -> bool:
        tries[0] += 1
        if len(told) == 0 and tries[0] >= 1000:
            told.append(text)
            return True
        return False

    (tool,) = build_monitor_tools(tmp_path, "t1", tell, poll=0.01)
    await tool(task_id="ab12")
    for batch in range(2):
        with store.log_path("ab12").open("ab") as log:
            log.write(b"".join(f"{batch}-{n}\n".encode() for n in range(45)))
        start = tries[0]
        await _until(lambda start=start: tries[0] > start)
    tries[0] = 1000
    await _until(lambda: told)
    monitor_module._WATCHES["ab12"].cancel()

    assert told[0].endswith("\n1-44\n\n(50 earlier matching lines not shown.)")
