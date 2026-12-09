"""Monitor: the lines a running background task prints reach its conversation as they come."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest

from coscribe.conversation import monitor as monitor_module
from coscribe.conversation.monitor import build_monitor_tools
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


async def test_a_real_command_s_matching_lines_come_and_its_end_stops_the_watch(
    tmp_path: Path,
) -> None:
    store = BackgroundTaskStore(tmp_path)
    task = BackgroundTask("real1", "t1", "python", "Export the decks", "running", "2026-12-09")
    store.save(task)
    script = (
        "import sys, time\n"
        "for line in ['working', 'Saved q1.pdf', 'working', 'Saved q2.pdf']:\n"
        "    print(line, flush=True); time.sleep(0.2)\n"
        "time.sleep(0.5)\n"
    )
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-c", script,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )  # fmt: skip
    background_tasks._LIVE["real1"] = (task, proc)
    supervisor = asyncio.create_task(background_tasks._supervise(store, task, proc, None, 30))
    told: list[tuple[str, str]] = []
    tool = _monitor(tmp_path, told)

    assert (await tool(task_id="real1", pattern="Saved"))["watching"] == "real1"
    await asyncio.wait_for(supervisor, timeout=20)
    await asyncio.sleep(0.1)

    printed = "\n".join(text for _, text in told)
    assert told and all(key == "monitor:real1" for key, _ in told)
    assert told[0][1].startswith(
        '[Background task output] "Export the decks" (task real1) printed:'
    )
    assert "Saved q1.pdf" in printed and "Saved q2.pdf" in printed
    assert "working" not in printed
    assert monitor_module._WATCHES.get("real1") is None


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
    assert "This watch has sent its 2 updates and stopped" in told[1][1]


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
