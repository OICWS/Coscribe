"""The value chosen in Context is the trigger bound into this conversation's agent."""

from pathlib import Path
from typing import Any

import pytest

from coscribe.conversation import agent_assembly
from coscribe.conversation.thread_meta import ThreadMetaStore

from .helpers import FakeToolCallingChatModel, _client_lg, _FakeContextWindowClient

DETAILS = "/api/threads/review/context-breakdown"
CHANGE = "/api/threads/review/context-compact"


def test_compact_setting_follows_its_thread_and_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    thresholds: list[int] = []
    build = agent_assembly.build_langgraph_agent

    def capture(*args: Any, **kwargs: Any) -> Any:
        thresholds.append(kwargs["auto_compact_tokens"])
        return build(*args, **kwargs)

    monkeypatch.setattr(agent_assembly, "build_langgraph_agent", capture)
    fake = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake) as client:
        initial = client.get(DETAILS).json()
        assert initial["compact_at"] == initial["compact_auto"] == 102_400
        assert initial["total_is_estimated"]
        for invalid in (90, 0, 45.5, "60", True):
            assert client.put(CHANGE, json={"percent": invalid}).status_code == 422
        assert client.put(CHANGE, json={}).status_code == 422
        result = client.put(CHANGE, json={"percent": 60}).json()
        assert result["compact_at"] == thresholds[-1] == 76_800
        assert result["compact_percent"] == 60
        assert result["compact_auto"] == 102_400
        assert client.get(DETAILS.replace("review", "other")).json()["compact_percent"] is None

    monkeypatch.setattr(_FakeContextWindowClient, "get_context_window", lambda self, model: 80_000)
    with _client_lg(tmp_path, monkeypatch, fake) as client:
        assert client.get(DETAILS).json()["compact_at"] == thresholds[-1] == 48_000
        reset = client.put(CHANGE, json={"percent": None}).json()
        assert reset["compact_at"] == thresholds[-1] == 64_000
        assert reset["compact_percent"] is None


def test_threshold_write_failure_keeps_the_active_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(*args: Any, **kwargs: Any) -> None:
        raise OSError("disk full")

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.put(CHANGE, json={"percent": 60}).is_success
        with monkeypatch.context() as patch:
            patch.setattr(ThreadMetaStore, "update", unavailable)
            assert client.put(CHANGE, json={"percent": 50}).status_code == 503
            assert client.get(DETAILS).json()["compact_percent"] == 60
        assert ThreadMetaStore(tmp_path / "state").get("review")["compact_percent"] == 60
