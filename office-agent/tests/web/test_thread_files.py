# ruff: noqa: E402
"""Web tests: the thread-files service without the app."""

import json
import os
from pathlib import Path

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")


from langchain_core.messages import AIMessage

from coscribe.runtime import DEFAULT_ENVIRONMENT, Environments
from coscribe.tools import TaskToolkit
from coscribe.web.thread_files import ThreadFiles
from tests.environment_helpers import in_environment

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _run_turn,
    _settings,
    _tool_call,
)


def test_a_conversations_folders_are_its_environments(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    files = ThreadFiles(settings)
    in_environment(settings.state_dir, "t1", folders=[str(tmp_path)])

    assert files.folders_of("t1") == [str(tmp_path)]
    assert files.resolve_folders("t1") == [tmp_path]
    assert files.folders_of("other") == []
    # Only a scheduled run keeps folders of its own.
    files.write_workspace_sidecar("t1", [str(tmp_path / "x")])
    assert not files.workspace_sidecar_path("t1").exists()


def test_a_scheduled_runs_sidecar_round_trips_and_reads_one_from_before_multi_folder(
    tmp_path: Path,
) -> None:
    files = ThreadFiles(_settings(tmp_path))
    files.write_workspace_sidecar("scheduled-x-r1", [str(tmp_path / "a"), str(tmp_path / "b")])
    assert files.folders_of("scheduled-x-r1") == [str(tmp_path / "a"), str(tmp_path / "b")]
    files.write_workspace_sidecar("scheduled-x-r1", [])
    assert not files.workspace_sidecar_path("scheduled-x-r1").exists()

    files.workspace_sidecar_path("t_old").write_text(str(tmp_path / "old"), encoding="utf-8")
    assert files.legacy_folders("t_old") == [str(tmp_path / "old")]


def test_thread_files_open_a_scheduled_run_in_its_tasks_environments_folders(
    tmp_path: Path,
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import (
        ScheduledTriggerStore,
        create_trigger,
        run_thread_id,
    )

    settings = _settings(tmp_path)
    folder = tmp_path / "task-folder"
    folder.mkdir()
    env = Environments(settings.state_dir).create({"name": "T", "folders": [str(folder)]}, set())
    task = create_trigger(
        ScheduledTriggerStore(settings.state_dir),
        name="t",
        kind="manual",
        at="",
        prompt="p",
        environment=env["id"],
    )
    files = ThreadFiles(settings)
    thread_id = run_thread_id(task.trigger_id, "r1")

    assert files.resolve_folders(thread_id) == [folder]
    assert files.folders_of(thread_id) == [str(folder)]


def test_thread_files_delete_every_file_of_a_thread_and_no_other(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    files = ThreadFiles(settings)
    env_id = in_environment(settings.state_dir, "t1")
    Environments(settings.state_dir).assign("t2", env_id)
    files.title_sidecar_path("t1").write_text("Renamed", encoding="utf-8")
    (settings.state_dir / "t1.tasks.json").write_text("[]", encoding="utf-8")

    files.delete("t1")

    assert Environments(settings.state_dir).environment_of("t1") == "default"
    assert not files.title_sidecar_path("t1").exists()
    assert not (settings.state_dir / "t1.tasks.json").exists()
    assert Environments(settings.state_dir).environment_of("t2") == env_id


def test_fork_and_delete_keep_the_existing_quoted_task_filename(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    files = ThreadFiles(settings)
    source = TaskToolkit("report @1", settings.state_dir)
    task = source.create("Prepare the report")
    assert (settings.state_dir / "report%20%401.tasks.json").is_file()

    files.copy_for_fork("report @1", "report @2", "Second draft")
    files.delete("report @1")

    assert source.list_tasks() == []
    assert TaskToolkit("report @2", settings.state_dir).list_tasks() == [task]


def test_a_task_saved_with_a_folder_moves_into_an_environment_with_it(tmp_path: Path) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore, create_trigger
    from coscribe.web.environment_migration import _migrate_scheduled_tasks

    settings = _settings(tmp_path)
    folder = tmp_path / "reports"
    folder.mkdir()
    store = ScheduledTriggerStore(settings.state_dir)
    tasks = [create_trigger(store, name=n, kind="manual", at="", prompt="p") for n in "AB"]
    for task in tasks:
        raw = {**task.to_dict(), "workspace": str(folder)}
        raw.pop("environment")
        (store.root / f"{task.trigger_id}.json").write_text(json.dumps(raw), encoding="utf-8")

    _migrate_scheduled_tasks(settings)

    first, second = (store.load(t.trigger_id) for t in tasks)
    assert first is not None and second is not None
    assert first.environment == second.environment != DEFAULT_ENVIRONMENT
    assert first.legacy_workspace is None and "workspace" not in first.to_dict()
    environment = Environments(settings.state_dir).get(first.environment)
    assert environment is not None and environment["folders"] == [str(folder)]


def _writes(*files: tuple[str, str]) -> AIMessage:
    calls = [
        _tool_call(f"w{i}", "Write", {"path": path, "content": content})
        for i, (path, content) in enumerate(files)
    ]
    return AIMessage(content="", tool_calls=calls)


_UPLOAD_NOTE = "\n\n(Attached files, now in the workspace: .coscribe/uploads/documents/{})"


def test_deleting_a_chat_can_move_the_files_it_alone_made_or_was_given_to_the_recycle_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "workspace"
    uploads = project / ".coscribe" / "uploads" / "documents"
    uploads.mkdir(parents=True)
    for name in ("brief.txt", "shared.txt"):
        (uploads / name).write_text(name, encoding="utf-8")
    # The person's own file, which the chat changes, and one they mention without uploading.
    (project / "budget.md").write_text("old\nlines\n", encoding="utf-8")
    trashed: list[str] = []
    monkeypatch.setattr("send2trash.send2trash", lambda path: trashed.append(path))
    fake_model = FakeToolCallingChatModel(
        responses=[
            _writes(
                ("deck.pptx", "x"),
                ("notes.md", "# Notes"),
                ("budget.md", "new"),
                ("later.md", "x"),
                ("read-elsewhere.md", "x"),
            ),
            AIMessage(content="done"),
            AIMessage(content="done"),
            AIMessage(
                content="",
                tool_calls=[_tool_call("r1", "Read", {"path": "read-elsewhere.md"})],
            ),
            AIMessage(content="done"),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_mine", "Make things" + _UPLOAD_NOTE.format("brief.txt"))
        _run_turn(client, "t_other", "Look" + _UPLOAD_NOTE.format("shared.txt"))
        _run_turn(client, "t_mine", "And this" + _UPLOAD_NOTE.format("shared.txt"))
        # Changed after the chat last ran: someone else's now.
        later = project / "later.md"
        os.utime(later, (later.stat().st_atime, later.stat().st_mtime + 3600))

        listed = client.get("/api/threads/t_mine/own-files").json()["files"]
        response = client.delete("/api/threads/t_mine", params={"files": "trash"})
        kept = client.delete("/api/threads/t_other")
        artifacts = client.get("/api/artifacts").json()

    assert {f["name"]: f["origin"] for f in listed} == {
        "deck.pptx": "created",
        "notes.md": "created",
        "brief.txt": "uploaded",
    }
    assert response.status_code == 200
    assert sorted(response.json()["trashed"]) == sorted(f["absolute_path"] for f in listed)
    assert sorted(trashed) == sorted(f["absolute_path"] for f in listed)
    # Deleted without its files, a chat leaves them; its Artifacts entry goes with a trashed one.
    assert kept.json() == {"deleted": "t_other", "trashed": []}
    assert [a["name"] for a in artifacts] == []


def test_a_file_is_not_the_chats_when_a_fork_has_it_or_it_was_there_before_the_chat(
    tmp_path: Path,
) -> None:
    from datetime import datetime, timedelta

    from coscribe.conversation.chat_files import file_key, own_files

    def entry(name: str, **extra: object) -> dict[str, object]:
        path = tmp_path / name
        path.write_text("x", encoding="utf-8")
        return {"path": name, "absolute_path": str(path), "name": name, "exists": True, **extra}

    activity = {
        "outputs": [
            entry("made.md", action="created"),
            entry("forked.md", action="created", inherited=True),
            entry("shared.md", action="created"),
            entry("gone.md", action="created", exists=False),
        ],
        "attachments": [entry("mentioned.txt")],
    }
    now = datetime.now()
    elsewhere = {file_key(str(tmp_path / "shared.md"))}

    found = own_files(activity, started=now - timedelta(hours=1), last_run=now, elsewhere=elsewhere)
    assert [f["name"] for f in found] == ["made.md"]
    # On a system that keeps a creation time, a file older than the chat was the person's.
    if hasattr(os.stat(tmp_path / "made.md"), "st_birthtime") or os.name == "nt":
        later = own_files(activity, started=now + timedelta(hours=1), last_run=now, elsewhere=set())
        assert later == []


def test_a_script_must_say_it_created_a_file_for_the_chat_to_own_it(tmp_path: Path) -> None:
    from datetime import datetime, timedelta

    from langchain_core.messages import ToolMessage

    from coscribe.conversation.chat_files import _reported_not_created, file_key, own_files
    from coscribe.tools import WorkspaceScope

    for name in ("new.xlsx", "theirs.xlsx", "download.pdf"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    results = [
        {"files_written": ["new.xlsx", "theirs.xlsx"], "files_created": ["new.xlsx"]},
        {"files_written": ["download.pdf"], "bytes_written": 1},
    ]
    messages = [
        ToolMessage(content=json.dumps(r), tool_call_id=f"c{i}") for i, r in enumerate(results)
    ]
    not_created = _reported_not_created(messages, WorkspaceScope(tmp_path))
    assert not_created == {file_key(str(tmp_path / n)) for n in ("theirs.xlsx", "download.pdf")}

    outputs = [
        {
            "path": n,
            "absolute_path": str(tmp_path / n),
            "name": n,
            "exists": True,
            "action": "created",
        }
        for n in ("new.xlsx", "theirs.xlsx", "download.pdf")
    ]
    now = datetime.now()
    found = own_files(
        {"outputs": outputs, "attachments": [], "not_created": not_created},
        started=now - timedelta(hours=1),
        last_run=now,
        elsewhere=set(),
    )
    assert [f["name"] for f in found] == ["new.xlsx"]


async def test_a_file_another_chat_mentioned_before_it_was_compacted_is_not_offered(
    tmp_path: Path,
) -> None:
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from coscribe.conversation.chat_files import named_elsewhere

    async with AsyncSqliteSaver.from_conn_string(str(tmp_path / "c.db")) as saver:
        await saver.setup()
        config = {"configurable": {"thread_id": "other", "checkpoint_ns": "", "checkpoint_id": "1"}}
        await saver.aput_writes(
            config, [("messages", [HumanMessage("Summarize 季度 deck.pptx")])], "task"
        )
        found = await named_elsewhere(saver, "mine", {"季度 deck.pptx", "notes.md"})
        own = await named_elsewhere(saver, "other", {"季度 deck.pptx"})

    assert found == {"季度 deck.pptx"}
    assert own == set()
