import concurrent.futures
import json
from pathlib import Path

import pytest

from coscribe.runtime import get_tool_metadata
from coscribe.tools.bookkeeping.tasks import TaskToolkit, build_task_tools


def _tools_by_name(thread_id: str, state_dir: Path) -> dict[str, object]:
    return {tool.__name__: tool for tool in build_task_tools(thread_id, state_dir)}  # type: ignore[attr-defined]


def test_create_then_list(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)

    created = tools["TaskCreate"](content="read config.py")

    assert created == {"id": "1", "content": "read config.py", "status": "pending"}
    assert tools["TaskList"]() == [created]


def test_create_assigns_increasing_ids(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)

    first = tools["TaskCreate"](content="first")
    second = tools["TaskCreate"](content="second")

    assert (first["id"], second["id"]) == ("1", "2")


def test_update_changes_status(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)
    task = tools["TaskCreate"](content="read config.py")

    updated = tools["TaskUpdate"](task_id=task["id"], status="in_progress")

    assert updated["status"] == "in_progress"
    assert tools["TaskList"]()[0]["status"] == "in_progress"


def test_a_task_made_after_every_task_is_done_starts_a_new_list(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)
    old = tools["TaskCreate"](content="write the report")
    tools["TaskUpdate"](task_id=old["id"], status="completed")

    new = tools["TaskCreate"](content="email the team")

    assert tools["TaskList"]() == [new]
    assert new["id"] == "2"
    with pytest.raises(KeyError):
        tools["TaskUpdate"](task_id=old["id"], status="in_progress")


def test_a_task_made_while_one_is_open_joins_the_list(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)
    done = tools["TaskCreate"](content="read")
    tools["TaskCreate"](content="write")
    tools["TaskUpdate"](task_id=done["id"], status="completed")

    tools["TaskCreate"](content="send")

    assert [t["content"] for t in tools["TaskList"]()] == ["read", "write", "send"]


def test_update_unknown_id_raises(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)

    with pytest.raises(KeyError):
        tools["TaskUpdate"](task_id="does-not-exist", status="completed")


def test_update_invalid_status_raises(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)
    task = tools["TaskCreate"](content="read config.py")

    with pytest.raises(ValueError, match="status must be one of"):
        tools["TaskUpdate"](task_id=task["id"], status="done")


def test_all_task_tools_are_low_risk_no_approval(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)

    for name in ("TaskCreate", "TaskUpdate", "TaskList"):
        metadata = get_tool_metadata(tools[name])
        assert metadata.risk_category == "READ"
        assert metadata.requires_approval is False


def test_tasks_persist_and_resume_across_toolkit_instances(tmp_path: Path) -> None:
    first_session = _tools_by_name("thread-1", tmp_path)
    first_session["TaskCreate"](content="read config.py")

    second_session = _tools_by_name("thread-1", tmp_path)

    assert second_session["TaskList"]() == [
        {"id": "1", "content": "read config.py", "status": "pending"}
    ]


def test_concurrent_task_create_calls_do_not_corrupt_the_state_file(tmp_path: Path) -> None:
    """Regression test for a real, live-hit bug: TaskCreate is
    risk_category="READ" (deliberately ungated, see build_task_tools'
    docstring), so LangGraph dispatches several TaskCreate calls from
    one AIMessage fully concurrently -- no approval-gate serialization
    slows them down the way it does for write_xlsx. TaskToolkit._save()
    used a *fixed* `.with_suffix(".tmp")` name for every save, so two
    threads racing os.replace() meant whichever lost found its own .tmp
    already consumed by the other's: "FileNotFoundError: [Errno 2] No
    such file or directory: '....tasks.tmp' -> '....tasks.json'". Fixed
    via tools/_file_locks.py's per-path lock in _save(); this drives 8
    concurrent TaskCreate calls and asserts all 8 survive with valid
    JSON on disk."""
    tools = _tools_by_name("thread-1", tmp_path)

    def create(i: int) -> dict[str, object]:
        return tools["TaskCreate"](content=f"task {i}")  # type: ignore[operator]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(create, range(8)))

    assert {r["id"] for r in results} == {str(i) for i in range(1, 9)}  # type: ignore[index]
    state_file = tmp_path / "thread-1.tasks.json"
    on_disk = json.loads(state_file.read_text(encoding="utf-8"))
    assert len(on_disk["tasks"]) == 8


def test_different_threads_have_independent_task_lists(tmp_path: Path) -> None:
    thread_a = _tools_by_name("thread-a", tmp_path)
    thread_b = _tools_by_name("thread-b", tmp_path)

    thread_a["TaskCreate"](content="only in thread a")

    assert len(thread_a["TaskList"]()) == 1
    assert thread_b["TaskList"]() == []


def test_save_retries_a_replace_that_windows_refuses_for_a_moment(tmp_path, monkeypatch):
    from coscribe.tools import _file_locks

    real_replace = _file_locks.os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("access denied")
        real_replace(src, dst)

    monkeypatch.setattr(_file_locks.sys, "platform", "win32")
    monkeypatch.setattr(_file_locks.time, "sleep", lambda _s: None)
    monkeypatch.setattr(_file_locks.os, "replace", flaky)
    src = tmp_path / "a.tmp"
    src.write_text("x")
    _file_locks.replace_with_retry(src, tmp_path / "a.json")
    assert calls["n"] == 3
    assert (tmp_path / "a.json").read_text() == "x"


def test_a_read_waits_out_a_replace_that_windows_refuses_for_a_moment(tmp_path, monkeypatch):
    from pathlib import Path

    from coscribe.tools import _file_locks

    real_read = Path.read_text
    calls = {"n": 0}

    def flaky(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("being replaced")
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(_file_locks.sys, "platform", "win32")
    monkeypatch.setattr(_file_locks.time, "sleep", lambda _s: None)
    monkeypatch.setattr(Path, "read_text", flaky)
    (tmp_path / "a.json").write_bytes(b"x")
    assert _file_locks.read_text_with_retry(tmp_path / "a.json") == "x"
    assert calls["n"] == 3


def test_a_permission_error_off_windows_is_not_retried(tmp_path, monkeypatch):
    import pytest

    from coscribe.tools import _file_locks

    def refuse(src, dst):
        raise PermissionError("access denied")

    monkeypatch.setattr(_file_locks.sys, "platform", "linux")
    monkeypatch.setattr(_file_locks.os, "replace", refuse)
    with pytest.raises(PermissionError):
        _file_locks.replace_with_retry(tmp_path / "a.tmp", tmp_path / "a.json")


def test_replace_keeps_ids_and_statuses_in_the_given_order(tmp_path: Path) -> None:
    toolkit = TaskToolkit("thread-1", tmp_path)
    for step in ("one", "two", "three"):
        toolkit.create(step)
    toolkit.update("1", "completed")

    result = toolkit.replace(
        [
            {"id": "3", "content": "three, reworded"},
            {"content": "new"},
            {"id": "1", "content": "one"},
        ]
    )

    assert result == [
        {"id": "3", "content": "three, reworded", "status": "pending"},
        {"id": "4", "content": "new", "status": "pending"},
        {"id": "1", "content": "one", "status": "completed"},
    ]
    assert toolkit.list_tasks() == result


def test_replace_drops_blank_steps_and_treats_an_unknown_id_as_new(tmp_path: Path) -> None:
    toolkit = TaskToolkit("thread-1", tmp_path)
    toolkit.create("one")

    result = toolkit.replace([{"id": "9", "content": "made up"}, {"content": "   "}])

    assert result == [{"id": "2", "content": "made up", "status": "pending"}]


def test_a_tool_sees_what_another_instance_wrote(tmp_path: Path) -> None:
    tools = _tools_by_name("thread-1", tmp_path)
    tools["TaskCreate"](content="one")
    tools["TaskCreate"](content="two")

    TaskToolkit("thread-1", tmp_path).replace([{"id": "2", "content": "two"}])
    created = tools["TaskCreate"](content="three")

    assert created["id"] == "3"
    assert [task["content"] for task in tools["TaskList"]()] == ["two", "three"]


def test_a_removed_tasks_id_is_never_given_to_a_new_one(tmp_path: Path) -> None:
    toolkit = TaskToolkit("thread-1", tmp_path)
    for step in ("one", "two", "three"):
        toolkit.create(step)
    toolkit.replace([{"id": "1", "content": "one"}, {"id": "2", "content": "two"}])

    assert toolkit.create("four")["id"] == "4"
    with pytest.raises(KeyError):
        toolkit.update("3", "completed")


def test_a_list_written_before_the_next_id_was_kept_still_loads(tmp_path: Path) -> None:
    (tmp_path / "thread-1.tasks.json").write_text(
        json.dumps([{"id": "2", "content": "two", "status": "pending"}]), encoding="utf-8"
    )
    toolkit = TaskToolkit("thread-1", tmp_path)

    assert toolkit.list_tasks()[0]["content"] == "two"
    assert toolkit.create("three")["id"] == "3"


@pytest.mark.parametrize("name", ["", "a/b", "a\\b", "bad:name", "end."])
def test_task_store_refuses_invalid_thread_names(tmp_path: Path, name: str) -> None:
    from coscribe.thread_paths import InvalidThreadId

    with pytest.raises(InvalidThreadId):
        TaskToolkit(name, tmp_path)
    assert not list(tmp_path.iterdir())


def test_task_store_rejects_a_redirected_thread_file(tmp_path: Path) -> None:
    from coscribe.thread_paths import InvalidThreadId

    state = tmp_path / "state"
    state.mkdir()
    other = tmp_path / "other.json"
    other.write_text("[]", encoding="utf-8")
    try:
        (state / "sample.tasks.json").symlink_to(other)
    except OSError:
        pytest.skip("file links unavailable")
    with pytest.raises(InvalidThreadId):
        TaskToolkit("sample", state)
