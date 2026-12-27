"""Settings and the model must resolve the same plugin without changing grants."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from coscribe.conversation.capability_guard import held_plugin_tools

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _settings


def _skill(body: str) -> str:
    return f"---\nname: Review\ndescription: {body}\n---\n{body}"


def _zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, contents in files.items():
            z.writestr(name, contents)
    return buffer.getvalue()


def test_choose_duplicate_without_enabling_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tmp_path / "skills" / "z-existing"
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text(_skill("original"))
    model = FakeToolCallingChatModel(responses=[AIMessage(content="done")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        client.post("/api/skills/Review/enabled", json={"enabled": False})
        archive = _zip(
            {"plugin.json": '{"name":"a-new"}', "skills/report/SKILL.md": _skill("new body")}
        )
        assert client.post("/api/skills/upload", files={"file": ("a.plugin", archive)}).is_success
        choices = [s for s in client.get("/api/skills").json() if s["name"] == "Review"]
        assert len(choices) == 2 and all(s["conflict"] and not s["enabled"] for s in choices)
        assert {s["origin"] for s in choices} == {"custom", "local"}
        assert [s["description"] for s in choices if s["selected"]] == ["original"]
        url = "/api/skills/Review/select"
        assert client.post(url, json={"source_id": "../escape"}).status_code == 404
        assert client.post(url, json={"source_id": choices[0]["source_id"]}).is_success
        assert all(
            not s["enabled"] for s in client.get("/api/skills").json() if s["name"] == "Review"
        )
        assert client.post(url, json={"source_id": choices[1]["source_id"]}).is_success
        client.post("/api/skills/Review/enabled", json={"enabled": True})
        with client.websocket_connect("/ws/t_same_name") as ws:
            ws.receive_json()
            ws.receive_json()
            assert client.post(url, json={"source_id": choices[0]["source_id"]}).is_success
            ws.send_json({"type": "user_message", "text": "/report check"})
            _receive_until(ws, "tasks_changed")
        assert "new body" in str(model.received[0][-1].content)
        assert "new body" in client.get("/api/skills/Review/files/SKILL.md").json()["content"]
        commands = [c["name"] for c in client.get("/api/commands").json()]
        assert "report" in commands and "z-existing" not in commands
        client.post("/api/skills/Review/enabled", json={"enabled": False})
        assert client.delete("/api/skills/a-new?plugin=true").is_success
        assert not next(s for s in client.get("/api/skills").json() if s["name"] == "Review")[
            "enabled"
        ]


def test_mixed_plugin_and_metadata_only_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parts = {
        "plugin.json": json.dumps({"name": "suite", "connectors": [{"name": "calendar"}]}),
        ".mcp.json": json.dumps(
            {"mcpServers": {"local": {"command": "never-run", "env": {"TOKEN": "private"}}}}
        ),
        "hooks/hooks.json": json.dumps({"hooks": {"PreToolUse": [{"command": "never-run"}]}}),
        "agents/desk.md": "---\nname: Desk\ndescription: Triage\n---\n",
        "commands/book.md": "Schedule",
    }
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        for has_skill in (False, True):
            if has_skill:
                parts["skills/review/SKILL.md"] = _skill("read")
            response = client.post("/api/skills/upload", files={"file": ("suite.zip", _zip(parts))})
            assert response.status_code == 200
            packages = client.get("/api/skills/packages").json()
            package = next(p for p in packages if p["name"] == "suite")
            kinds = {c["kind"] for c in package["components"]}
            assert kinds == {"hook", "mcp", "command", "agent", "connector"} | (
                {"skill"} if has_skill else set()
            )
            assert "private" not in str(package) and "never-run" not in str(package)
            assert package["origin"] == "custom" and not package["tools"]
            assert not (tmp_path / "state" / "mcp.json").exists()
            args = {"plugin": "true", "source_id": package["source_id"]}
            assert (
                "agents/desk.md"
                in client.get("/api/skills/suite/files", params=args).json()["files"]
            )
            assert (
                client.get("/api/skills/suite/files/agents/desk.md", params=args).json()["content"]
                == parts["agents/desk.md"]
            )
            assert client.get("/api/skills/suite/export", params=args).is_success
            assert (
                client.delete(
                    "/api/skills/suite", params={**args, "source_id": "builtin/suite"}
                ).status_code
                == 400
            )
            assert client.delete("/api/skills/suite", params=args).is_success


def test_builtin_collision_cannot_appropriate_a_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "skills" / "other" / "skills" / "override"
    folder.mkdir(parents=True)
    (folder.parent.parent / "plugin.json").write_text(
        '{"name":"other","coscribe":{"tools":["BuildPresentation"]}}'
    )
    (folder / "SKILL.md").write_text(_skill("external").replace("Review", "PPTX Pages"))
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        choices = [s for s in client.get("/api/skills").json() if s["name"] == "PPTX Pages"]
        assert len(choices) == 2 and choices[0]["selected"] and not choices[1]["selected"]
        assert not choices[1]["plugin_info"]["tools"]
        assert client.post(
            "/api/skills/PPTX%20Pages/select", json={"source_id": choices[1]["source_id"]}
        ).is_success
        assert (
            client.get("/api/skills/PPTX%20Pages/files/SKILL.md")
            .json()["content"]
            .endswith("external")
        )

        assert "BuildPresentation" in held_plugin_tools({"PPTX Pages"}, _settings(tmp_path))


def test_official_skill_does_not_silently_skip_a_local_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import skill_catalog

    from ..test_skill_catalog import _plugin_catalog

    catalog, served = _plugin_catalog()
    monkeypatch.setattr(skill_catalog, "load_catalog", lambda: catalog)
    monkeypatch.setattr(skill_catalog, "_download", served.__getitem__)
    old = tmp_path / "skills" / "one"
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text(
        _skill("my existing skill").replace("Review", "one"), encoding="utf-8"
    )
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.post("/api/skills/plugins/pl").json() == {"added": ["one", "two"]}
        copies = [s for s in client.get("/api/skills").json() if s["name"] == "one"]
        assert len(copies) == 2
        assert {s["origin"] for s in copies} == {"official", "local"}
        assert next(s["description"] for s in copies if s["selected"]) == "my existing skill"
        assert client.post("/api/skills/plugins/pl").json() == {"added": []}
    assert (old / "SKILL.md").is_file()
