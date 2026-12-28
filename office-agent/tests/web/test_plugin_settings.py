"""One Settings identity from upload through invocation, without activating declarations."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until


def archive(name: str, files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        package.writestr("plugin.json", json.dumps({"name": name, "version": "1.0.0"}))
        for path, text in files.items():
            package.writestr(path, text)
    return buffer.getvalue()


def test_settings_routes_never_connect_or_grant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "mcp.json"
    declarations = {
        "alpha": {"url": "https://example.org/mcp"},
        "beta": {"command": "test-local", "args": ["local"]},
        "gamma": {"url": "https://other.example.org/mcp"},
    }
    plugin = archive("connections", {".mcp.json": json.dumps({"mcpServers": declarations})})
    with _client_lg(
        tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[]), mcp_config_path=config
    ) as client:
        assert client.post(
            "/api/skills/upload", files={"file": ("sample.plugin", plugin)}
        ).is_success
        assert not config.exists()
        assert not client.get("/api/mcp/servers").json()

        def connection_package():
            return next(
                p for p in client.get("/api/skills/packages").json() if p["name"] == "connections"
            )

        assert all("server" not in row for row in connection_package()["components"])
        # Saved offline configurations only, no running service.
        config.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "alpha": {"server_url": "https://example.org/mcp"},
                        "beta": {"command": "test-local", "args": ["local"]},
                        "gamma": {"server_url": "https://example.org/mcp"},
                    }
                }
            ),
            encoding="utf-8",
        )
        original = config.read_bytes()
        package = connection_package()
        assert package["origin"] == "custom"
        assert {r["name"]: r.get("server") for r in package["components"]} == {
            "alpha": "alpha",
            "beta": "beta",
            "gamma": None,
        }
        assert all(
            not {"command", "args", "endpoint"}.intersection(row) for row in package["components"]
        )
        assert config.read_bytes() == original
        assert client.delete(
            "/api/skills/connections", params={"plugin": "true", "source_id": package["source_id"]}
        ).is_success
        assert config.read_bytes() == original
        assert not (tmp_path / "skills/connections").exists()


def test_unsupported_only_and_builtin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        plugin = archive(
            "inert", {"hooks.json": "{}", "commands/hello.md": "hello", "agents/agent.md": "hi"}
        )
        assert (
            client.post("/api/skills/upload", files={"file": ("inert.zip", plugin)}).status_code
            == 400
        )
        assert not (tmp_path / "skills/inert").exists()
        [browser] = client.get("/api/skills/builtins").json()
        assert browser["id"] == "browser" and browser["tools"]
        assert client.post(
            "/api/skills/builtins/browser/enabled", json={"enabled": False}
        ).status_code in (404, 405)


def test_settings_commands_and_invocation_agree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        for owner in ("one", "two"):
            plugin = archive(
                owner,
                {
                    "skills/onboarding/SKILL.md": (
                        f"---\nname: onboarding\ndescription: start\n---\nFrom {owner}"
                    )
                },
            )
            assert client.post(
                "/api/skills/upload", files={"file": (owner + ".zip", plugin)}
            ).is_success
        first, second = sorted(
            [s for s in client.get("/api/skills").json() if s["name"] == "onboarding"],
            key=lambda s: s["identity"],
        )
        assert first["conflict"] and second["conflict"]
        assert {s["identity"] for s in (first, second)} == {"one:onboarding", "two:onboarding"}
        assert first["package_id"] != second["package_id"]
        commands = {c["name"] for c in client.get("/api/commands").json()}
        assert {"one:onboarding", "two:onboarding"} <= commands and "onboarding" not in commands
        for member in (first, second):
            path = f"/api/skills/{member['identity']}/files/SKILL.md"
            assert (
                client.get(path, params={"source_id": member["source_id"]})
                .json()["content"]
                .endswith("From " + member["plugin"])
            )
        assert client.get(path, params={"source_id": first["source_id"]}).status_code == 404
        for source, expected in [(second, 404), (first, 200)]:
            assert (
                client.post(
                    "/api/skills/one:onboarding/enabled",
                    params={"source_id": source["source_id"]},
                    json={"enabled": False},
                ).status_code
                == expected
            )
        commands = {c["name"] for c in client.get("/api/commands").json()}
        assert "two:onboarding" in commands and {"one:onboarding", "onboarding"}.isdisjoint(
            commands
        )
        with client.websocket_connect("/ws/t_onboarding") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "/two:onboarding hello"})
            _receive_until(ws, "tasks_changed")
        human = [m for m in model.received[0] if isinstance(m, HumanMessage)]
        assert "From two" in human[-1].content and "From one" not in human[-1].content
        assert (
            client.delete(
                "/api/skills/two", params={"plugin": "true", "source_id": first["package_id"]}
            ).status_code
            >= 400
        )
