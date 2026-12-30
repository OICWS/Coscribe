# ruff: noqa: E402
"""Web tests: the thread-files service without the app."""

import json
import os
import shutil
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


_UPLOAD_NOTE = "\n\n(Attached files, now in the workspace: {})"


def test_deleting_a_chat_can_move_the_files_it_alone_made_or_was_given_to_the_recycle_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "workspace"
    project.mkdir()
    # The person's own file, which the chat appends to without removing a line.
    (project / "budget.md").write_text("old\n", encoding="utf-8")
    trashed: list[str] = []
    monkeypatch.setattr("send2trash.send2trash", lambda path: trashed.append(path))
    fake_model = FakeToolCallingChatModel(
        responses=[
            _writes(
                ("deck.pptx", "x"),
                ("notes.md", "# Notes"),
                ("budget.md", "old\nmore\n"),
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

        def upload(name: str) -> str:
            sent = client.post(
                "/api/upload", files={"file": (name, b"x")}, data={"thread_id": "t_mine"}
            )
            return str(sent.json()["path"])

        brief, shared = upload("brief.txt"), upload("shared.txt")
        _run_turn(client, "t_mine", "Make things" + _UPLOAD_NOTE.format(brief))
        _run_turn(client, "t_other", "Look" + _UPLOAD_NOTE.format(shared))
        # Changed by the person after the chat wrote it: a later turn does not make it the
        # chat's again.
        later = project / "later.md"
        os.utime(later, ns=(later.stat().st_atime_ns, later.stat().st_mtime_ns + 10**9))
        _run_turn(client, "t_mine", "Thanks")

        url = "/api/threads/t_mine"
        stale = client.get(url + "/own-files").json()
        brief = upload("extra.txt")
        assert (
            client.delete(url, params={"files": "trash", "revision": stale["revision"]}).status_code
            == 409
        )
        assert not trashed
        fresh = client.get(url + "/own-files").json()
        listed = fresh["files"]
        response = client.delete(url, params={"files": "trash", "revision": fresh["revision"]})
        kept = client.delete("/api/threads/t_other")
        artifacts = client.get("/api/artifacts").json()

    assert {f["name"]: f["origin"] for f in listed} == {
        "deck.pptx": "created",
        "notes.md": "created",
        "brief.txt": "uploaded",
        "extra.txt": "uploaded",
    }
    assert response.status_code == 200
    assert sorted(response.json()["trashed"]) == sorted(f["absolute_path"] for f in listed)
    assert sorted(trashed) == sorted(f["absolute_path"] for f in listed)
    # Deleted without its files, a chat leaves them; its Artifacts entry goes with a trashed one.
    assert kept.json() == {"deleted": "t_other", "trashed": []}
    assert [a["name"] for a in artifacts] == []
    assert not (tmp_path / "state" / "t_mine.made.json").exists()


def test_a_write_or_script_records_only_what_it_created(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from langchain_core.messages import ToolMessage

    from coscribe.conversation.chat_files import MadeFiles
    from coscribe.runtime_lg.edit_guard import EditGuardMiddleware

    record = MadeFiles(tmp_path / "state", "t1")
    middleware = EditGuardMiddleware(lambda p: tmp_path / p, {"Write"}, {"RunPython"}, record.wrote)
    (tmp_path / "theirs.md").write_text("old", encoding="utf-8")
    (tmp_path / "rewritten.xlsx").write_text("old", encoding="utf-8")

    def call(name: str, args: dict[str, object], content: str = "{}", effect: str = "") -> None:
        def handler(_: object) -> ToolMessage:
            if effect:
                (tmp_path / effect).write_text("new", encoding="utf-8")
            return ToolMessage(content=content, tool_call_id="c")

        request = SimpleNamespace(tool_call={"name": name, "args": args, "id": "c"})
        middleware.wrap_tool_call(request, handler)

    call("Write", {"path": "mine.md"}, effect="mine.md")
    call("Write", {"path": "theirs.md"}, effect="theirs.md")
    (tmp_path / "made.xlsx").write_text("new", encoding="utf-8")
    script = {"files_written": ["made.xlsx", "rewritten.xlsx"], "files_created": ["made.xlsx"]}
    call("RunPython", {}, json.dumps(script))

    assert {Path(e["location"]).name for e in record.unchanged()} == {"mine.md", "made.xlsx"}
    # A write tool whose `path` it only reads (a conversion) does not refresh the record.
    (tmp_path / "made.xlsx").write_text("edited", encoding="utf-8")
    call("Write", {"path": "made.xlsx"})
    assert {Path(e["location"]).name for e in record.unchanged()} == {"mine.md"}
    # A later write by the conversation keeps the record up to date; anyone else's does not.
    call("Write", {"path": "mine.md"}, effect="mine.md")
    assert {Path(e["location"]).name for e in record.unchanged()} == {"mine.md"}


def test_a_file_the_conversation_made_stays_its_own_under_a_new_name(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from langchain_core.messages import ToolMessage

    from coscribe.conversation.chat_files import MadeFiles
    from coscribe.runtime_lg.edit_guard import EditGuardMiddleware

    record = MadeFiles(tmp_path / "state", "t1")
    middleware = EditGuardMiddleware(
        lambda p: tmp_path / p,
        {"Write", "MoveFile", "CopyFile"},
        set(),
        record.wrote,
        record.moved,
    )

    def call(name: str, args: dict[str, str]) -> None:
        def handler(_: object) -> ToolMessage:
            if name == "Write":
                (tmp_path / args["path"]).write_text("new", encoding="utf-8")
            elif name == "MoveFile":
                (tmp_path / args["source"]).replace(tmp_path / args["destination"])
            else:
                shutil.copyfile(tmp_path / args["source"], tmp_path / args["destination"])
            return ToolMessage(content="{}", tool_call_id="c")

        request = SimpleNamespace(tool_call={"name": name, "args": args, "id": "c"})
        middleware.wrap_tool_call(request, handler)

    def names() -> set[str]:
        return {Path(e["location"]).name for e in record.entries().values()}

    call("Write", {"path": "draft.md"})
    call("MoveFile", {"source": "draft.md", "destination": "final.md"})
    assert names() == {"final.md"}
    assert {Path(e["location"]).name for e in record.unchanged()} == {"final.md"}
    # Changed by the person before a move, it stays theirs under the new name.
    call("Write", {"path": "notes.md"})
    (tmp_path / "notes.md").write_text("edited by the person", encoding="utf-8")
    call("MoveFile", {"source": "notes.md", "destination": "kept.md"})
    assert names() == {"final.md", "kept.md"}
    assert {Path(e["location"]).name for e in record.unchanged()} == {"final.md"}
    call("MoveFile", {"source": "kept.md", "destination": "notes.md"})
    # A copy leaves the file the conversation made where it was.
    call("CopyFile", {"source": "final.md", "destination": "copy.md"})
    assert names() == {"final.md", "notes.md"}
    # The person's file moved over the conversation's takes its name, not its record.
    (tmp_path / "theirs.md").write_text("theirs", encoding="utf-8")
    call("MoveFile", {"source": "theirs.md", "destination": "final.md"})
    assert names() == {"notes.md"}


async def test_a_file_another_chat_mentioned_before_it_was_compacted_is_not_offered(
    tmp_path: Path,
) -> None:
    from langchain_core.messages import HumanMessage

    from coscribe.conversation.chat_files import named_elsewhere
    from coscribe.runtime_lg import CheckpointConversations

    async with CheckpointConversations.open(tmp_path) as saver:
        await saver.setup()
        config = {"configurable": {"thread_id": "other", "checkpoint_ns": "", "checkpoint_id": "1"}}
        await saver.aput_writes(
            config, [("messages", [HumanMessage("Summarize 季度 DECK.pptx")])], "task"
        )
        found = await named_elsewhere(saver, "mine", {"季度 deck.pptx", "notes.md"})
        own = await named_elsewhere(saver, "other", {"季度 deck.pptx"})

    assert found == {"季度 deck.pptx"}
    assert own == set()


async def test_a_file_a_trimmed_chat_mentioned_is_still_seen(tmp_path: Path) -> None:
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.graph import START, MessagesState, StateGraph

    from coscribe.conversation.chat_files import named_elsewhere
    from coscribe.runtime_lg import CheckpointConversations

    graph = StateGraph(MessagesState)
    graph.add_node("reply", lambda state: {"messages": [AIMessage("ok")]})
    graph.add_edge(START, "reply")
    config = {"configurable": {"thread_id": "other"}}
    async with CheckpointConversations.open(tmp_path) as saver:
        agent = graph.compile(checkpointer=saver)
        for text in ("hello", "keep Budget-2026.xlsx", "next", "next"):
            await agent.ainvoke({"messages": [HumanMessage(text)]}, config)
        # Trimming drops the writes that held the message; its text stays in the latest state.
        assert await CheckpointConversations.prune(saver, "other") > 0
        found = await named_elsewhere(saver, "mine", {"budget-2026.xlsx", "notes.md"})
        own = await named_elsewhere(saver, "other", {"budget-2026.xlsx"})

    assert found == {"budget-2026.xlsx"}
    assert own == set()


async def test_a_file_changed_while_the_delete_runs_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.conversation import ChatFiles
    from coscribe.conversation import chat_files as chat_files_module
    from coscribe.conversation.chat_files import MadeFiles

    first, second = tmp_path / "a.md", tmp_path / "b.md"
    record = MadeFiles(tmp_path / "state", "t1")
    for path in (first, second):
        path.write_text("x", encoding="utf-8")
        record.wrote(path, True)
    from coscribe.tools import WorkspaceScope

    files = ChatFiles(tmp_path / "state", None, lambda _: WorkspaceScope(tmp_path), {}, {})  # type: ignore[arg-type]
    listed = [{"absolute_path": str(first)}, {"absolute_path": str(second)}]

    async def of(_: str) -> list[dict[str, str]]:
        return listed

    def trash(location: str) -> None:
        trashed.append(location)
        second.write_text("saved by the person meanwhile", encoding="utf-8")

    trashed: list[str] = []
    monkeypatch.setattr(files, "of", of)
    monkeypatch.setattr(chat_files_module, "_trash_one", trash)
    files._registry = type("R", (), {"entries": staticmethod(list)})()  # type: ignore[assignment]

    revision = files.revision(listed)
    with monkeypatch.context() as patch:

        def fail(_: str) -> None:
            raise OSError("recycle bin unavailable")

        patch.setattr(chat_files_module, "_trash_one", fail)
        assert await files.trash("t1", revision) == []
        assert first.read_bytes() == second.read_bytes() == b"x"
    assert await files.trash("t1", revision) == [str(first)]
    assert trashed == [str(first)]


def test_cleanup_scope_keeps_only_configured_delete_grants(tmp_path: Path) -> None:
    writable = tmp_path / "edit"
    deletable = tmp_path / "recycle"
    for folder in (writable, deletable):
        folder.mkdir()
    settings = _settings(tmp_path)
    settings.extra_writable_dirs = [writable]
    settings.extra_deletable_dirs = [deletable]
    files = ThreadFiles(settings)
    scope = files.scope_of_folders(tmp_path / "root", [writable, deletable])
    target = deletable / "draft.md"
    assert scope.resolve(str(target), delete=True) == target
    with pytest.raises(PermissionError):
        scope.resolve(str(writable / "draft.md"), delete=True)


def test_query_scope_never_recreates_an_unavailable_workspace(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    files = ThreadFiles(settings)
    project = tmp_path / "project"
    project.mkdir()
    in_environment(settings.state_dir, "t1", folders=[str(project)])
    project.rmdir()
    assert files.query_scope("t1") is None
    assert not project.exists()
    project.write_text("not a folder", encoding="utf-8")
    assert files.query_scope("t1") is None
    assert project.read_text(encoding="utf-8") == "not a folder"
    other = tmp_path / "other"
    other.mkdir()
    in_environment(settings.state_dir, "t2", folders=[str(other)])
    assert files.query_scope("t2").root == other


def test_held_workspace_only_loses_access_as_settings_change(tmp_path: Path) -> None:
    from unittest.mock import Mock

    main, extra = tmp_path / "project", tmp_path / "shared"
    main.mkdir()
    extra.mkdir()
    settings = _settings(tmp_path, extra_deletable_dirs=[extra])
    in_environment(settings.state_dir, "t1", folders=[str(main), str(extra)])
    files = ThreadFiles(settings)
    held = files.workspace_scope("t1")
    path = str(extra / "example")
    assert held.resolve(path, delete=True) == Path(path)
    settings.extra_writable_dirs = [extra]
    settings.extra_deletable_dirs = []
    assert held.resolve(path, write=True) == Path(path)
    with pytest.raises(PermissionError):
        held.resolve(path, delete=True)
    settings.extra_readable_dirs = [extra]
    settings.extra_writable_dirs = []
    limited = files.workspace_scope("t1")
    for scope in (held, limited):
        assert scope.resolve(path) == Path(path)
        with pytest.raises(PermissionError):
            scope.resolve(path, write=True)
    settings.extra_writable_dirs = [extra]
    with pytest.raises(PermissionError):
        limited.resolve(path, write=True)
    Environments(settings.state_dir).drop_folders({str(extra)})
    reader = Mock()
    for scope in (held, limited, files.workspace_scope("t1")):
        with pytest.raises(PermissionError):
            reader(scope.resolve(path))
        assert scope.resolve("example", write=True) == main / "example"
    reader.assert_not_called()


def test_query_scope_honours_only_current_conversation_grants(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    settings.workspace_root.mkdir(exist_ok=True, parents=True)
    files = ThreadFiles(settings)
    environments = Environments(settings.state_dir)
    project = tmp_path / "project"
    project.mkdir()
    report = project / "report.txt"
    report.write_text("answer")
    environments.allow_for_thread("one", str(project), "read")
    scope = files.query_scope("one")
    assert scope is not None and scope.resolve(str(report)) == report
    for thread in ("two", "one"):
        if thread == "one":
            environments.forget_thread("one")
        scope = files.query_scope(thread)
        assert scope is not None
        with pytest.raises(PermissionError):
            scope.resolve(str(report))


def test_query_scope_reads_skills_and_only_its_own_script_output(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    settings.workspace_root.mkdir(exist_ok=True, parents=True)
    output = settings.state_dir / "script-output" / "one" / "report.txt"
    skill = settings.skills_dir / "writer" / "SKILL.md"
    for path in (output, skill):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("answer")
    files = ThreadFiles(settings)
    scope = files.query_scope("one")
    assert scope is not None
    assert scope.resolve(str(output)) == output
    assert scope.resolve(str(skill)) == skill
    other = files.query_scope("two")
    assert other is not None
    with pytest.raises(PermissionError):
        other.resolve(str(output))


@pytest.mark.parametrize("tool", ["ReadSkillFile", "read_skill_file"])
def test_replay_checks_skill_references_inside_the_plugin(tmp_path: Path, tool: str) -> None:
    from langchain_core.messages import HumanMessage, ToolMessage

    from coscribe.runtime_lg import CheckpointConversations
    from tests.test_skills_tool import _skill_md, _write_skill

    settings = _settings(tmp_path)
    settings.workspace_root.mkdir(exist_ok=True, parents=True)
    plugin = settings.skills_dir / "reports"
    _write_skill(plugin / "skills", "summary", _skill_md("summary"))
    (plugin / "plugin.json").write_text("{}", encoding="utf-8")
    (plugin / "scripts").mkdir()
    (plugin / "scripts" / "run.py").write_text("print(1)", encoding="utf-8")
    scope = ThreadFiles(settings).query_scope("one")

    def visible(path: str) -> bool:
        call = {"id": "1", "name": tool, "args": {"name": "summary", "path": path}}
        messages = [HumanMessage("Read"), AIMessage("", tool_calls=[call]),
                    ToolMessage("script text", tool_call_id="1"), AIMessage("summary")]
        return "script text" in str(CheckpointConversations.visible_messages(messages, scope))

    assert visible("../../scripts/run.py")
    assert not visible("../../../other.txt")


@pytest.mark.parametrize(
    "quoted,filename", [(True, "review%20draft.json"), (False, "review draft.json")]
)
def test_state_files_belong_to_one_conversation(
    tmp_path: Path, quoted: bool, filename: str
) -> None:
    from coscribe.thread_paths import InvalidThreadId, thread_file

    root = tmp_path / "state"
    root.mkdir()
    other = root / "other.json"
    other.write_text("other")
    record = thread_file(root, "review draft", ".json", quoted=quoted)
    assert record == root / filename
    record.write_text("review")
    with pytest.raises(InvalidThreadId):
        thread_file(root, "invalid?name", ".json", quoted=quoted)
    assert {file.name: file.read_text() for file in root.iterdir()} == {
        filename: "review",
        "other.json": "other",
    }


def test_chat_cleanup_recycles_and_restores_only_complete_owned_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import deck_files, read_doc_file
    from tests.test_deck_engine import COVER

    project = tmp_path / "workspace"
    project.mkdir()
    doc = "---\ncoscribe: doc\n---\n\n# Notes\n\n![pic](notes.doc/assets/pic.svg)"
    model = FakeToolCallingChatModel(
        responses=[
            _writes(
                ("pages/01.svg", COVER),
                ("notes.md", doc),
                ("notes.doc/assets/pic.svg", COVER),
                ("shared.md", doc),
                ("shared.doc/assets/used.txt", "still needed"),
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call(
                        "build", "BuildPresentation", {"pages_dir": "pages", "path": "deck.pptx"}
                    )
                ],
            ),
            AIMessage(content="done"),
            AIMessage(
                content="",
                tool_calls=[_tool_call("read", "Read", {"path": "shared.doc/assets/used.txt"})],
            ),
            AIMessage(content="done"),
        ]
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    def recycle(location: str) -> None:
        path = Path(location)
        path.rename(bin_dir / path.name)

    monkeypatch.setattr("send2trash.send2trash", recycle)
    with _client_lg(tmp_path, monkeypatch, model) as client:
        _run_turn(client, "mine", "Make a deck and notes")
        _run_turn(client, "other", "Read the shared asset")
        deck, pages = deck_files(project / "deck.pptx")
        original = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}
        url = "/api/threads/mine"
        offered = client.get(url + "/own-files").json()
        assert {f["name"] for f in offered["files"]} == {"deck.pptx", "notes.md"}
        extra = pages / "not-mine.txt"
        extra.write_text("personal", encoding="utf-8")
        params = {"files": "trash", "revision": offered["revision"]}
        assert client.delete(url, params=params).status_code == 409
        assert not list(bin_dir.iterdir())
        extra.unlink()
        assert client.delete(url, params=params).status_code == 200

    assert {p.name for p in bin_dir.iterdir()} == {"deck.pptx", "pages", "notes.md", "notes.doc"}
    assert (project / "shared.doc/assets/used.txt").read_bytes() == b"still needed"
    assert (project / "shared.md").is_file()
    for item in list(bin_dir.iterdir()):
        item.rename(project / item.name)
    assert deck_files(deck) == [deck, pages]
    assert read_doc_file(project / "notes.md")["title"] == "Notes"
    assert {p: p.read_bytes() for p in original} == original


def test_cleanup_never_offers_new_members_of_someone_elses_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.conversation.chat_files import MadeFiles
    from coscribe.tools.office.pptx.engine import build_deck
    from tests.test_deck_engine import CARDS, COVER

    project = tmp_path / "workspace"
    pages = project / "pages"
    pages.mkdir(parents=True)
    (pages / "01.svg").write_text(COVER, encoding="utf-8")
    assert build_deck(pages, project / "deck.pptx", resource_root=project).ok
    (project / "plan.md").write_text("---\ncoscribe: doc\n---\n\n# Plan", encoding="utf-8")
    model = FakeToolCallingChatModel(
        responses=[
            _writes(
                ("pages/02.svg", CARDS), ("plan.doc/assets/logo.svg", COVER), ("mine.txt", "ok")
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call(
                        "build", "BuildPresentation", {"pages_dir": "pages", "path": "deck.pptx"}
                    )
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        _run_turn(client, "editor", "Add a slide")
        created = MadeFiles(tmp_path / "state", "editor").unchanged()
        snapshot = pages / ".history/2/02.svg"
        assert snapshot in {Path(f["location"]) for f in created}
        url = "/api/threads/editor"
        offered = client.get(url + "/own-files").json()
        assert [item["name"] for item in offered["files"]] == ["mine.txt"]
        monkeypatch.setattr("send2trash.send2trash", lambda path: Path(path).unlink())
        params = {"files": "trash", "revision": offered["revision"]}
        assert client.delete(url, params=params).status_code == 200
        assert snapshot.read_text(encoding="utf-8") == CARDS
        assert (project / "plan.doc/assets/logo.svg").is_file()


async def test_only_committed_lines_protect_files_even_after_a_clear(tmp_path):
    from langchain_core.messages import HumanMessage, ToolMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from coscribe.conversation.chat_files import named_elsewhere
    from coscribe.runtime_lg import CheckpointConversations

    cfg = {"configurable": {"thread_id": "other", "checkpoint_ns": "nested"}}
    async with CheckpointConversations.open(tmp_path) as saver:
        for chat in (
            [
                HumanMessage("file 中文.docx"),
                ToolMessage("keep Other.txt", tool_call_id="c", artifact=b"\x00"),
            ],
            [],
        ):
            cp = empty_checkpoint()
            cp["channel_values"]["messages"] = chat
            await saver.aput(cfg, cp, {}, {})
        path = next((tmp_path / "chats").glob("*.jsonl"))
        with path.open("ab") as stream:
            stream.write(b'{"n":3,"message":"absent.txt"}\n')
        names = {"中文.docx", "other.txt", "absent.txt"}
        assert await named_elsewhere(saver, "mine", names) == {"中文.docx", "other.txt"}
        assert await named_elsewhere(saver, "other", names) == set()
        path.unlink()
        assert await named_elsewhere(saver, "mine", names) == names


async def test_workflow_file_references_survive_without_messages(tmp_path):
    from langgraph.checkpoint.base import empty_checkpoint

    from coscribe.conversation.chat_files import named_elsewhere
    from coscribe.runtime_lg import CheckpointConversations

    cfg = {"configurable": {"thread_id": "run~step", "checkpoint_ns": ""}}
    async with CheckpointConversations.open(tmp_path) as saver:
        cp = empty_checkpoint()
        cp["channel_values"]["values"] = {"input": "docs/Report.xlsx"}
        saved = await saver.aput(cfg, cp, {}, {})
        await saver.aput_writes(saved, [("values", {"result": "out.docx"})], "task")
        await saver.aput(saved, empty_checkpoint(), {}, {})
    assert not list((tmp_path / "chats").glob("*.jsonl"))
    async with CheckpointConversations.open(tmp_path) as saver:
        names = {"report.xlsx", "out.docx", "unrelated.txt"}
        assert await named_elsewhere(saver, "mine", names) == {"report.xlsx", "out.docx"}
        assert await named_elsewhere(saver, "run~step", names) == set()


def test_folder_restrictions_update_live_folder_lists_before_the_next_turn(tmp_path: Path) -> None:
    from types import SimpleNamespace
    from typing import cast

    from coscribe.conversation.reconfigure import ReconfigureHost, SessionReconfigurer

    main, retained, removed = (tmp_path / name for name in ("main", "retained", "removed"))
    for folder in (main, retained, removed):
        folder.mkdir()
    settings = _settings(tmp_path)
    environments = Environments(settings.state_dir)
    thread_ids = ("first", "second")
    for thread in thread_ids:
        in_environment(settings.state_dir, thread, folders=[str(main), str(retained), str(removed)])
    live = [
        SimpleNamespace(
            settings=settings,
            thread_id=thread,
            workspace_root=main,
            extra_folders=[retained, removed],
        )
        for thread in thread_ids
    ]
    lists = [host.extra_folders for host in live]
    environments.drop_folders({str(removed)})
    for host, folders in zip(live, lists, strict=True):
        SessionReconfigurer(cast(ReconfigureHost, host)).folders_changed()
        assert host.extra_folders is folders
        assert folders == [retained]
        assert host.workspace_root == main
        assert ThreadFiles(settings).workspace_folders(host.thread_id) == [main, retained]


def test_only_actual_runs_own_scheduled_previews(tmp_path: Path) -> None:
    from unittest.mock import patch

    from coscribe.tools import WorkspaceScope, _thumbnail, document_files
    from coscribe.tools.bookkeeping.scheduled_tasks import (
        ScheduledTriggerStore,
        create_trigger,
        run_thread_id,
    )

    settings = _settings(tmp_path)
    state = settings.state_dir
    files = ThreadFiles(settings)
    store = ScheduledTriggerStore(state)
    task = create_trigger(store, name="t", kind="manual", at="", prompt="p")
    _, run, _ = store.start_run(task.trigger_id, "manual")
    files.resolve_folders(run.thread_id)
    scope = WorkspaceScope(settings.workspace_root)
    source = scope.root / "document.docx"
    source.touch()

    def publish(owner: str) -> str:
        with WorkspaceScope.track_extra_folders([], preview_owner=(owner, lambda: scope)):
            return _thumbnail._publish(state, b"synthetic", {source})

    owner = (run.thread_id, lambda: files.query_scope(run.thread_id))
    with WorkspaceScope.track_extra_folders([], preview_owner=owner):
        name = _thumbnail._publish(state, b"synthetic", {source})
    assert document_files.preview_bytes(state, [name], files.query_scope) == [b"synthetic"]
    with patch.object(_thumbnail._Preview, "read", return_value=b"canary") as read:
        for owner in ["other", "scheduled-unknown", run_thread_id(task.trigger_id, "unknown")]:
            with pytest.raises(PermissionError):
                document_files.preview_bytes(state, [publish(owner)], files.query_scope)
        read.assert_not_called()
