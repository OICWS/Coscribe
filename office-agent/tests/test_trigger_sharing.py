"""A short Windows sharing denial retries only the trigger file operation."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from coscribe import state_files
from coscribe.tools import ScheduledTriggerStore, create_trigger


@pytest.fixture
def saved(tmp_path: Path):
    store = ScheduledTriggerStore(tmp_path)
    task = create_trigger(store, name="Review", kind="manual", at="", prompt="Read")
    _, run, _ = store.start_run(task.trigger_id, "manual")
    store.record_evidence(task.trigger_id, run.run_id, pdf_insert={"receipt": "original"})
    return store, task.trigger_id, run.run_id


@pytest.mark.parametrize("operation", ["load", "list", "replace"])
@pytest.mark.parametrize("denials", [0, 1, 5])
def test_trigger_sharing(saved, operation, denials, monkeypatch):
    store, task_id, run_id = saved
    path = store.root / f"{task_id}.json"
    before = path.read_bytes()
    calls = 0
    original = os.replace if operation == "replace" else Path.read_text

    def sometimes_busy(*args, **kwargs):
        nonlocal calls
        target = args[1] if operation == "replace" else args[0]
        if target == path:
            calls += 1
            if calls <= denials:
                raise PermissionError("busy")
        return original(*args, **kwargs)

    def perform():
        if operation == "replace":
            store.record_evidence(task_id, run_id, token_cap=700)
        elif operation == "load":
            assert store.load(task_id).find_run(run_id).pdf_insert == {"receipt": "original"}
        else:
            assert [task.trigger_id for task in store.list_all()] == [task_id]

    with monkeypatch.context() as patch:
        patch.setattr(state_files, "sys", SimpleNamespace(platform="win32"))
        if operation == "replace":
            patch.setattr(os, "replace", sometimes_busy)
        else:
            patch.setattr(Path, "read_text", sometimes_busy)
        if denials == 5:
            with pytest.raises(PermissionError):
                perform()
        else:
            perform()
    assert calls == min(denials + 1, 5)
    task = store.load(task_id)
    assert len(task.runs) == 1
    assert task.runs[0].pdf_insert == {"receipt": "original"}
    if operation == "replace" and denials < 5:
        assert task.runs[0].token_cap == 700
    else:
        assert path.read_bytes() == before


def test_bad_trigger_json_is_reported_once(saved, monkeypatch):
    store, task_id, _ = saved
    path = store.root / f"{task_id}.json"
    path.write_text("{", encoding="utf-8")
    original = Path.read_text
    reads = []

    def read(file, **kwargs):
        reads.append(file)
        return original(file, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    for check in (store.list_all, lambda: store.load(task_id)):
        reads.clear()
        with pytest.raises(json.JSONDecodeError):
            check()
        assert reads == [path]


def test_polling_sees_complete_revisions(saved, tmp_path: Path):
    writer, task_id, run_id = saved
    reader = ScheduledTriggerStore(tmp_path)
    writer.record_evidence(task_id, run_id, token_cap=1, versions=[1])

    def update():
        for i in range(2, 12):
            writer.record_evidence(task_id, run_id, token_cap=i, versions=[i])

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(update)
        for _ in range(10):
            (task,) = reader.list_all()
            (run,) = task.runs
            assert run.versions == [run.token_cap]
            assert run.pdf_insert == {"receipt": "original"}
        future.result()
    assert reader.load(task_id).runs[0].token_cap == 11
