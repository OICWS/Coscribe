from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until


def test_plugin_commands_follow_enabled_skills_in_open_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for plugin in ("alpha", "beta"):
        path = tmp_path / "skills" / plugin / "skills" / "report"
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text(
            f"---\nname: {plugin}\ndescription: {plugin}\n---\nRun {plugin}"
        )
    model = FakeToolCallingChatModel(responses=[AIMessage(content="done")])
    with _client_lg(tmp_path, monkeypatch, model) as client:

        def commands() -> dict[str, str]:
            return {
                item["name"]: item["description"]
                for item in client.get("/api/commands").json()
                if item["description"] in ("alpha", "beta")
            }

        assert commands() == {"report": "alpha", "beta-report": "beta"}
        with client.websocket_connect("/ws/t_slugs") as ws:
            ws.receive_json()
            ws.receive_json()
            assert client.post("/api/skills/beta/enabled", json={"enabled": False}).is_success
            assert commands() == {"report": "alpha"}
            ws.send_json({"type": "user_message", "text": "/report check"})
            _receive_until(ws, "tasks_changed")
        assert "Run alpha" in str(model.received[0][-1].content)
