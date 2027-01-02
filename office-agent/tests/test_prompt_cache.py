"""What a conversation sends the model, checked for what providers cache:
they cache by prefix (system prompt, then the tool list, then the
messages), so anything that differs between conversations or turns has to
come after everything that doesn't."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from coscribe.config import Settings
from coscribe.conversation import ChatSessionLG
from coscribe.conversation import session as conversation_session
from coscribe.runtime import empty_hooks_config
from coscribe.runtime_lg.messages import (
    context_note,
    last_conversation_context,
    strip_mode_note,
)
from coscribe.tools import set_skill_enabled

from .wire_check import check_event


class _RecordingModel(BaseChatModel):
    responses: list[AIMessage]
    i: int = 0
    received: list[list[BaseMessage]] = []

    def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
        return self

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        self.received.append(list(messages))
        message = self.responses[self.i]
        self.i += 1
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _stream(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> Any:
        self.received.append(list(messages))
        message = self.responses[self.i]
        self.i += 1
        chunk = AIMessageChunk(content=message.content or "", usage_metadata=message.usage_metadata)
        yield ChatGenerationChunk(message=chunk)

    @property
    def _llm_type(self) -> str:
        return "recording"


class _Socket:
    async def send_json(self, data: dict[str, Any]) -> None:
        check_event(data)
        pass


class _ContextWindow:
    def get_context_window(self, model: str) -> int:
        return 1_000_000


def _session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    model: _RecordingModel,
    thread: str,
    folder: Path,
) -> ChatSessionLG:
    monkeypatch.setattr(
        conversation_session,
        "resolve_chat_model",
        lambda name, custom_providers=None: model,
    )
    (tmp_path / "MEMORY.md").write_text("- The user prefers metric units.\n", encoding="utf-8")
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        default_model="fake:model",
        workspace_root=tmp_path / "workspace",
        state_dir=tmp_path / "state",
        skills_dir=tmp_path / "skills",
        memory_path=tmp_path / "MEMORY.md",
        auto_title_threads=False,
        prompt_suggestions=False,
        folder_briefs=False,
        save_offers=False,
    )
    folder.mkdir(parents=True, exist_ok=True)
    return ChatSessionLG(
        thread_id=thread,
        settings=settings,
        context_window_client=_ContextWindow(),
        custom_providers={},
        extra_tools=[],
        checkpointer=InMemorySaver(),
        hooks_config=empty_hooks_config(),
        enabled_skill_names=set(),
        workspace_root=folder,
    )


def _last_user_text(model: _RecordingModel) -> str:
    human = [m for m in model.received[-1] if isinstance(m, HumanMessage)][-1]
    return str(human.content)


async def test_the_system_prompt_is_identical_across_conversations_with_other_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DeepSeek caches system prompt, then tools, then messages: a folder
    path in the system prompt made a conversation in another folder re-read
    the rest of it and ~35k tokens of tool schemas uncached."""
    model = _RecordingModel(responses=[AIMessage(content="a"), AIMessage(content="b")])
    one = _session(tmp_path, monkeypatch, model, "t1", tmp_path / "reports")
    two = _session(tmp_path, monkeypatch, model, "t2", tmp_path / "invoices")

    await one.handle_user_message("hello", _Socket())  # type: ignore[arg-type]
    await two.handle_user_message("hello", _Socket())  # type: ignore[arg-type]

    first_system, second_system = (calls[0].content for calls in model.received)
    assert first_system == second_system
    assert str(tmp_path / "reports") not in str(first_system)
    assert "metric units" not in str(first_system)


async def test_switching_off_pdf_forms_removes_only_its_line_from_the_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _RecordingModel(responses=[AIMessage(content="ok"), AIMessage(content="ok")])
    session = _session(tmp_path, monkeypatch, model, "forms", tmp_path / "reports")
    await session.handle_user_message("first", _Socket())
    set_skill_enabled(session.settings.state_dir, "pdf:pdf-forms", False)
    await session.handle_user_message("second", _Socket())

    enabled, disabled = (str(call[0].content) for call in model.received)
    line = "- pdf-forms: Fill in PDF forms.\n"
    assert enabled.count(line) == 1
    assert "- pdf: " not in enabled
    assert disabled == enabled.replace(line, "")


async def test_the_context_is_sent_once_and_again_when_it_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _RecordingModel(responses=[AIMessage(content=str(i)) for i in range(3)])
    session = _session(tmp_path, monkeypatch, model, "t1", tmp_path / "reports")

    await session.handle_user_message("first", _Socket())  # type: ignore[arg-type]
    first = _last_user_text(model)
    await session.handle_user_message("second", _Socket())  # type: ignore[arg-type]
    second = _last_user_text(model)
    (tmp_path / "invoices").mkdir()
    await session.set_folders([str(tmp_path / "invoices")], _Socket())  # type: ignore[arg-type]
    await session.handle_user_message("third", _Socket())  # type: ignore[arg-type]
    third = _last_user_text(model)

    assert "[Conversation context]" in first and str(tmp_path / "reports") in first
    assert "metric units" in first
    assert "[Conversation context]" not in second
    assert str(tmp_path / "invoices") in third
    assert [strip_mode_note(t) for t in (first, second, third)] == ["first", "second", "third"]


async def test_a_folders_own_notes_join_the_context_once_accepted_never_the_system_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "reports"
    (folder / ".coscribe").mkdir(parents=True)
    (folder / ".coscribe" / "memory.md").write_text("- Sent versions live in final/.\n")
    model = _RecordingModel(responses=[AIMessage(content=str(i)) for i in range(2)])
    session = _session(tmp_path, monkeypatch, model, "t1", folder)

    await session.handle_user_message("first", _Socket())  # type: ignore[arg-type]
    first = _last_user_text(model)
    session._assembly.workspace_folders.accept(folder)
    await session.handle_user_message("second", _Socket())  # type: ignore[arg-type]
    second = _last_user_text(model)

    assert "final/" not in first and "hasn't accepted" in first
    assert "- Sent versions live in final/." in second
    assert "final/" not in str(model.received[-1][0].content)
    details = await session.get_context_breakdown()
    assert ".coscribe/memory.md" in str(details) and "final/" not in str(details)
    (tmp_path / "other").mkdir()
    await session.set_folders([str(tmp_path / "other")], _Socket())
    assert ".coscribe/memory.md" not in str(await session.get_context_breakdown())


async def test_context_reports_only_this_requests_tools_usage_and_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    message = AIMessage(
        content="done",
        usage_metadata={
            "input_tokens": 96_000,
            "input_token_details": {"cache_read": 48_000},
            "output_tokens": 400,
            "total_tokens": 96_400,
        },
    )
    monkeypatch.setattr(conversation_session, "enabled_skill_names", lambda *_: set())
    model = _RecordingModel(responses=[message])
    session = _session(tmp_path, monkeypatch, model, "t1", tmp_path / "private")
    initial = await session.get_context_breakdown()
    assert not initial["has_usage"]
    assert "MEMORY.md" not in str(initial["groups"])

    # Compiling a replacement is not a successful switch. The running graph must
    # still record the next request if persistence of the new choice failed.
    session._build_lg_agent(session.model, "fake:other", session._build_lg_tools(session.model))
    await session.handle_user_message("private words", _Socket())
    (tmp_path / "MEMORY.md").write_text("Changed after the request")
    await session.refresh_extra_tools([])
    details = await session.get_context_breakdown()
    assert details["model"] == "fake:model" and details["has_usage"]
    assert details["total_tokens"] == 96_400
    assert details["cache_read_tokens"] == 48_000
    assert details["cache_hit_rate"] == 0.5
    groups = {g["key"]: {i["name"] for i in g["items"]} for g in details["groups"]}
    assert groups["memory_files"] == {"MEMORY.md"}
    assert {"ToolSearch", "UseTool"} <= groups["system_tools"]
    assert groups["system_tools_deferred"].isdisjoint(groups["system_tools"])
    assert "BuildPresentation" not in groups["system_tools_deferred"]
    assert all("coscribe_memory" not in m.response_metadata for m in model.received[0])
    assert "metric units" not in str(details) and "private words" not in str(details)
    assert await session.get_context_breakdown() == details
    assert session._pending_tools == [] and model.i == 1

    await session.switch_model("fake:other", _Socket())
    changed = await session.get_context_breakdown()
    assert changed["model"] == "fake:other"
    assert not changed["has_usage"] and "cache_hit_rate" not in changed


def test_last_conversation_context_reads_the_most_recent_note() -> None:
    old = HumanMessage(context_note("folders: /a") + "hi")
    plain = HumanMessage("no note here")
    new = HumanMessage(
        "Today's real date is 2026-10-05 (Monday); local time 14:05 (UTC+08:00). "
        + context_note("folders: /b")
        + "next"
    )

    assert last_conversation_context([old, plain, new]) == "folders: /b"
    assert last_conversation_context([old, plain]) == "folders: /a"
    assert last_conversation_context([plain]) is None


def _deepseek() -> Any:
    from coscribe.runtime_lg.providers import resolve_chat_model

    return resolve_chat_model(
        "deepseek:deepseek-flash",
        {"deepseek": {"base_url": "https://api.deepseek.com/v1", "api_key": "k"}},
    )


def test_deepseek_reasoning_is_kept_and_sent_back() -> None:
    """DeepSeek wants reasoning_content back on every request with tools;
    without it each new turn re-read the conversation uncached (10,478 of
    11,246 prompt tokens missed, 191 with it)."""
    from langchain_core.messages import AIMessageChunk, ToolMessage

    model = _deepseek()
    streamed = model._convert_chunk_to_generation_chunk(
        {"choices": [{"delta": {"role": "assistant", "reasoning_content": "check the sheet"}}]},
        AIMessageChunk,
        {},
    )
    full = model._create_chat_result(
        {
            "choices": [
                {
                    "message": {"role": "assistant", "content": "ok", "reasoning_content": "done"},
                    "finish_reason": "stop",
                }
            ]
        }
    )
    history = [
        HumanMessage("hi"),
        AIMessage(
            "",
            tool_calls=[{"name": "read", "args": {}, "id": "c1"}],
            additional_kwargs={"reasoning_content": "check the sheet"},
        ),
        ToolMessage("rows", tool_call_id="c1"),
        AIMessage("no reasoning on this one"),
    ]
    sent = model._get_request_payload(history)["messages"]

    assert streamed.message.additional_kwargs["reasoning_content"] == "check the sheet"
    assert full.generations[0].message.additional_kwargs["reasoning_content"] == "done"
    assert sent[1]["reasoning_content"] == "check the sheet"
    assert "reasoning_content" not in sent[3]


def test_other_openai_compatible_providers_send_no_reasoning_field() -> None:
    from coscribe.runtime_lg.providers import resolve_chat_model

    model = resolve_chat_model(
        "kimi:k2", {"kimi": {"base_url": "https://api.moonshot.cn/v1", "api_key": "k"}}
    )
    sent = model._get_request_payload(
        [AIMessage("x", additional_kwargs={"reasoning_content": "kept locally"})]
    )["messages"]

    assert "reasoning_content" not in sent[0]


async def test_review_guidance_distinguishes_small_edits_from_complex_new_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime_lg import build_review_work_tool

    model = _RecordingModel(responses=[AIMessage(content="ok")])
    session = _session(tmp_path, monkeypatch, model, "review", tmp_path / "folder")
    await session.handle_user_message(
        "Fix a typo in the report, create a complex workbook and review the report.",
        _Socket(),  # type: ignore[arg-type]
    )
    prompt = str(model.received[0][0].content)
    review = build_review_work_tool(model, [], tmp_path / "state")
    for guidance in (prompt, " ".join((review.__doc__ or "").split())):
        assert "Judge each file separately" in guidance
        assert "only for clearly small edits to existing files" in guidance
        assert "If unsure, keep the review" in guidance
        assert "when the user explicitly requests a review" in guidance
        assert "after creating a complex new file" in guidance
        assert "before a high-risk/irreversible action" in guidance
        assert "after a sub-agent finishes" in guidance
    assert "track_changes=True" in prompt
    assert "BuildPresentation" in prompt
    assert "CheckDocument(path) and fix the errors it finds" in prompt
    assert "end it with SendUserFile(paths)" in prompt
    assert "pass its preview_paths_csv into ReviewWork" in prompt
