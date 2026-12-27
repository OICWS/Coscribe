"""One checkpoint, no executor. Keep the previous activity read as a parity oracle."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from coscribe.conversation.activity import FORKED_ACTIVITY, _file_entry, summarize_activity
from coscribe.runtime_lg import CheckpointConversations, extract_text, split_attached_files
from coscribe.tools import WorkspaceScope


@pytest.mark.parametrize("call", ["turn", "manual", "automatic"])
async def test_model_selects_current_inputs_without_rewriting_the_original_turns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, call: str
) -> None:
    from coscribe.runtime import Environments
    from tests.test_builtin_plugins import _session
    from tests.test_runtime_lg_agent import _SEEN, _PromptRecordingModel

    session, _ = _session(tmp_path, monkeypatch, set())
    session.settings.state_dir.mkdir(exist_ok=True)
    model = _PromptRecordingModel(responses=[AIMessage("ok"), AIMessage("summary")])
    session.model = model
    if call == "automatic":
        monkeypatch.setattr(session._assembly, "compact_limits", lambda _: (1000, 1000, None))
    session.lg_agent = session._build_lg_agent(model, "fake:model", [])
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()

    def source(folder: Path) -> dict[str, object]:
        return {"coscribe_root": str(folder), "coscribe_open_file": {"path": "sample.txt"}}

    messages = [
        HumanMessage("unselected request", response_metadata=source(elsewhere), id="outside"),
        AIMessage("unselected response"),
        HumanMessage("ordinary request", response_metadata=source(session.workspace_root)),
        AIMessage("ordinary response " + "x" * 6000),
        HumanMessage("next question"),
    ]
    _SEEN.clear()
    await session.lg_agent.ainvoke({"messages": messages}, config=session.config)
    if call == "manual":
        _SEEN.clear()
        await session._handle_compact(SimpleNamespace(send_json=AsyncMock()))
    if call == "automatic":
        assert any("## Requests" in request for request in _SEEN)
    assert any("ordinary request" in request for request in _SEEN)
    assert all("unselected" not in request for request in _SEEN)
    saved = await session._current_messages()
    if call == "turn":
        assert saved[0].id == "outside" and saved[0].content == "unselected request"
        assert saved[1].content == "unselected response"
        assert "next question" in _SEEN[-1]
        session.settings.extra_readable_dirs = [elsewhere]
        await session.lg_agent.ainvoke({"messages": [HumanMessage("again")]}, config=session.config)
        assert "unselected" not in _SEEN[-1]
        grants = Environments(session.settings.state_dir)
        grants.allow_for_thread(session.thread_id, str(elsewhere), "read")
        model.responses.append(AIMessage("ok"))
        await session.lg_agent.ainvoke({"messages": [HumanMessage("now")]}, config=session.config)
        assert "unselected request" in _SEEN[-1] and "unselected response" in _SEEN[-1]
    else:
        assert "coscribe_summary_inputs" in saved[0].response_metadata
        visible = CheckpointConversations.visible_messages(saved, session.history_scope())
        assert visible[0].content == "[Earlier conversation compacted to save context.]"


async def test_missing_history_scope_stops_before_the_model_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_builtin_plugins import _session

    session, _ = _session(tmp_path, monkeypatch, set())
    session.model.responses.append(AIMessage("unused"))
    monkeypatch.setattr(session, "history_scope", lambda: None)
    metadata = {
        "coscribe_root": str(session.workspace_root),
        "coscribe_open_file": {"path": "sample.txt"},
    }
    with pytest.raises(PermissionError):
        await session.lg_agent.ainvoke(
            {"messages": [HumanMessage("sample", response_metadata=metadata)]},
            config=session.config,
        )
    assert session.model.received == []


def _old(messages, scope):
    files = {}
    for message in messages:
        if isinstance(message, HumanMessage):
            for path in split_attached_files(extract_text(message.content))[1]:
                entry = _file_entry(scope, path)
                if entry and entry["exists"]:
                    entry["inherited"] = bool(message.response_metadata.get(FORKED_ACTIVITY))
                    files[entry["absolute_path"]] = entry
    return list(files.values())


async def test_queries_recheck_access_and_deletion_on_the_same_checkpoint(tmp_path: Path):
    root, extra = tmp_path / "home", tmp_path / "other"
    extra.mkdir()
    photo = extra / "personal.png"
    photo.write_bytes(b"private")
    scope = WorkspaceScope(root, extra_readable=[extra])
    (root / "keep.txt").write_text("ok", encoding="utf-8")
    messages = [
        HumanMessage("Keep\n(Attached files, now in the workspace: keep.txt, missing.txt)"),
        HumanMessage(
            f"Secret\n(Attached files, now in the workspace: {photo}, {photo})",
            response_metadata={FORKED_ACTIVITY: True},
        ),
        AIMessage("", tool_calls=[{"id": "1", "name": "Read", "args": {"path": str(photo)}}]),
        ToolMessage("classified", tool_call_id="1"),
        AIMessage("private response"),
    ]
    channels = {"messages": messages}
    saved = AsyncMock(return_value=SimpleNamespace(checkpoint={"channel_values": channels}))
    reader = CheckpointConversations(SimpleNamespace(aget_tuple=saved), lambda _: scope)
    for allowed in (True, False):
        if not allowed:
            scope = WorkspaceScope(root)
        view = await reader.read("thread")
        expected = _old(messages, scope)
        assert summarize_activity(view.messages, {}, scope)["attachments"] == expected
        assert list(reader.attachments(view.messages, scope)) == [
            f["absolute_path"] for f in expected
        ]
        assert ("classified" in str(view.entries)) == allowed
        text = await reader.transcript("thread")
        assert ("personal.png" in str(text)) == allowed
        assert ("private response" in str(text)) == allowed
        assert "keep.txt" in str(text)
    saved.return_value = None
    assert not reader.attachments([], scope)
    assert await reader.read("thread") is None
    assert await reader.transcript("thread") is None
    assert _old([], scope) == []
    assert messages[-1].content == "private response"


async def test_lost_grant_during_read_and_relative_file_rebound(tmp_path: Path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    current = WorkspaceScope(old)
    (old / "a.txt").touch()
    messages = [
        HumanMessage(
            "Read\n(Attached files, now in the workspace: a.txt)",
            response_metadata={"coscribe_root": str(old)},
        ),
        AIMessage("private"),
    ]

    async def load(_):
        nonlocal current
        current = WorkspaceScope(new)
        (new / "a.txt").touch()
        return SimpleNamespace(checkpoint={"channel_values": {"messages": messages}})

    reader = CheckpointConversations(SimpleNamespace(aget_tuple=load), lambda _: current)
    assert not reader.attachments((await reader.read("thread")).messages, current)
    assert "private" not in str((await reader.read("thread")).entries)
    with pytest.raises(OSError):
        await CheckpointConversations(
            SimpleNamespace(aget_tuple=AsyncMock(side_effect=OSError())), lambda _: current
        ).read("thread")


def test_run_review_needs_the_current_owner_and_grant():
    from coscribe.tools import ScheduledRun
    from coscribe.workflows import RunState

    run = ScheduledRun("r", "scheduled-t-r", "now", "manual", status="needs_approval")
    run.steps = [{"status": "waiting", "pause": {"question": "private"}}]
    assert RunState.review(run, granted=True).pause == {"question": "private"}
    assert RunState.review(None, granted=True) is None
    assert RunState.review(run, granted=False) is None
    run.pdf_insert = {"revoked": True}
    assert RunState.review(run, granted=True) is None


async def test_visible_replay_drops_tool_only_results_when_access_changes(tmp_path: Path):
    root, extra = tmp_path / "home", tmp_path / "outside"
    extra.mkdir()
    messages = [
        HumanMessage("Read"),
        AIMessage(
            "", tool_calls=[{"id": "1", "name": "Read", "args": {"path": str(extra / "file")}}]
        ),
        ToolMessage("classified", tool_call_id="1"),
        AIMessage("private response"),
        HumanMessage("Later"),
        AIMessage("Unrelated"),
    ]
    snapshot = SimpleNamespace(values={"messages": messages})
    view = CheckpointConversations.from_snapshot(snapshot)
    assert "classified" in str(view.visible(WorkspaceScope(root, extra_readable=[extra])).entries)
    restricted = view.visible(WorkspaceScope(root)).entries
    assert "classified" not in str(restricted) and "private" not in str(restricted)
    assert "Unrelated" in str(restricted)
    assert view.visible(None).entries == []


@pytest.mark.parametrize("plan_check", [False, True])
def test_revoked_input_withholds_the_answer_after_a_continuation(tmp_path: Path, plan_check: bool):
    from coscribe.runtime_lg.messages import plan_check_message, steer_message

    scope = WorkspaceScope(tmp_path / "home")
    notice = plan_check_message("Keep working") if plan_check else steer_message("Continue")
    messages = [
        HumanMessage(f"Read\n(Attached files, now in the workspace: {tmp_path / 'old.txt'})"),
        notice,
        AIMessage("private response"),
        HumanMessage("Next request"),
        AIMessage("public response"),
    ]
    view = CheckpointConversations.from_snapshot(SimpleNamespace(values={"messages": messages}))
    entries = str(view.visible(scope).entries)
    assert "private response" not in entries and "public response" in entries


def test_failed_read_does_not_hide_the_successful_answer(tmp_path: Path):
    scope = WorkspaceScope(tmp_path / "home")
    messages = [
        HumanMessage("Read the available report"),
        AIMessage(
            "",
            tool_calls=[
                {"id": "blocked", "name": "Read", "args": {"path": "../denied.txt"}},
                {"id": "ok", "name": "Read", "args": {"path": "report.txt"}},
            ],
        ),
        ToolMessage("Permission denied", tool_call_id="blocked", status="error"),
        ToolMessage("Report contents", tool_call_id="ok"),
        AIMessage("Public summary"),
    ]
    assert CheckpointConversations.visible_messages(messages, scope) == messages


def test_default_cli_query_scope_includes_skills_and_thread_grants(tmp_path: Path, monkeypatch):
    from coscribe.runtime import Environments
    from coscribe.thread_paths import script_output_dir
    from tests.test_builtin_plugins import _session
    from tests.test_skills_tool import _skill_md, _write_skill

    skill = _write_skill(tmp_path / "skills", "summary", _skill_md("summary"))
    session, _ = _session(tmp_path, monkeypatch, {"summary"})
    settings = session.settings
    extra = tmp_path / "reports"
    extra.mkdir()
    Environments(settings.state_dir).allow_for_thread(session.thread_id, str(extra), "read")
    scope = session.history_scope()
    messages = [
        HumanMessage("Use the reference"),
        AIMessage(
            "",
            tool_calls=[
                {
                    "id": "ref",
                    "name": "ReadSkillFile",
                    "args": {"name": "summary", "path": "SKILL.md"},
                }
            ],
        ),
        ToolMessage("Reference", tool_call_id="ref"),
        AIMessage("Summary"),
    ]
    assert CheckpointConversations.visible_messages(messages, scope) == messages
    output = script_output_dir(settings.state_dir, session.thread_id)
    for path in (skill / "SKILL.md", output / "log.txt", extra / "data.txt"):
        assert scope.resolve(str(path)) == path


@pytest.mark.parametrize("revoked", ["before", "after"])
def test_compare_requires_current_access_to_both_documents(tmp_path: Path, revoked: str):
    root, extra = tmp_path / "home", tmp_path / "outside"
    extra.mkdir()
    args = {"before": "old.docx", "after": "new.docx"}
    args[revoked] = str(extra / args[revoked])
    messages = [
        HumanMessage("Compare"),
        AIMessage("", tool_calls=[{"id": "1", "name": "CompareDocuments", "args": args}]),
        ToolMessage("classified change", tool_call_id="1"),
        AIMessage("private response"),
    ]
    view = CheckpointConversations.from_snapshot(SimpleNamespace(values={"messages": messages}))
    assert view.visible(WorkspaceScope(root, extra_readable=[extra])).messages == messages
    restricted = view.visible(WorkspaceScope(root)).messages
    assert [m.content for m in restricted] == ["[Folder access changed]"]


@pytest.mark.parametrize("tool", ["Grep", "Glob"])
def test_implicit_search_root_does_not_follow_workspace_switch(tmp_path: Path, tool: str):
    original = WorkspaceScope(tmp_path / "first")
    args = {"query": "report"} if tool == "Grep" else {}
    messages = [
        HumanMessage("Find", response_metadata={"coscribe_root": str(original.root)}),
        AIMessage("", tool_calls=[{"id": "1", "name": tool, "args": args}]),
        ToolMessage("Original result", tool_call_id="1"),
        AIMessage("Original summary"),
    ]
    view = CheckpointConversations.from_snapshot(SimpleNamespace(values={"messages": messages}))
    assert view.visible(original).messages == messages
    restricted = view.visible(WorkspaceScope(tmp_path / "second"))
    assert [m.content for m in restricted.messages] == ["[Folder access changed]"]


def test_relative_read_keeps_original_location_when_folders_reorder(tmp_path: Path):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    for folder in (first, second):
        (folder / "report.txt").touch()
    messages = [
        HumanMessage(
            "Read\n(Attached files, now in the workspace: report.txt)",
            response_metadata={"coscribe_root": str(first)},
        ),
        AIMessage("", tool_calls=[{"id": "1", "name": "Read", "args": {"path": "report.txt"}}]),
        ToolMessage("Original result", tool_call_id="1"),
    ]
    view = CheckpointConversations.from_snapshot(SimpleNamespace(values={"messages": messages}))
    reordered = WorkspaceScope(second, extra_readable=[first])
    assert view.visible(reordered).messages == messages
    assert CheckpointConversations.attachments(messages, reordered) == {
        str(first.resolve() / "report.txt"): False
    }
    assert len(view.visible(WorkspaceScope(second)).messages) == 1


def test_home_relative_read_loses_access_on_revocation(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    reports = home / "reports"
    reports.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    root = tmp_path / "workspace"
    messages = [
        HumanMessage("Read", response_metadata={"coscribe_root": str(root)}),
        AIMessage(
            "", tool_calls=[{"id": "1", "name": "Read", "args": {"path": "~/reports/private.txt"}}]
        ),
        ToolMessage("private read", tool_call_id="1"),
        AIMessage("private summary"),
    ]
    view = CheckpointConversations.from_snapshot(SimpleNamespace(values={"messages": messages}))
    assert view.visible(WorkspaceScope(root, extra_readable=[reports])).messages == messages
    assert [m.content for m in view.visible(WorkspaceScope(root)).messages] == [
        "[Folder access changed]"
    ]


@pytest.mark.parametrize("input_name", ["template", "pages_dir", "sources"])
def test_build_presentation_inputs_require_current_access(tmp_path: Path, input_name: str):
    original, templates = tmp_path / "workspace", tmp_path / "templates"
    templates.mkdir()
    location = str(templates if input_name == "pages_dir" else templates / "design.pptx")
    args = {"path": "out.pptx", "pages_dir": "pages", "template": ""}
    args[input_name] = [location] if input_name == "sources" else location
    messages = [
        HumanMessage("Inspect"),
        AIMessage("", tool_calls=[{"id": "1", "name": "BuildPresentation", "args": args}]),
        ToolMessage("Slide text", tool_call_id="1"),
        AIMessage("Private summary"),
    ]
    view = CheckpointConversations.from_snapshot(SimpleNamespace(values={"messages": messages}))
    assert view.visible(WorkspaceScope(original, extra_readable=[templates])).messages == messages
    assert [m.content for m in view.visible(WorkspaceScope(original)).messages] == [
        "[Folder access changed]"
    ]


def test_fork_retains_only_the_copied_script_output_result(tmp_path: Path):
    from coscribe.thread_paths import script_output_dir

    output = script_output_dir(tmp_path, "original") / "123-stdout.txt"
    output.parent.mkdir(parents=True)
    output.write_text("original result", encoding="utf-8")
    scope = WorkspaceScope(tmp_path / "work", extra_readable=[script_output_dir(tmp_path, "fork")])

    def read(path, identifier):
        return [
            HumanMessage("Read"),
            AIMessage(
                "", tool_calls=[{"id": identifier, "name": "Read", "args": {"path": str(path)}}]
            ),
            ToolMessage("original result", tool_call_id=identifier),
            AIMessage("summary"),
        ]

    messages = read(output, "1")
    copied = CheckpointConversations.fork_outputs(messages, tmp_path, "original")
    assert CheckpointConversations.visible_messages(copied, scope) == copied
    other = script_output_dir(tmp_path, "other") / output.name
    unrelated = CheckpointConversations.fork_outputs(read(other, "2"), tmp_path, "original")
    for restricted in (messages, unrelated, read(output, "3")):
        assert [m.content for m in CheckpointConversations.visible_messages(restricted, scope)] == [
            "[Folder access changed]"
        ]


async def test_cached_prompts_follow_current_turn_visibility(tmp_path: Path):
    from coscribe.conversation.history import ConversationHistory

    root, extra = tmp_path / "home", tmp_path / "external"
    extra.mkdir()
    args = {"path": str(extra / "file.docx"), "old_text": "private", "new_text": "replacement"}
    messages = [
        HumanMessage("Inspect"),
        AIMessage("", tool_calls=[{"id": "1", "name": "EditDocument", "args": args}]),
    ]
    event = {"type": "approval_required", "id": "1", "arguments": args, "before_preview": "private"}
    scope = WorkspaceScope(root, extra_readable=[extra])
    host = SimpleNamespace(
        lg_agent=SimpleNamespace(
            aget_state=AsyncMock(
                return_value=SimpleNamespace(values={"messages": messages}, next=("tools",))
            )
        ),
        history_scope=lambda: scope,
        config={},
        active_run_prompt=None,
        _approvals=SimpleNamespace(open_prompts={"1": event}),
    )
    sink = SimpleNamespace(send_json=AsyncMock())
    history = ConversationHistory(host)
    await history.send_history(sink)
    assert sink.send_json.await_args.args[0] == event
    scope = WorkspaceScope(root)
    sink.send_json.reset_mock()
    await history.send_history(sink)
    sink.send_json.assert_awaited_once()
    assert "private" not in str(sink.send_json.await_args)
    assert "Folder access changed" in str(sink.send_json.await_args)


@pytest.mark.parametrize("source", ["read", "attachment", "legacy"])
async def test_compacted_inputs_rechecked_after_a_second_summary(tmp_path: Path, source: str):
    home, private = tmp_path / "home", tmp_path / "private"
    private.mkdir()
    scope = WorkspaceScope(home, extra_readable=[private])
    original = HumanMessage("Read", response_metadata={"coscribe_root": str(private)})
    if source == "attachment":
        original.content += "\n(Attached files, now in the workspace: account.txt)"
    messages = [
        original,
        AIMessage(
            "",
            tool_calls=[{"id": "1", "name": "Read", "args": {"path": "account.txt"}}]
            if source == "read"
            else [],
        ),
        AIMessage("private response"),
    ]
    for i in range(2):
        metadata = (
            {}
            if i == 0 and source == "legacy"
            else CheckpointConversations.summary_metadata(messages)
        )
        assert "private response" not in str(metadata)
        messages = [
            HumanMessage(
                "private summary",
                additional_kwargs={"lc_source": "summarization"},
                response_metadata=metadata,
            )
        ]
    messages.append(HumanMessage("later turn"))
    saved = AsyncMock(
        return_value=SimpleNamespace(checkpoint={"channel_values": {"messages": messages}})
    )
    reader = CheckpointConversations(SimpleNamespace(aget_tuple=saved), lambda _: scope)
    assert ("private summary" in str(await reader.transcript("t"))) == (source != "legacy")
    scope = WorkspaceScope(home)
    text = str(await reader.transcript("t"))
    assert "private summary" not in text and "later turn" in text


@pytest.mark.parametrize("wrapped", [False, True])
def test_workspace_picture_with_a_handle_shaped_name_keeps_its_source(
    tmp_path: Path, wrapped: bool
) -> None:
    from unittest.mock import Mock

    from PIL import Image

    from coscribe.conversation.page_tools import build_page_tools

    workspace = WorkspaceScope(tmp_path / "workspace")
    name = "c" * 32 + ".png"
    Image.new("RGB", (20, 20), "red").save(workspace.root / name)
    view = build_page_tools(lambda: workspace, tmp_path / "state", "chat")[1]
    content = view(path=name)
    call = {"name": "ViewImage", "args": {"path": name}, "id": "image"}
    if wrapped:
        call = {
            "name": "UseTool",
            "args": {"name": "ViewImage", "arguments": {"path": name}},
            "id": "image",
        }
    turn = [
        HumanMessage("check", response_metadata={"coscribe_root": str(workspace.root)}),
        AIMessage("", tool_calls=[call]),
        ToolMessage(content=content, tool_call_id="image"),
        AIMessage("ordinary"),
    ]
    check = Mock(side_effect=PermissionError)
    workspace.preview_reference = check
    other = WorkspaceScope(tmp_path / "second")
    for messages in (
        turn,
        [
            HumanMessage(
                "ordinary",
                additional_kwargs={"lc_source": "summarization"},
                response_metadata=CheckpointConversations.summary_metadata(turn),
            )
        ],
    ):
        assert CheckpointConversations.visible_messages(messages, workspace) == messages
        assert "ordinary" not in str(CheckpointConversations.visible_messages(messages, other))
    check.assert_not_called()

    # A previous result with only the bare name has no workspace provenance.
    previous = [*turn[:2], ToolMessage("{}", tool_call_id="image"), turn[-1]]
    assert "ordinary" not in str(CheckpointConversations.visible_messages(previous, workspace))
    check.assert_called_once_with(name)


@pytest.mark.parametrize("wrapped", [False, True])
async def test_only_the_current_model_turn_sees_its_successful_scratch_image(
    tmp_path: Path, wrapped: bool
) -> None:
    from contextvars import copy_context
    from unittest.mock import Mock

    from PIL import Image

    from coscribe.conversation.page_tools import build_page_tools
    from coscribe.runtime import current_agent
    from coscribe.runtime_lg.agent import _CompactMiddleware
    from tests.test_runtime_lg_agent import _SEEN, _PromptRecordingModel

    scope = WorkspaceScope(tmp_path / "work")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    picture = scratch / "chart.png"
    Image.new("RGB", (8, 8), "blue").save(picture)
    view = build_page_tools(lambda: scope, tmp_path / "state", "chat")[1]
    cleanup = Mock()

    def selected(messages: list[object], workspace: WorkspaceScope = scope) -> bool:
        return (
            CheckpointConversations.visible_messages(messages, workspace, for_model=True)
            == messages
        )

    with WorkspaceScope.track_extra_folders([]):
        assert WorkspaceScope.keep_scratch_for_images(scope.root, scratch, cleanup)
        blocks = view(path=str(picture))
        args = {"path": str(picture)}
        call = {"name": "ViewImage", "args": args, "id": "picture"}
        if wrapped:
            call = {"name": "UseTool", "args": {"name": "ViewImage", "arguments": args},
                    "id": "picture"}  # fmt: skip
        first = HumanMessage(
            "Check the chart", response_metadata={"coscribe_root": str(scope.root)}
        )
        result = ToolMessage(content=blocks, tool_call_id="picture")
        turn = [first, AIMessage("", tool_calls=[call]), result]
        assert selected(turn)
        assert not selected(turn, WorkspaceScope(tmp_path / "other"))
        assert not selected([*turn, HumanMessage("next")])
        assert not selected(turn[:2])
        assert not selected([*turn[:2], ToolMessage("{}", tool_call_id="picture")])
        assert not selected(
            [first, AIMessage("", tool_calls=[{**call, "name": "Read", "args": args}]), result]
        )
        assert CheckpointConversations.visible_messages(turn, scope) != turn
        summary = HumanMessage(
            "Summary",
            additional_kwargs={"lc_source": "summarization"},
            response_metadata=CheckpointConversations.summary_metadata(turn),
        )
        assert not selected([summary])
        compact = _CompactMiddleware(
            _PromptRecordingModel(responses=[AIMessage("Summary")]),
            1000,
            None,
            select_messages=lambda ms: CheckpointConversations.visible_messages(
                ms, scope, for_model=True
            ),
        )
        _SEEN.clear()
        if wrapped:
            await compact._acreate_summary(turn)
        else:
            compact._create_summary(turn)
        assert _SEEN and "Check the chart" not in _SEEN[-1]
        assert selected(turn)
        worker = copy_context()
        token = current_agent.set("different-agent")
        try:
            assert not selected(turn)
        finally:
            current_agent.reset(token)
    cleanup.assert_called_once_with(scratch)
    assert not selected(turn)
    assert not worker.run(selected, turn)
