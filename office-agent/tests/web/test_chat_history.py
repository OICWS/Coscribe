# ruff: noqa: E402
"""Web tests: compaction, paging back, editing and rewinding a message."""

from datetime import datetime
from pathlib import Path

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import (
    AIMessage,
)
from langchain_core.messages.ai import UsageMetadata

from coscribe.tools import TaskToolkit

from .helpers import (
    FakeToolCallingChatModel,
    GrpcMetadataOverflowThenSuccessModel,
    _client_lg,
    _receive_until,
    _unstamped,
)


def test_compact_refuses_when_nothing_to_compact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t4f") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/compact"})
            error = ws.receive_json()

    assert error["type"] == "error"
    assert "Nothing much to compact" in error["message"]


def test_compact_note_ends_with_the_open_tasks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tasks = TaskToolkit("t_compact_tasks", tmp_path / "state")
    tasks.update(tasks.create("Read sales.xlsx")["id"], "completed")
    tasks.create("Write the summary memo")
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="reply a"),
            AIMessage(content="reply b"),
            AIMessage(content="the summary"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_compact_tasks") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            for text in ("turn a", "turn b"):
                ws.send_json({"type": "user_message", "text": text})
                _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "/compact"})
            assert ws.receive_json()["type"] == "compacted"
        with client.websocket_connect("/ws/t_compact_tasks") as ws:
            ws.receive_json()  # state
            history = ws.receive_json()

    note = history["entries"][0]["text"]
    assert note.startswith("Context compacted")
    assert "the summary" not in str(history)
    assert "Write the summary memo" not in str(history)
    assert [e["text"] for e in history["older_entries"]] == [
        "turn a",
        "reply a",
        "turn b",
        "reply b",
    ]
    assert (tmp_path / "state" / "t_compact_tasks.title").read_text(encoding="utf-8") == "turn a"


def test_load_older_messages_across_two_compactions_reveals_each_epoch_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    limits = []
    original = AsyncSqliteSaver.alist

    async def tracked_history(self, *args, **kwargs):
        limits.append(kwargs.get("limit"))
        async for checkpoint in original(self, *args, **kwargs):
            yield checkpoint

    monkeypatch.setattr(AsyncSqliteSaver, "alist", tracked_history)
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="reply one-a"),
            AIMessage(content="reply one-b"),
            AIMessage(content="first summary"),
            AIMessage(content="reply two-a"),
            AIMessage(content="reply two-b"),
            AIMessage(content="second summary"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_older3") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            # /compact refuses below 4 messages (see _handle_compact) --
            # two turns per epoch here, same as
            # test_compact_collapses_history_and_survives_a_later_turn.
            ws.send_json({"type": "user_message", "text": "turn one-a"})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "turn one-b"})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "/compact"})
            assert ws.receive_json()["type"] == "compacted"

            ws.send_json({"type": "user_message", "text": "turn two-a"})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "turn two-b"})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "/compact"})
            assert ws.receive_json()["type"] == "compacted"

            ws.send_json({"type": "load_older_messages"})
            first_older = ws.receive_json()
            ws.send_json({"type": "load_older_messages"})
            second_older = ws.receive_json()
            ws.send_json({"type": "load_older_messages"})
            third_older = ws.receive_json()

        with (
            client.websocket_connect("/ws/t_older3") as left,
            client.websocket_connect("/ws/t_older3") as right,
        ):
            for tab in (left, right):
                assert tab.receive_json()["type"] == "state"
                assert tab.receive_json()["older_entries"] == first_older["entries"]
            for tab in (left, right):
                tab.send_json({"type": "load_older_messages"})
                assert tab.receive_json() == second_older

    # The first compact's own synthetic note is a real HumanMessage
    # aupdate_state adds -- it becomes message #1 of the *next* epoch
    # going forward (the model's context after a compact genuinely
    # starts from that note), so it's what this epoch's own full
    # accumulated list starts with, same as the live conversation would
    # have shown it during epoch two itself.
    first_texts = [(e["kind"], e.get("text")) for e in first_older["entries"]]
    assert first_texts[0][0] == "system"
    assert first_texts[0][1].startswith("Context compacted")
    assert first_texts[1:] == [
        ("user", "turn two-a"),
        ("agent", "reply two-a"),
        ("user", "turn two-b"),
        ("agent", "reply two-b"),
    ]
    assert first_older["has_more"] is True
    assert [(e["kind"], e.get("text")) for e in second_older["entries"]] == [
        ("user", "turn one-a"),
        ("agent", "reply one-a"),
        ("user", "turn one-b"),
        ("agent", "reply one-b"),
    ]
    assert second_older["has_more"] is True
    # Nothing left before the very first turn -- and critically, this does
    # NOT re-return the first epoch's messages a second time (the real bug
    # a naive "always subset-check against the current checkpoint" version
    # of this would have hit -- see load_older_messages' own docstring).
    assert third_older == {"type": "older_messages", "entries": [], "has_more": False}
    assert limits and all(limit == 1 for limit in limits)


def test_automatic_compaction_notifies_without_ending_the_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage(content="reply") for _ in range(20)])
    events = []
    with _client_lg(tmp_path, monkeypatch, model, auto_compact_threshold=0.00001) as client:
        with client.websocket_connect("/ws/auto_compact") as ws:
            ws.receive_json()
            ws.receive_json()
            for i in range(5):
                ws.send_json({"type": "user_message", "text": f"original {i} " * 200})
                events.extend(_receive_until(ws, "tasks_changed"))
        with client.websocket_connect("/ws/auto_compact") as ws:
            ws.receive_json()
            replay = ws.receive_json()
    compacted = [event for event in events if event["type"] == "compacted"]
    assert compacted and all(event["automatic"] for event in compacted)
    assert all(event["tokens_saved"] >= 0 for event in compacted)
    assert "Here is a summary" not in str(replay)
    assert replay["older_entries"]


def test_compacted_history_can_be_reloaded_after_switching_threads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image = "data:image/png;base64,aGVsbG8="
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="picture reply"),
            AIMessage(content="second reply"),
            AIMessage(content="summary"),
            AIMessage(content="other conversation"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        titles = {"original": "My original conversation", "repair": "Look into: Export"}
        for thread_id, title in titles.items():
            (tmp_path / "state" / f"{thread_id}.title").write_text(title, encoding="utf-8")
        with client.websocket_connect("/ws/original") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "my picture", "images": [image]})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "another turn"})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "/compact"})
            assert ws.receive_json()["type"] == "compacted"
            ws.send_json({"type": "load_older_messages"})
            original = ws.receive_json()["entries"]
            assert _unstamped(original[0]) == {
                "kind": "user",
                "text": "my picture",
                "images": [image],
            }
            ws.send_json({"type": "load_older_messages"})
            assert ws.receive_json()["entries"] == []

        with client.websocket_connect("/ws/repair") as ws:
            ws.receive_json()
            assert ws.receive_json()["entries"] == []
            ws.send_json({"type": "user_message", "text": "separate repair conversation"})
            _receive_until(ws, "tasks_changed")
        listed = {thread["thread_id"]: thread for thread in client.get("/api/threads").json()}
        assert {key: listed[key]["preview"] for key in titles} == titles

        with client.websocket_connect("/ws/original") as ws:
            ws.receive_json()
            replay = ws.receive_json()
            assert replay["has_older"] is True
            assert replay["older_entries"] == original
            ws.send_json({"type": "load_older_messages"})
            assert ws.receive_json()["entries"] == []


def test_edit_and_rewind_after_compaction_use_the_active_messages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content=text) for text in ("a", "b", "private summary", "c", "d")]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/compact_edit?identity=1") as ws:
            ws.receive_json()
            ws.receive_json()
            for text in ("original a", "original b"):
                ws.send_json({"type": "user_message", "text": text})
                _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "/compact"})
            assert ws.receive_json()["type"] == "compacted"
            ws.send_json({"type": "user_message", "text": "next", "request_id": "select"})
            [saved] = [
                e for e in _receive_until(ws, "tasks_changed") if e["type"] == "message_saved"
            ]
            target = {"view_id": saved["view_id"], "message_id": saved["message_id"]}
            ws.send_json(
                {"type": "edit_message", **target, "request_id": "edit", "text": "amended"}
            )
            events = _receive_until(ws, "tasks_changed")
            assert any(event.get("text") == "d" for event in events)
            [amended] = [e for e in events if e["type"] == "message_saved"]
            assert amended["message_id"] != saved["message_id"]
            ws.send_json(
                {
                    "type": "rewind_message",
                    "view_id": amended["view_id"],
                    "message_id": amended["message_id"],
                }
            )
            assert ws.receive_json()["type"] == "rewound"
        with client.websocket_connect("/ws/compact_edit") as ws:
            ws.receive_json()
            replay = ws.receive_json()
    assert "private summary" not in str(replay)
    assert replay["entries"][0]["kind"] == "system"
    assert [e["text"] for e in replay["older_entries"] if e["kind"] == "user"] == [
        "original a",
        "original b",
    ]


def test_editing_an_earlier_message_drops_every_turn_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="hi there!"),
            AIMessage(content="nice to hear"),
            AIMessage(content="edited reply"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_edit_old?identity=1") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello", "request_id": "select"})
            [saved] = [
                e for e in _receive_until(ws, "tasks_changed") if e["type"] == "message_saved"
            ]
            target = {"view_id": saved["view_id"], "message_id": saved["message_id"]}
            ws.send_json({"type": "user_message", "text": "how are you"})
            _receive_until(ws, "tasks_changed")

            ws.send_json(
                {"type": "edit_message", **target, "request_id": "edit", "text": "hello, edited"}
            )
            _receive_until(ws, "tasks_changed")

        with client.websocket_connect("/ws/t_edit_old") as ws:
            ws.receive_json()  # state
            history = ws.receive_json()

    assert [e["text"] for e in history["entries"]] == ["hello, edited", "edited reply"]


def test_edit_message_rejects_an_out_of_range_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi there!")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_edit2") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

            ws.send_json({"type": "edit_message", "index": 5, "text": "no such turn"})
            error = ws.receive_json()

    assert error["type"] == "error"
    assert "Refresh or update Coscribe" in error["message"]


def test_rewind_message_truncates_without_regenerating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real, live-reported bug: the UI's "Rewind"
    button used to call edit_message with the turn's own unedited text,
    which truncates *and* immediately reruns it -- that's retry, not
    rewind. rewind_message must truncate and stop there, with no new turn
    (and so no new agent_message) following it."""
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="hi there!"), AIMessage(content="nice to hear")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_rewind1?identity=1") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "how are you", "request_id": "select"})
            [saved] = [
                e for e in _receive_until(ws, "tasks_changed") if e["type"] == "message_saved"
            ]
            target = {"view_id": saved["view_id"], "message_id": saved["message_id"]}

            # Rewind the second turn. Only that turn's own
            # "how are you"/"nice to hear" is discarded; the first turn is
            # untouched, and nothing regenerates in its place.
            ws.send_json({"type": "rewind_message", **target})
            rewound = ws.receive_json()

        with client.websocket_connect("/ws/t_rewind1") as ws:
            ws.receive_json()  # state
            history = ws.receive_json()

    assert rewound == {"type": "rewound", "index": 1, **target}
    assert _unstamped(history["entries"]) == [
        {"kind": "user", "text": "hello"},
        {"kind": "agent", "text": "hi there!"},
    ]


def test_rewind_message_rejects_an_out_of_range_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi there!")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_rewind2") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

            ws.send_json({"type": "rewind_message", "index": 5})
            error = ws.receive_json()

    assert error["type"] == "error"
    assert "Refresh or update Coscribe" in error["message"]


def test_grpc_metadata_overflow_recovers_by_rebuilding_the_agent_and_retrying(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real, live-reported bug: a long-lived Gemini
    session's gRPC channel accumulates something into its own metadata
    until a call fails with "429 ... Stream removed (received metadata
    size exceeds soft limit ...)" -- session.py's own
    _GRPC_METADATA_OVERFLOW_SIGNATURE comment has the full explanation.
    The turn must recover by rebuilding self.model/self.lg_agent and
    retrying once, not surface that error to the user on the first hit."""
    fake_model = GrpcMetadataOverflowThenSuccessModel(responses=[AIMessage(content="recovered")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_grpc_overflow") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            messages = _receive_until(ws, "tasks_changed")

    agent_message = next(m for m in messages if m["type"] == "agent_message")
    assert agent_message["text"] == "recovered"
    assert not any(m["type"] == "error" for m in messages)
    assert fake_model.calls == 2


def test_a_replayed_message_says_when_it_was_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from .helpers import _run_turn

    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="one"), AIMessage(content="two")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:

        def reload_history():
            with client.websocket_connect("/ws/t_sent_at") as ws:
                ws.receive_json()
                return ws.receive_json()["entries"]

        _run_turn(client, "t_sent_at", "hello")
        first = reload_history()
        _run_turn(client, "t_sent_at", "again")
        entries = reload_history()
        assert entries[:2] == first
        assert reload_history() == entries

    assert [entry["text"] for entry in entries] == ["hello", "one", "again", "two"]
    assert all(datetime.fromisoformat(entry["sent_at"]).tzinfo is not None for entry in entries)


def test_a_finished_turn_prunes_superseded_checkpoints_and_paging_still_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3
    import time

    def count() -> int:
        (db,) = tmp_path.rglob("runtime_lg_checkpoints.sqlite")
        with sqlite3.connect(db) as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM checkpoints WHERE thread_id = 't_prune'"
            ).fetchone()[0]

    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content=f"reply {i}") for i in range(4)]
        + [AIMessage(content="summary"), AIMessage(content="after")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_prune") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            for i in range(4):
                ws.send_json({"type": "user_message", "text": f"turn {i}"})
                _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "/compact"})
            assert ws.receive_json()["type"] == "compacted"
            ws.send_json({"type": "user_message", "text": "turn after"})
            _receive_until(ws, "tasks_changed")
            # The prune runs in the background once the turn lets go of the lock.
            deadline = time.monotonic() + 10
            while count() > 4 and time.monotonic() < deadline:
                time.sleep(0.05)
            remaining = count()
            ws.send_json({"type": "load_older_messages"})
            older = ws.receive_json()

    assert remaining <= 4
    assert [e["text"] for e in older["entries"] if e["kind"] == "user"] == [
        f"turn {i}" for i in range(4)
    ]


PICTURE = "data:image/png;base64,iVBORw0KGgo="


def test_an_edit_of_the_words_keeps_the_pictures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="seen"), AIMessage(content="seen again")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_edit_picture?identity=1") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json(
                {
                    "type": "user_message",
                    "text": "What is this",
                    "images": [PICTURE],
                    "request_id": "select",
                }
            )
            [saved] = [
                e for e in _receive_until(ws, "tasks_changed") if e["type"] == "message_saved"
            ]
            target = {"view_id": saved["view_id"], "message_id": saved["message_id"]}
            ws.send_json(
                {
                    "type": "edit_message",
                    **target,
                    "request_id": "edit",
                    "text": "What is marked here",
                }
            )
            _receive_until(ws, "tasks_changed")

        with client.websocket_connect("/ws/t_edit_picture") as ws:
            ws.receive_json()  # state
            history = ws.receive_json()

    assert history["entries"][0]["text"] == "What is marked here"
    assert history["entries"][0]["images"] == [PICTURE]


@pytest.mark.parametrize("command", ["/compact", "/clear"])
def test_the_context_figure_is_not_left_at_what_it_was_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    usage = UsageMetadata(
        input_tokens=49_000,
        output_tokens=1_000,
        total_tokens=50_000,
        input_token_details={"cache_read": 20_000},
    )
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="one " * 500, usage_metadata=usage),
            AIMessage(content="two " * 500, usage_metadata=usage),
            AIMessage(content="short summary"),
            AIMessage(
                content="next",
                usage_metadata=UsageMetadata(
                    input_tokens=14_000, output_tokens=10, total_tokens=14_010
                ),
            ),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_usage") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            for text in ("turn one", "turn two"):
                ws.send_json({"type": "user_message", "text": text})
                _receive_until(ws, "tasks_changed")
            url = "/api/threads/t_usage/context-breakdown"
            before = client.get(url).json()
            assert before["total_tokens"] == 50_000 and before["cache_read_tokens"] == 20_000
            ws.send_json({"type": "user_message", "text": command})
            if command == "/compact":
                saved = _receive_until(ws, "compacted")[-1]["tokens_saved"]
                reported = ws.receive_json()
                assert saved > 0
                assert reported["type"] == "usage" and reported["total_is_estimated"] is True
                assert reported["total_tokens"] == 50_000 - saved
            else:
                _receive_until(ws, "cleared")
            after = client.get(url).json()
            assert not after["has_usage"] and "cache_read_tokens" not in after
            if command == "/compact":
                assert after["total_tokens"] == reported["total_tokens"]
                ws.send_json({"type": "user_message", "text": "continue"})
                _receive_until(ws, "tasks_changed")
                fresh = client.get(url).json()
                assert fresh["total_tokens"] == 14_010 and fresh["has_usage"]
                assert not fresh["total_is_estimated"]

    assert after["total_tokens"] < 50_000
    assert after["total_is_estimated"] is True


@pytest.mark.parametrize("command", ["/compact", "/clear"])
def test_context_forgets_old_memory_even_without_reported_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    (tmp_path / "MEMORY.md").write_text("Use a short title.")
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok") for _ in range(3)])
    url = "/api/threads/notes/context-breakdown"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/notes") as ws:
            _receive_until(ws, "history")
            for text in ("one", "two"):
                ws.send_json({"type": "user_message", "text": text})
                _receive_until(ws, "tasks_changed")
            before = client.get(url).json()
            assert not before["has_usage"]
            assert any(g["key"] == "memory_files" for g in before["groups"])
            ws.send_json({"type": "user_message", "text": command})
            _receive_until(ws, "compacted" if command == "/compact" else "cleared")
            after = client.get(url).json()
            assert all(g["key"] != "memory_files" for g in after["groups"])


def test_saved_identity_survives_equal_text_edit_rewind_and_reload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = FakeToolCallingChatModel(
        responses=[AIMessage(text) for text in ("one", "two", "three")]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        path = "/ws/stable?identity=1"
        with client.websocket_connect(path) as ws:
            view = _receive_until(ws, "history")[-1]["view_id"]
            ids = []
            for request in ("first", "second"):
                ws.send_json({"type": "user_message", "text": "same", "request_id": request})
                events = _receive_until(ws, "tasks_changed")
                [saved] = [event for event in events if event["type"] == "message_saved"]
                assert saved["view_id"] == view and saved["request_id"] == request
                assert saved["message_id"] == model.received[-1][-1].id
                ids.append(saved["message_id"])
            assert ids[0] != ids[1]
        with client.websocket_connect(path) as ws:
            history = _receive_until(ws, "history")[-1]
            assert [e["message_id"] for e in history["entries"] if e["kind"] == "user"] == ids
            assert history["view_id"] != view
            ws.send_json(
                {
                    "type": "edit_message",
                    "text": "edited",
                    "request_id": "edit",
                    "message_id": ids[1],
                    "view_id": history["view_id"],
                }
            )
            [saved] = [
                e for e in _receive_until(ws, "tasks_changed") if e["type"] == "message_saved"
            ]
            assert saved["request_id"] == "edit" and saved["message_id"] not in ids
            assert [m.id for m in model.received[-1] if m.type == "human"] == [
                ids[0],
                saved["message_id"],
            ]
            ws.send_json(
                {
                    "type": "rewind_message",
                    "message_id": saved["message_id"],
                    "view_id": saved["view_id"],
                }
            )
            assert ws.receive_json() == {
                "type": "rewound",
                "index": 1,
                "message_id": saved["message_id"],
                "view_id": saved["view_id"],
            }
        with client.websocket_connect(path) as ws:
            entries = _receive_until(ws, "history")[-1]["entries"]
            assert [e["text"] for e in entries] == ["same", "one"]
            assert entries[0]["message_id"] == ids[0]
        assert len(model.received) == 3


@pytest.mark.parametrize("legacy_first", [True, False])
def test_stale_ordinal_and_mixed_selectors_never_retarget_after_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    legacy_first: bool,
) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage("one"), AIMessage("two")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        path = "/ws/windows"
        with client.websocket_connect(path) as seed:
            _receive_until(seed, "history")
            seed.send_json({"type": "user_message", "text": "before"})
            _receive_until(seed, "tasks_changed")
        paths = [path, path + "?identity=1"]
        if not legacy_first:
            paths.reverse()
        with (
            client.websocket_connect(paths[0]) as first,
            client.websocket_connect(paths[1]) as last,
        ):
            legacy, modern = (first, last) if legacy_first else (last, first)
            old = _receive_until(legacy, "history")[-1]
            assert "message_id" not in old["entries"][0] and "view_id" not in old
            shown = _receive_until(modern, "history")[-1]
            key = shown["entries"][0]["message_id"]
            for invalid in (
                {"index": 0},
                {"index": 0, "message_id": key},
                {"message_id": ""},
                {"message_id": "missing"},
            ):
                modern.send_json({"type": "rewind_message", "view_id": shown["view_id"], **invalid})
                assert modern.receive_json()["type"] == "error"
                replay = modern.receive_json()
                assert (
                    replay["view_id"] != shown["view_id"] and replay["entries"] == shown["entries"]
                )
                shown = replay
            modern.send_json(
                {
                    "type": "edit_message",
                    "message_id": key,
                    "text": "after",
                    "request_id": "new",
                    "view_id": shown["view_id"],
                }
            )
            events = _receive_until(last, "tasks_changed")
            if last is legacy:
                assert all(e["type"] != "message_saved" for e in events)
                events = [modern.receive_json()]
            [saved] = [e for e in events if e["type"] == "message_saved"]
            assert saved["message_id"] != key and saved["request_id"] == "new"
            for _ in range(2):
                legacy.send_json({"type": "rewind_message", "index": 0})
                assert legacy.receive_json()["type"] == "error"
                replay = legacy.receive_json()
                assert "view_id" not in replay
                assert [e["text"] for e in replay["entries"]] == ["after", "two"]
        with client.websocket_connect(path + "?identity=1") as ws:
            assert (
                _receive_until(ws, "history")[-1]["entries"][0]["message_id"] == saved["message_id"]
            )
        assert len(model.received) == 2


def test_legacy_replay_cannot_confirm_a_delayed_unpersisted_ordinal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage("one")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/unconfirmed") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "/plan"})
            _receive_until(ws, "state")
            ws.send_json({"type": "user_message", "text": "persisted"})
            _receive_until(ws, "tasks_changed")
            for _ in range(2):
                ws.send_json({"type": "rewind_message", "index": 0})
                assert ws.receive_json()["type"] == "error"
                replay = ws.receive_json()
                assert [e["text"] for e in replay["entries"]] == ["persisted", "one"]
        with client.websocket_connect("/ws/unconfirmed") as fresh:
            _receive_until(fresh, "history")
            fresh.send_json({"type": "rewind_message", "index": 0})
            assert fresh.receive_json()["type"] == "error"
            assert [e["text"] for e in fresh.receive_json()["entries"]] == ["persisted", "one"]
        assert len(model.received) == 1


@pytest.mark.parametrize("lang", ["en", "zh-CN"])
def test_reconnected_ordinal_cannot_edit_or_rewind_a_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lang: str
) -> None:
    """A tab can flush a queued action after receiving a completely fresh replay."""
    monkeypatch.chdir(tmp_path)
    model = FakeToolCallingChatModel(responses=[AIMessage(s) for s in ("one", "two", "three")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        client.post("/api/config", json={"updates": {"COSCRIBE_UI_LANGUAGE": lang}})
        path = "/ws/delayed"
        with client.websocket_connect(path) as old:
            _receive_until(old, "history")
            old.send_json({"type": "user_message", "text": "original"})
            _receive_until(old, "tasks_changed")
        with client.websocket_connect(path + "?identity=1") as other:
            visible = _receive_until(other, "history")[-1]
            original = visible["entries"][0]["message_id"]
            other.send_json(
                {
                    "type": "edit_message",
                    "message_id": original,
                    "view_id": visible["view_id"],
                    "request_id": "replace",
                    "text": "replacement",
                }
            )
            [receipt] = [
                e for e in _receive_until(other, "tasks_changed") if e["type"] == "message_saved"
            ]
            assert receipt["message_id"] != original
        with client.websocket_connect(path) as old:
            replay = _receive_until(old, "history")[-1]
            assert [e["text"] for e in replay["entries"]] == ["replacement", "two"]
            assert "view_id" not in replay
            for frame in (
                {"type": "edit_message", "index": 0, "text": "stale"},
                {"type": "rewind_message", "index": 0},
                {
                    "type": "rewind_message",
                    "message_id": receipt["message_id"],
                    "view_id": receipt["view_id"],
                },
            ):
                old.send_json(frame)
                error = old.receive_json()
                assert error["type"] == "error"
                assert (
                    "刷新页面或更新 Coscribe" if lang == "zh-CN" else "Refresh or update Coscribe"
                ) in error["message"]
                assert old.receive_json() == replay
            assert len(model.received) == 2
            old.send_json({"type": "user_message", "text": "continue"})
            _receive_until(old, "tasks_changed")
        with client.websocket_connect(path + "?identity=1") as current:
            entries = _receive_until(current, "history")[-1]["entries"]
            assert entries[0]["message_id"] == receipt["message_id"]
            assert [e["text"] for e in entries] == ["replacement", "two", "continue", "three"]
        assert len(model.received) == 3


@pytest.mark.parametrize("edit", [False, True])
def test_failed_reply_still_allows_changing_its_saved_input_on_the_same_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, edit: bool
) -> None:
    class FailsOnce(FakeToolCallingChatModel):
        failed: bool = False

        def _stream(self, *args, **kwargs):
            if self.i == 1 and not self.failed:
                self.failed = True
                raise ValueError("Synthetic provider error")
            yield from super()._stream(*args, **kwargs)

    model = FailsOnce(responses=[AIMessage("first reply"), AIMessage("edited reply")])
    path = "/ws/failed-reply?identity=1"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect(path) as ws:
            view = _receive_until(ws, "history")[-1]["view_id"]
            keys = []
            for request, end in (("first", "tasks_changed"), ("second", "error")):
                ws.send_json({"type": "user_message", "text": "same", "request_id": request})
                events = _receive_until(ws, end)
                [saved] = [event for event in events if event["type"] == "message_saved"]
                assert saved["view_id"] == view and saved["request_id"] == request
                keys.append(saved["message_id"])
            assert model.failed and keys[0] != keys[1]
            target = {"message_id": keys[1], "view_id": view}
            if edit:
                ws.send_json(
                    {"type": "edit_message", "text": "new", "request_id": "edit", **target}
                )
                while (event := ws.receive_json())["type"] != "message_saved":
                    assert event["type"] != "error"
                assert event["request_id"] == "edit" and event["message_id"] not in keys
                keys[1] = event["message_id"]
                _receive_until(ws, "tasks_changed")
            else:
                ws.send_json({"type": "rewind_message", **target})
                assert ws.receive_json() == {"type": "rewound", "index": 1, **target}
                keys.pop()
        with client.websocket_connect(path) as ws:
            entries = _receive_until(ws, "history")[-1]["entries"]
            assert [e["message_id"] for e in entries if e["kind"] == "user"] == keys
            assert [e["text"] for e in entries] == ["same", "first reply"] + (
                ["new", "edited reply"] if edit else []
            )
        assert model.i == (2 if edit else 1)


def test_a_pending_approval_still_blocks_rewinding_a_saved_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from .helpers import _tool_call

    call = _tool_call("waiting", "Write", {"path": "sample.txt", "content": "draft"})
    model = FakeToolCallingChatModel(
        responses=[AIMessage("first reply"), AIMessage("", tool_calls=[call]), AIMessage("denied")]
    )
    path = "/ws/approval-before-rewind?identity=1"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect(path) as ws:
            view = _receive_until(ws, "history")[-1]["view_id"]
            ws.send_json({"type": "user_message", "text": "first", "request_id": "one"})
            events = _receive_until(ws, "tasks_changed")
            [key] = [e["message_id"] for e in events if e["type"] == "message_saved"]
            ws.send_json({"type": "user_message", "text": "write", "request_id": "two"})
            pending = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "rewind_message", "message_id": key, "view_id": view})
            assert ws.receive_json()["type"] == "error"
            replay = _receive_until(ws, "history")[-1]
            assert replay["entries"][0]["message_id"] == key
            assert _receive_until(ws, "approval_required")[-1]["id"] == pending["id"]
            ws.send_json({"type": "approval_response", "id": pending["id"], "approved": False})
            events = _receive_until(ws, "tasks_changed")
            assert [e["text"] for e in events if e["type"] == "agent_message"] == ["denied"]
        assert model.i == 3 and not (tmp_path / "workspace" / "sample.txt").exists()


def test_scroll_reveals_editable_turns_without_changing_the_model_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage(f"Answer {i}") for i in range(22)])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/pages?identity=1") as ws:
            _receive_until(ws, "history")
            for i in range(21):
                ws.send_json({"type": "user_message", "text": f"Question {i}"})
                _receive_until(ws, "tasks_changed")
        with client.websocket_connect("/ws/pages?identity=1") as ws:
            full = _receive_until(ws, "history")[-1]["entries"]
        path = "/ws/pages?identity=1&pages=1"
        with client.websocket_connect(path) as ws:
            latest = _receive_until(ws, "history")[-1]
            assert latest["entries"] == full[2:] and latest["has_older"]
            assert "Question 0" in client.get("/api/threads/pages/export").text
            ws.send_json({"type": "load_older_messages", "page_cursor": latest["page_cursor"]})
            older = _receive_until(ws, "older_messages")[-1]
            assert older["page_cursor"] == latest["page_cursor"] and not older["has_more"]
            assert older["entries"] + latest["entries"] == full
            assert len(model.received) == 21
            ws.send_json({"type": "user_message", "text": "next", "request_id": "last"})
            _receive_until(ws, "tasks_changed")
            assert [m.id for m in model.received[-1] if m.type == "human"][:-1] == [
                row["message_id"] for row in full if row["kind"] == "user"
            ]
        with client.websocket_connect(path) as ws:
            replay = _receive_until(ws, "history")[-1]
            assert replay["page_cursor"] != latest["page_cursor"]
            ws.send_json({"type": "load_older_messages", "page_cursor": replay["page_cursor"]})
            earlier = _receive_until(ws, "older_messages")[-1]["entries"]
            assert earlier == full[:4]
            key = earlier[2]["message_id"]
            ws.send_json(
                {"type": "rewind_message", "message_id": key, "view_id": replay["view_id"]}
            )
            assert _receive_until(ws, "rewound")[-1]["message_id"] == key
        with client.websocket_connect(path) as ws:
            assert _receive_until(ws, "history")[-1]["entries"] == full[:2]
        assert len(model.received) == 22
