"""Drafts follow streamed file arguments and never write the workspace."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from langchain_core.messages import AIMessageChunk

from coscribe.conversation import doc_drafts
from coscribe.conversation.turn_record import turns_path
from coscribe.conversation.turn_stream import recorded_turn
from coscribe.tools import WorkspaceScope


class Events:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    async def send_json(self, value: Any) -> None:
        self.sent.append(value)


def _chunk(args: str) -> AIMessageChunk:
    return AIMessageChunk(
        content="",
        tool_call_chunks=[
            {"id": "call", "index": 0, "name": "UseTool", "args": args},
        ],
    )


def test_doc_draft_streams_partial_writes_and_rolls_back_without_writing(tmp_path: Path) -> None:
    async def run() -> None:
        sink = Events()
        drafts = doc_drafts.DocDrafts(sink)
        scope = WorkspaceScope(tmp_path)
        prefix = (
            '{"name":"Write","arguments":{"path":"report.md",'
            r'"content":"---\ncoscribe: doc\n---\n\n'
        )
        await drafts.update(_chunk(prefix + "# Hello"), lambda: scope)
        preview_id = sink.sent[-1]["id"]
        assert sink.sent[-1] == {
            "type": "doc_draft",
            "id": preview_id,
            "path": "report.md",
            "new": True,
            "blocks": [{"index": 0, "kind": "heading", "text": "# Hello"}],
        }
        await drafts.close()
        assert sink.sent[-1] == {
            "type": "doc_draft_finished",
            "id": preview_id,
            "path": "report.md",
            "committed": False,
        }
        assert not (tmp_path / "report.md").exists()

    asyncio.run(run())


async def test_unwritable_workspace_at_turn_end_still_closes_the_doc_draft(tmp_path: Path) -> None:
    sink = Events()
    streamer = SimpleNamespace()

    def unwritable() -> WorkspaceScope:
        raise PermissionError("workspace no longer writable")

    session = SimpleNamespace(
        settings=SimpleNamespace(state_dir=tmp_path),
        thread_id="draft",
        permission_mode="manual",
        extra_folders=[],
        workspace_scope=unwritable,
        track_extra_folders=lambda: WorkspaceScope.track_extra_folders(session.extra_folders),
        _turn_streamer=streamer,
        _model_string="fake:model",
        _effort="low",
        _stop_requested=False,
    )

    @recorded_turn
    async def run(session: Any, text: str, websocket: Events) -> None:
        streamer.record.model_call()
        args = (
            '{"name":"Write","arguments":{"path":"report.md",'
            r'"content":"---\ncoscribe: doc\n---\n\n# Hello'
        )
        await streamer.doc_drafts.update(_chunk(args), lambda: WorkspaceScope(tmp_path))
        assert sink.sent[-1]["type"] == "doc_draft"

    await run(session, "draft", sink)
    draft, finished = sink.sent
    assert finished == {
        "type": "doc_draft_finished",
        "id": draft["id"],
        "path": "report.md",
        "committed": False,
    }
    assert streamer.record is None and streamer.doc_drafts is None
    assert json.loads(turns_path(tmp_path).read_text(encoding="utf-8"))["outcome"] == "completed"


def test_a_write_under_its_old_id_is_drafted_too(tmp_path: Path) -> None:
    async def run() -> None:
        sink = Events()
        drafts = doc_drafts.DocDrafts(sink)
        scope = WorkspaceScope(tmp_path)
        old = (
            '{"name":"write_file","arguments":{"path":"report.md",'
            r'"content":"---\ncoscribe: doc\n---\n\n# Hello'
        )
        await drafts.update(_chunk(old), lambda: scope)
        assert [block["text"] for block in sink.sent[-1]["blocks"]] == ["# Hello"]

    asyncio.run(run())


def test_doc_draft_shows_exact_replacement_and_respects_workspace_scope(tmp_path: Path) -> None:
    async def run() -> None:
        file = tmp_path / "report.md"
        original = "---\ncoscribe: doc\n---\n\n# Report\n\nRemove this paragraph.\n\nKeep this.\n"
        file.write_text(original, encoding="utf-8")
        sink = Events()
        drafts = doc_drafts.DocDrafts(sink)
        scope = WorkspaceScope(tmp_path)
        prefix = (
            '{"name":"Edit","arguments":{"path":"report.md",'
            '"old_text":"Remove this paragraph.","new_text":"'
        )
        await drafts.update(_chunk(prefix + "New"), lambda: scope)
        assert sink.sent[-1]["new"] is False
        assert [block["text"] for block in sink.sent[-1]["blocks"]] == [
            "# Report",
            "New",
            "Keep this.",
        ]
        assert file.read_text(encoding="utf-8") == original
        await drafts.finish("call", committed=True)
        assert sink.sent[-1]["committed"] is True

        denied = doc_drafts.DocDrafts(sink)
        before = len(sink.sent)
        await denied.update(
            _chunk(prefix.replace("report.md", "../report.md") + "Other"), lambda: scope
        )
        assert len(sink.sent) == before

    asyncio.run(run())


def test_doc_draft_sends_the_tail_the_throttle_held_back(tmp_path: Path) -> None:
    async def run() -> None:
        sink = Events()
        drafts = doc_drafts.DocDrafts(sink)
        scope = WorkspaceScope(tmp_path)
        prefix = (
            '{"name":"Write","arguments":{"path":"report.md",'
            r'"content":"---\ncoscribe: doc\n---\n\n# Hello'
        )
        await drafts.update(_chunk(prefix), lambda: scope)
        whole = _chunk(prefix + r'\n\nLast paragraph."}}')
        await drafts.update(whole, lambda: scope)
        assert len(sink.sent) == 1
        await drafts.update(whole, lambda: scope, force=True)
        assert [block["text"] for block in sink.sent[-1]["blocks"]] == [
            "# Hello",
            "Last paragraph.",
        ]

    asyncio.run(run())


def test_a_failing_draft_does_not_reach_the_turn(tmp_path: Path) -> None:
    def broken() -> WorkspaceScope:
        raise KeyError("thread")

    async def run() -> None:
        sink = Events()
        drafts = doc_drafts.DocDrafts(sink)
        await drafts.update(
            _chunk('{"name":"Write","arguments":{"path":"report.md","content":"x'), broken
        )
        assert sink.sent == []

    asyncio.run(run())


_DOC = "---\ncoscribe: doc\n---\n\n# Report\n\nFirst.\n\nSecond.\n"


def _batch(edits: Any) -> str | None:
    args = {"edits": edits}
    return doc_drafts._candidate("MultiEdit", args, json.dumps(args), _DOC)


def test_batch_edits_apply_only_edits_whose_old_text_matches_once() -> None:
    edits = [{"old_text": "First.", "new_text": "One."}, {"old_text": "Second.", "new_text": "Tw"}]
    assert _batch(edits) == _DOC.replace("First.", "One.").replace("Second.", "Tw")
    assert _batch([{"old_text": "First."}]) is None
    assert _batch([{"old_text": "c", "new_text": "x"}]) is None
    assert _batch("First.") is None
    assert _batch([{"old_text": "d.", "new_text": "D.", "replace_all": True}]) == _DOC.replace(
        "d.", "D."
    )


def test_a_batch_edit_whose_old_text_is_still_streaming_is_not_previewed() -> None:
    raw = (
        '{"edits": [{"old_text": "First.", "new_text": "One."}, {"new_text": "X", "old_text": "Sec'
    )
    args = {
        "edits": [{"old_text": "First.", "new_text": "One."}, {"new_text": "X", "old_text": "Sec"}]
    }

    assert doc_drafts._candidate("MultiEdit", args, raw, _DOC) == _DOC.replace("First.", "One.")


def test_a_draft_never_shows_what_the_tool_would_refuse() -> None:
    write = {"content": "new", "overwrite": False}
    assert doc_drafts._candidate("Write", write, "", _DOC) is None
    assert doc_drafts._candidate("Edit", {"old_text": "First."}, "", None) is None
    partial = '{"old_text":"Firs'
    args = {"old_text": "Firs", "new_text": "x"}
    assert doc_drafts._candidate("Edit", args, partial, _DOC) is None
    assert doc_drafts._candidate("Edit", {"old_text": "", "new_text": "x"}, "", _DOC) is None
    whole = '{"old_text":"."}'
    many = {"old_text": ".", "new_text": "!", "replace_all": True}
    assert doc_drafts._candidate("Edit", many, whole, _DOC) == _DOC.replace(".", "!")
    assert not doc_drafts._complete_field('{"path":"a', "path")
    assert not doc_drafts._complete_field("{}", "path")


def test_arguments_unwrap_a_string_payload_and_skip_noise() -> None:
    inner = '{"path":"r.md","content":"x"}'
    args = {"name": "Write", "arguments": inner}
    import json

    name, parsed, raw = doc_drafts._arguments({"name": "UseTool", "args": json.dumps(args)})
    assert (name, parsed["path"], raw) == ("Write", "r.md", inner)
    assert doc_drafts._arguments({"name": "Write", "args": "[1"}) == ("", {}, "")
    assert doc_drafts._arguments({"name": "x", "args": "{" * (5 * 128_000)}) == ("", {}, "")


def test_a_half_written_chart_is_left_out_until_its_fence_closes() -> None:
    open_chart = _DOC + "\n```chart\ntype: bar\n"
    assert [b["kind"] for b in doc_drafts._draft_blocks(open_chart)] == [
        "heading",
        "paragraph",
        "paragraph",
    ]
    closed = open_chart + "```\n"
    assert doc_drafts._draft_blocks(closed)[-1]["kind"] == "chart"
