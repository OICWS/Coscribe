# ruff: noqa: E402
"""Web tests: Settings › Storage lists what Coscribe keeps, and clears only what it may."""

import json
import os
import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage

from coscribe.conversation import PreviewCleanup, preview_cleanup
from coscribe.tools import (
    BackgroundTask,
    BackgroundTaskStore,
    ScheduledRun,
    ScheduledTriggerStore,
    SubAgentTask,
    SubAgentTaskStore,
)
from coscribe.tools.bookkeeping import background_tasks, subagent_tasks
from coscribe.tools.bookkeeping.scheduled_tasks import create_trigger
from coscribe.web import storage as web_storage
from coscribe.web.routes.settings import storage as storage_routes

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _run_turn, _tool_call


@pytest.fixture
def app_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The desktop app's layout: the state folder and the rest inside one data folder."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(preview_cleanup, "_SETTLE", 0)
    (tmp_path / "state").mkdir()
    (tmp_path / "workspace").mkdir()
    return tmp_path


@pytest.fixture
def client(app_folder: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    model = FakeToolCallingChatModel(responses=[AIMessage(content="noted")] * 4)
    with _client_lg(app_folder, monkeypatch, model) as client:
        yield client


def _write(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def _size(client: Any, place: str) -> dict[str, Any]:
    answer: dict[str, Any] = client.get(f"/api/storage/{place}/size").json()
    return answer


def _clear(client: Any, place: str) -> Any:
    return client.post(f"/api/storage/{place}/clear")


def test_the_sizes_are_what_the_disk_holds(client: Any, app_folder: Path) -> None:
    state = app_folder / "state"
    made = {
        "script_output": [_write(state / "script-output" / "t1" / "a.txt", 11)],
        "scratch": [
            _write(state / "script-scratch" / "run" / "deep" / "b.py", 13),
            _write(state / "isolation-test-abc" / "secret.txt", 1),
        ],
        "python_packages": [_write(state / "script-env" / "lib" / "c.py", 17)],
        "code": [_write(state / "codex" / "home" / "session.jsonl", 19)],
        "old_logs": [_write(app_folder / "logs" / "coscribe-server.log.old", 23)],
        "logs": [_write(app_folder / "logs" / "coscribe-server.log", 29)],
        "browser_data": [_write(app_folder / "Partitions" / "browser" / "Cookies", 31)],
        "command_sandbox": [_write(state / "command-sandbox" / "commands" / "x.cmd", 37)],
        "other": [
            _write(state / "never-heard-of-it" / "x", 41),
            _write(app_folder / "GPUCache" / "data_0", 43),
        ],
    }
    # The person's own files are not Coscribe's storage.
    _write(app_folder / "workspace" / "report.docx", 10_000)

    listed = {p["id"]: p for p in client.get("/api/storage").json()["places"]}

    for place, files in made.items():
        assert listed[place]["exists"]
        found = _size(client, place)
        expected = {"size": sum(f.stat().st_size for f in files), "files": len(files)}
        assert {k: found[k] for k in expected} == expected, place
        assert not found["unreadable"] and not found["linked"]
    assert listed["script_output"]["folder"] == str(state / "script-output")
    everything = sum(_size(client, place)["size"] for place in listed)
    on_disk = sum(
        p.stat().st_size
        for p in app_folder.rglob("*")
        if p.is_file() and app_folder / "workspace" not in p.parents
    )
    assert everything == on_disk


def test_workspace_memory_is_counted_once_and_cannot_be_cleared(
    client: Any, app_folder: Path
) -> None:
    memory = app_folder / "state" / "workspace-memory"
    record = _write(memory / "workspace.json", 17)
    _write(app_folder / "workspace" / ".coscribe" / "memory" / "MEMORY.md", 29)
    _write(app_folder / "state" / "unrecognized", 3)

    listed = {p["id"]: p for p in client.get("/api/storage").json()["places"]}

    assert listed["workspace_memory"]["group"] == "shown"
    assert listed["workspace_memory"]["folder"] is None
    measured = _size(client, "workspace_memory")
    assert (measured["size"], measured["files"]) == (17, 1)
    assert _size(client, "other")["size"] == 3
    refused = _clear(client, "workspace_memory")
    assert (refused.status_code, refused.json()) == (400, {"error": "not_clearable"})
    assert record.stat().st_size == 17


def test_a_missing_folder_is_empty_not_an_error(client: Any) -> None:
    listed = {p["id"]: p for p in client.get("/api/storage").json()["places"]}

    assert not listed["libreoffice"]["exists"] and listed["libreoffice"]["folder"] is None
    assert _size(client, "libreoffice") == {
        "size": 0, "files": 0, "unreadable": False, "linked": False,
    }  # fmt: skip
    assert _clear(client, "script_output").json() == {"freed": 0, "files": 0, "left": 0}
    assert client.post("/api/storage/libreoffice/open").status_code == 404


def test_a_shared_parent_is_not_offered_for_memory_uploads_or_docs(
    client: Any, app_folder: Path
) -> None:
    state, workspace = app_folder / "state", app_folder / "workspace"
    _write(state / "unrecognized", 1)
    # A file in place of a directory must not offer a way to open its parent.
    _write(state / "workspace-memory", 1)
    _write(workspace / ".coscribe" / "uploads", 1)
    entries = []
    for name in ("plan", "notes"):
        _write(workspace / f"{name}.doc" / "versions" / "1.md", 1)
        entries.append({"location": str(workspace / f"{name}.md")})
    (state / "artifacts.json").write_text(json.dumps(entries), encoding="utf-8")

    listed = {p["id"]: p for p in client.get("/api/storage").json()["places"]}

    assert listed["other"]["folder"] == str(state)
    for place in ("workspace_memory", "uploads", "docs"):
        assert listed[place]["exists"] and listed[place]["folder"] is None


def test_a_folder_that_cannot_be_read_says_so(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = app_folder / "state" / "script-output"
    _write(root / "open" / "a.txt", 5)
    closed = _write(root / "closed" / "b.txt", 7).parent
    scandir = os.scandir

    def refuse(path: Any) -> Any:
        if Path(path) == closed:
            raise PermissionError("denied")
        return scandir(path)

    monkeypatch.setattr(web_storage.os, "scandir", refuse)

    found = _size(client, "script_output")

    assert (found["size"], found["unreadable"]) == (5, True)


def _link(path: Path, target: Path) -> None:
    try:
        path.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make links")


def test_workspace_memory_never_follows_a_link(client: Any, app_folder: Path) -> None:
    outside = _write(app_folder / "workspace" / "mine" / "note.json", 11)
    _link(app_folder / "state" / "workspace-memory", outside.parent)

    measured = _size(client, "workspace_memory")
    assert (measured["size"], measured["files"], measured["linked"]) == (0, 0, True)
    assert client.post("/api/storage/workspace_memory/open").status_code == 404


def test_a_link_is_never_counted_or_followed_by_a_clear(client: Any, app_folder: Path) -> None:
    outside = _write(app_folder / "workspace" / "mine" / "report.docx", 100)
    scratch = app_folder / "state" / "script-scratch"
    _write(scratch / "run" / "a.txt", 3)
    _link(scratch / "run" / "to-mine", outside.parent)
    _link(scratch / "straight", outside.parent)
    _link(app_folder / "state" / "script-output", outside.parent)

    assert _size(client, "scratch")["size"] == 3
    whole = _size(client, "script_output")
    assert (whole["size"], whole["linked"]) == (0, True)
    assert _clear(client, "scratch").json()["freed"] == 3
    assert _clear(client, "script_output").json()["files"] == 0

    assert outside.read_bytes() == b"x" * 100
    assert [p.name for p in (scratch / "run").iterdir()] == ["to-mine"]


def test_a_clear_says_what_it_freed_and_keeps_the_folder(client: Any, app_folder: Path) -> None:
    root = app_folder / "state" / "script-output"
    _write(root / "t1" / "a.txt", 11)
    _write(root / "t2" / "b.txt", 13)
    kept = _write(app_folder / "state" / "audit-kept.txt", 1)

    assert _clear(client, "script_output").json() == {"freed": 24, "files": 2, "left": 0}

    assert root.is_dir() and not [p for p in root.rglob("*") if p.is_file()]
    assert kept.exists()
    last = (app_folder / "state" / "audit.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    assert json.loads(last)["tool_name"] == "storage_clear_script_output"


def test_what_another_program_holds_is_reported_as_left(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = _write(app_folder / "logs" / "coscribe-server.log.old", 9)
    _write(app_folder / "state" / "turns.1.jsonl", 4)
    unlink = Path.unlink

    def refuse(self: Path, missing_ok: bool = False) -> None:
        if self == held:
            raise PermissionError("in use")
        unlink(self, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)

    assert _clear(client, "old_logs").json() == {"freed": 4, "files": 1, "left": 1}


def test_only_what_may_be_cleared_is(client: Any) -> None:
    for place in web_storage.PLACES:
        if place.group != "clear":
            assert _clear(client, place.id).status_code == 400, place.id
    assert _clear(client, "nonsense").status_code == 404


def test_a_clear_is_refused_while_a_chat_is_at_work(
    app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = _write(app_folder / "state" / "script-output" / "t1" / "a.txt", 11)
    call = _tool_call("c1", "Write", {"path": "a.txt", "content": "hi"})
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    with (
        _client_lg(app_folder, monkeypatch, model) as client,
        client.websocket_connect("/ws/busy") as ws,
    ):
        ws.receive_json()  # state
        ws.receive_json()  # history
        ws.send_json({"type": "user_message", "text": "write hi"})
        card = _receive_until(ws, "approval_required")[-1]

        refused = _clear(client, "script_output")
        assert (refused.status_code, refused.json()) == (409, {"error": "at_work"})
        assert output.exists()

        ws.send_json({"type": "approval_response", "id": card["id"], "approved": False})
        _receive_until(ws, "tasks_changed")
        assert _clear(client, "script_output").status_code == 200
        assert not output.exists()


@pytest.mark.parametrize("what", ["background", "agent", "scheduled"])
def test_a_clear_is_refused_while_something_runs_in_the_background(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch, what: str
) -> None:
    state = app_folder / "state"
    kept = _write(state / "script-scratch" / "run" / "a.txt", 3)
    if what == "background":
        task = BackgroundTask.from_dict(
            {"task_id": "b1", "thread_id": "t1", "language": "python", "description": "d",
             "status": "running", "started_at": "2026-12-20T10:00:00"}
        )  # fmt: skip
        BackgroundTaskStore(state).save(task)
        monkeypatch.setitem(background_tasks._LIVE, "b1", (task, object()))
    elif what == "agent":
        # The conversation that started it can have finished its own turn.
        agent = SubAgentTask("a1", "t1", "", "look", "", "d", "running", "2026-12-20T10:00:00")
        SubAgentTaskStore(state).save(agent)
        monkeypatch.setitem(subagent_tasks._RUNNING, "a1", cast(Any, object()))
    else:
        store = ScheduledTriggerStore(state)
        trigger = create_trigger(store, name="t", kind="manual", at="", prompt="p")
        trigger.runs.append(ScheduledRun("r1", "scheduled-t-r1", "2026-12-20T10:00:00", "manual"))
        store.save(trigger)

    assert _clear(client, "scratch").json() == {"error": "at_work"}
    assert kept.exists()


def test_what_starts_after_the_look_is_not_removed(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A conversation writes to its one folder again, and a script to a file it had."""
    scratch = app_folder / "state" / "script-scratch"
    _write(scratch / "run" / "a.txt", 3)
    again = _write(scratch / "run" / "again.txt", 3)

    def starts_now(_pages: Any) -> bool:
        _write(scratch / "run" / "b.txt", 5)
        _write(again, 7)
        return False

    monkeypatch.setattr(storage_routes._Pages, "_at_work", starts_now)

    assert _clear(client, "scratch").json()["freed"] == 3
    assert {p.name for p in (scratch / "run").iterdir()} == {"again.txt", "b.txt"}


def test_clearing_previews_keeps_those_a_chat_shows(
    app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def picture() -> Path:
        path = _write(app_folder / "state" / "previews" / f"{uuid4().hex}.png", 7)
        then = time.time() - 3 * 24 * 60 * 60
        os.utime(path, (then, then))
        return path

    shown, unused = picture(), picture()
    model = FakeToolCallingChatModel(responses=[AIMessage(content=f"Drawn: {shown.name}")])
    with _client_lg(app_folder, monkeypatch, model) as client:
        _run_turn(client, "t1", "draw it", accept_edits=False)

        assert _clear(client, "previews").json() == {"freed": 7, "files": 1, "left": 0}
        assert shown.exists() and not unused.exists()

        # A record that can't be read could name any of them.
        another = picture()
        _write(app_folder / "state" / "subagent_tasks" / "a.json", 3)
        refused = _clear(client, "previews")
        assert (refused.status_code, refused.json()) == (409, {"error": "cannot_tell"})
        assert another.exists()


def test_nothing_the_page_gets_holds_a_keys_content(client: Any, app_folder: Path) -> None:
    (app_folder / "state" / "secrets.json").write_text('{"TOKEN": "s3cret-value"}')

    listed = client.get("/api/storage").text + client.get("/api/storage/keys/size").text

    assert "s3cret-value" not in listed and "TOKEN" not in listed
    assert _size(client, "keys")["size"] == 25


def test_opening_a_place_opens_only_its_folder(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(storage_routes, "open_in_os", lambda path, reveal: opened.append(path))
    output = _write(app_folder / "state" / "script-output" / "t1" / "a.txt", 1).parent.parent

    assert client.post("/api/storage/script_output/open").status_code == 200
    assert client.post("/api/storage/nonsense/open").status_code == 404
    assert opened == [output]


def test_a_docs_side_folder_is_sized_and_never_offered(client: Any, app_folder: Path) -> None:
    doc = app_folder / "workspace" / "plan.md"
    doc.write_text("# Plan")
    side = _write(app_folder / "workspace" / "plan.doc" / "versions" / "1.md", 15)
    _write(app_folder / "workspace" / "not-coscribes.doc" / "x", 99)
    entries = [{"id": "a", "location": str(doc)}, {"id": "b", "location": 3}, "broken"]
    (app_folder / "state" / "artifacts.json").write_text(json.dumps(entries))

    assert _size(client, "docs")["size"] == 15
    assert _clear(client, "docs").status_code == 400
    assert side.exists()


def test_uploads_show_who_uses_them_and_go_to_the_recycle_bin(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = app_folder / "workspace"
    folder = root / ".coscribe" / "uploads" / "data"
    used, planned, unused = (_write(folder / n, 5) for n in ("预算.xlsx", "weekly.csv", "old.csv"))
    _run_turn(client, "t1", f"Read {used.relative_to(root)}", accept_edits=False)
    create_trigger(
        ScheduledTriggerStore(app_folder / "state"),
        name="Monday",
        kind="manual",
        at="",
        prompt="Read weekly.csv",
    )
    binned: list[str] = []

    def send(path: str) -> None:
        binned.append(path)
        os.unlink(path)

    monkeypatch.setattr("send2trash.send2trash", send)

    files = {f["name"]: f for f in client.get("/api/storage-uploads").json()["files"]}

    assert {n: (f["chats"], f["tasks"]) for n, f in files.items()} == {
        "预算.xlsx": (["t1"], []),
        "weekly.csv": ([], ["Monday"]),
        "old.csv": ([], []),
    }
    pick = [{k: files[n][k] for k in ("path", "size", "modified")} for n in ("old.csv",)]
    # A file changed since the list, and one that is no upload, stay.
    changed = {k: files["weekly.csv"][k] for k in ("path", "size", "modified")}
    mine = _write(root / "mine.docx", 5)
    stranger = {"path": str(mine), "size": 5, "modified": mine.stat().st_mtime_ns // 1_000_000}
    planned.write_bytes(b"123456")
    answer = client.post("/api/storage-uploads/recycle", json={"files": [*pick, changed, stranger]})

    assert answer.json() == {"freed": 5, "files": 1, "left": 2}
    assert binned == [str(unused)]
    assert planned.exists() and used.exists() and mine.exists()
    assert _clear(client, "uploads").status_code == 400


def test_uploads_are_not_offered_when_the_chats_cannot_be_read(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(app_folder / "workspace" / ".coscribe" / "uploads" / "data" / "a.csv", 5)

    async def broken(_saver: Any) -> Any:
        raise OSError("damaged")
        yield

    monkeypatch.setattr(PreviewCleanup, "stored_conversations", broken)

    answer = client.get("/api/storage-uploads")

    assert (answer.status_code, answer.json()) == (409, {"error": "cannot_tell"})


def test_previews_stay_while_a_chat_is_being_copied(client: Any, app_folder: Path) -> None:
    unused = _write(app_folder / "state" / "previews" / f"{'a' * 32}.png", 5)
    os.utime(unused, (0, 0))

    with preview_cleanup.copies.one():
        answer = _clear(client, "previews")
    assert (answer.status_code, answer.json()) == (409, {"error": "at_work"})
    assert unused.exists()

    assert _clear(client, "previews").json() == {"freed": 5, "files": 1, "left": 0}


def test_a_script_of_another_process_counts_and_its_record_stays(
    client: Any, app_folder: Path
) -> None:
    state = app_folder / "state"
    kept = _write(state / "script-scratch" / "run" / "a.txt", 3)
    task = {
        "task_id": "b1", "thread_id": "t1", "language": "python", "description": "d",
        "status": "running", "started_at": "2026-12-20T10:00:00",
    }  # fmt: skip
    BackgroundTaskStore(state).save(BackgroundTask.from_dict(task))
    record = BackgroundTaskStore(state).root / "b1.json"
    before = record.read_bytes()

    assert _clear(client, "scratch").json() == {"error": "at_work"}
    assert kept.exists() and record.read_bytes() == before

    long_ago = time.time() - 25 * 60 * 60
    os.utime(record, (long_ago, long_ago))
    log = BackgroundTaskStore(state).log_path("b1")
    log.write_text("still going")
    assert _clear(client, "scratch").json() == {"error": "at_work"}

    os.utime(log, (long_ago, long_ago))
    assert _clear(client, "scratch").json() == {"freed": 3, "files": 1, "left": 0}


@pytest.mark.parametrize("where", ["my-skills", "script-scratch/skills", "unknown/skills"])
def test_a_folder_a_setting_puts_in_the_state_folder_counts_once_and_stays(
    app_folder: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    state = app_folder / "state"
    skill = _write(state / where / "report" / "SKILL.md", 223)
    _write(state / "script-scratch" / "run" / "a.txt", 3)
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])
    with _client_lg(app_folder, monkeypatch, model, skills_dir=state / where) as client:
        assert _size(client, "skills")["size"] == 223
        places = [p["id"] for p in client.get("/api/storage").json()["places"]]
        everything = sum(_size(client, place)["size"] for place in places)
        on_disk = sum(
            p.stat().st_size
            for p in app_folder.rglob("*")
            if p.is_file() and app_folder / "workspace" not in p.parents
        )
        assert everything == on_disk
        assert _clear(client, "scratch").json() == {"freed": 3, "files": 1, "left": 0}
    assert skill.exists()


def test_an_upload_that_changes_while_others_are_recycled_stays(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = app_folder / "workspace" / ".coscribe" / "uploads" / "data"
    first, second = _write(folder / "a.csv", 5), _write(folder / "b.csv", 5)

    def send(path: str) -> None:
        os.unlink(path)
        second.write_bytes(b"new contents")

    monkeypatch.setattr("send2trash.send2trash", send)
    listed = {f["name"]: f for f in client.get("/api/storage-uploads").json()["files"]}
    pick = [{k: listed[n][k] for k in ("path", "size", "modified")} for n in ("a.csv", "b.csv")]

    answer = client.post("/api/storage-uploads/recycle", json={"files": pick})

    assert answer.json() == {"freed": 5, "files": 1, "left": 1}
    assert not first.exists() and second.read_bytes() == b"new contents"


def test_an_uploaded_doc_is_offered_whole_and_counted_once(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploads = app_folder / "workspace" / ".coscribe" / "uploads"
    doc = _write(uploads / "documents" / "plan.md", 5)
    version = _write(uploads / "documents" / "plan.doc" / "versions" / "1.md", 7)
    entry = [{"location": str(doc), "id": "d1"}]
    (app_folder / "state" / "artifacts.json").write_text(json.dumps(entry))
    monkeypatch.setattr("send2trash.send2trash", _gone)

    assert _size(client, "uploads")["size"] == 5 and _size(client, "docs")["size"] == 7
    listed = client.get("/api/storage-uploads").json()["files"]
    assert [f["name"] for f in listed] == ["plan.md"]

    pick = [{k: listed[0][k] for k in ("path", "size", "modified")}]
    answer = client.post("/api/storage-uploads/recycle", json={"files": pick})
    assert answer.json()["files"] == 1
    assert not doc.exists() and not version.exists()


def _gone(path: str) -> None:
    if os.path.isdir(path):
        shutil.rmtree(path)
    else:
        os.unlink(path)


@pytest.mark.parametrize("record", ["background_tasks/b1.json", "scheduled_tasks/t1.json"])
def test_a_record_that_cannot_be_read_stops_a_clear(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch, record: str
) -> None:
    state = app_folder / "state"
    kept = _write(state / "script-scratch" / "run" / "a.txt", 3)
    closed = _write(state / record, 9)
    real = Path.read_text

    def refuse(self: Path, *args: Any, **kwargs: Any) -> str:
        if self == closed:
            raise PermissionError("denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", refuse)

    answer = _clear(client, "scratch")
    assert (answer.status_code, answer.json()) == (409, {"error": "cannot_tell"})
    assert kept.exists() and closed.read_bytes() == b"x" * 9


def test_a_damaged_record_stops_a_clear_for_a_day_only(client: Any, app_folder: Path) -> None:
    state = app_folder / "state"
    _write(state / "script-scratch" / "run" / "a.txt", 3)
    damaged = _write(state / "background_tasks" / "b1.json", 9)
    assert _clear(client, "scratch").json() == {"error": "at_work"}

    long_ago = time.time() - 25 * 60 * 60
    os.utime(damaged, (long_ago, long_ago))
    assert _clear(client, "scratch").json()["files"] == 1


@pytest.mark.parametrize("folder", ["background_tasks", "scheduled_tasks", "subagent_tasks"])
def test_a_folder_of_records_that_cannot_be_read_stops_a_clear(
    client: Any, app_folder: Path, monkeypatch: pytest.MonkeyPatch, folder: str
) -> None:
    state = app_folder / "state"
    kept = _write(state / "script-scratch" / "run" / "a.txt", 3)
    closed = state / folder
    closed.mkdir(exist_ok=True)
    scandir = os.scandir

    def refuse(path: Any = ".") -> Any:
        if Path(path) == closed:
            raise PermissionError("denied")
        return scandir(path)

    monkeypatch.setattr(os, "scandir", refuse)

    answer = _clear(client, "scratch")
    assert (answer.status_code, answer.json()) == (409, {"error": "cannot_tell"})
    assert kept.exists()
