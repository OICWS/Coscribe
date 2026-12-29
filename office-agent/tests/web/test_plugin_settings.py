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


def test_connector_setup_is_scoped_to_the_clicked_declaration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "mcp.json"
    declarations = {
        "notes": {"url": "https://mcp.notion.com/mcp"},
        "issues": {"server_url": "https://mcp.linear.app/mcp"},
        "notion": {"url": "https://other.example/mcp", "headers": {"X-Key": "private"}},
        "runner": {"command": "demo", "args": ["--dir", "My Files"], "env": {"KEY": "private"}},
    }
    plugin = archive("services", {".mcp.json": json.dumps({"mcpServers": declarations})})
    with _client_lg(
        tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[]), mcp_config_path=config
    ) as client:
        assert client.post(
            "/api/skills/upload", files={"file": ("services.zip", plugin)}
        ).is_success
        package = next(
            p for p in client.get("/api/skills/packages").json() if p["name"] == "services"
        )
        rows = {p["name"]: p for p in package["components"]}
        assert rows["notes"]["catalog"] == "notion"
        assert rows["issues"]["catalog"] == "linear"
        assert "catalog" not in rows["notion"]
        assert "private" not in json.dumps(package)

        def setup(name, **changes):
            row = rows[name]
            params = {
                "source_id": package["source_id"],
                "name": name,
                "path": row["path"],
                "kind": row["kind"],
                **changes,
            }
            return client.get("/api/skills/connector-setup", params=params)

        assert setup("notion").json() == {"server_url": "https://other.example/mcp"}
        assert setup("runner").json() == {"command": "demo", "args": ["--dir", "My Files"]}
        assert setup("runner", source_id="missing").status_code == 404
        assert setup("runner", path="elsewhere").status_code == 404
        assert setup("runner", kind="connector").status_code == 404
        assert not config.exists()
        assert not client.get("/api/mcp/servers").json()


def test_unique_plugin_slash_command_uses_short_name_until_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plugin = archive(
        "hr", {"skills/leave/SKILL.md": "---\nname: leave\ndescription: PTO\n---\nLeave"}
    )
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.post("/api/skills/upload", files={"file": ("hr.zip", plugin)}).is_success
        commands = {c["name"] for c in client.get("/api/commands").json()}
        assert "leave" in commands and "hr:leave" not in commands
        with client.websocket_connect("/ws/t_disabled_slash") as ws:
            ws.receive_json()
            ws.receive_json()
            assert client.post("/api/skills/hr:leave/enabled", json={"enabled": False}).is_success
            commands = {c["name"] for c in client.get("/api/commands").json()}
            assert {"leave", "hr:leave"}.isdisjoint(commands)
            for command in ("/leave", "/hr:leave"):
                ws.send_json({"type": "user_message", "text": command})
                error = _receive_until(ws, "error")[-1]
                assert f"Unknown command: {command}." in error["message"]
            assert not model.received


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


def test_uploaded_copy_cannot_take_over_builtin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.conversation.capability_guard import held_plugin_tools
    from coscribe.tools import all_skills

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:

        def copies():
            return {
                row["origin"]: row
                for row in client.get("/api/skills").json()
                if row["plugin"] == "pptx-pages"
            }

        shipped = copies()["builtin"]
        url = "/api/skills/pptx-pages"
        package = client.get(
            url + "/export", params={"plugin": True, "source_id": shipped["package_id"]}
        )
        assert package.is_success
        assert client.post(
            "/api/skills/upload", files={"file": ("pages.zip", package.content)}
        ).is_success
        rows = copies()
        builtin, upload = rows["builtin"], rows["custom"]
        assert builtin["identity"] == shipped["identity"] != upload["identity"]
        inventory = all_skills(tmp_path / "skills")
        for row in (builtin, upload):
            name = row["identity"]
            skill = inventory.lookup()[name]
            assert inventory.lookup(commands=True)[skill.command] is skill
            assert skill.builtin == (row is builtin)
            assert client.get(
                f"/api/skills/{name}/files/SKILL.md", params={"source_id": row["source_id"]}
            ).is_success
            assert skill.command in {c["name"] for c in client.get("/api/commands").json()}
        assert shipped["name"] not in inventory.lookup()
        assert client.post(
            f"/api/skills/{builtin['identity']}/enabled",
            params={"source_id": builtin["source_id"]},
            json={"enabled": False},
        ).is_success
        disabled = copies()
        assert not disabled["builtin"]["enabled"] and disabled["custom"]["enabled"]
        assert "BuildPresentation" in held_plugin_tools({upload["identity"]})
        assert client.delete(
            url, params={"plugin": True, "source_id": upload["package_id"]}
        ).is_success
        assert not copies()["builtin"]["enabled"]
        assert len(copies()) == 1


def test_one_package_can_contain_two_skills_with_the_same_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import all_skills, build_skill_tools

    teams = ("sales", "engineering")
    package = archive(
        "kit",
        {
            f"skills/{team}/SKILL.md": f"---\nname: onboarding\ndescription: Join\n---\nFor {team}"
            for team in teams
        },
    )
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.post("/api/skills/upload", files={"file": ("kit.zip", package)}).is_success

        def members():
            return {
                row["source_id"].rsplit("/", 1)[-1]: row
                for row in client.get("/api/skills").json()
                if row["plugin"] == "kit"
            }

        rows = members()
        assert set(rows) == set(teams)
        assert {r["identity"] for r in rows.values()} == {
            f"kit:skills:{team}:onboarding" for team in teams
        }
        inventory = all_skills(tmp_path / "skills")
        load, read = build_skill_tools(inventory)
        with pytest.raises(ValueError):
            load("kit:onboarding")
        for team, row in rows.items():
            key = row["identity"]
            assert load(key).endswith(f"For {team}")
            assert read(key, "SKILL.md").endswith(f"For {team}")
            assert inventory.lookup(commands=True)[f"kit:{team}"] is inventory.lookup()[key]
            response = client.get(
                f"/api/skills/{key}/files/SKILL.md", params={"source_id": row["source_id"]}
            )
            assert response.json()["content"].endswith(f"For {team}")

        sales = rows["sales"]
        assert client.post(
            f"/api/skills/{sales['identity']}/enabled",
            params={"source_id": sales["source_id"]},
            json={"enabled": False},
        ).is_success
        updated = members()
        assert not updated["sales"]["enabled"] and updated["engineering"]["enabled"]
        assert updated["engineering"]["identity"] == rows["engineering"]["identity"]
        commands = {c["name"] for c in client.get("/api/commands").json()}
        assert "kit:engineering" in commands and "kit:sales" not in commands


def test_external_plugin_preview_install_and_matching_use_the_reviewed_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import plugin_sources

    from ..test_external_plugin_sources import ID, SHA, URL, marketplace, target
    from ..test_plugin_resolution import _skill

    spec = {"source": "git-subdir", "url": URL, "path": "kit"}
    files = marketplace(spec)
    monkeypatch.setattr(plugin_sources, "_download", files.__getitem__)
    config = tmp_path / "mcp.json"
    listing = "/api/skills/plugins"
    url = f"{listing}/{ID}"
    address = {"address": "acme/plugins"}
    with _client_lg(
        tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[]), mcp_config_path=config
    ) as client:
        assert client.post("/api/skills/sources", json=address).json()["plugins"] == 4
        rows = {r["id"]: r for r in client.get(listing).json()}
        assert rows[ID]["status"] == "pending"
        assert rows["gh:acme:plugins:editor"]["status"] == "command"
        assert client.post(url).status_code == 400
        assert client.get(url).json()["status"] == "pending"
        assert (
            client.post(f"{url}/resolve", headers={"x-coscribe-token": "wrong"}).status_code == 403
        )
        assert client.get(url).json()["status"] == "pending"
        assert client.post(f"{url}/resolve").json()["status"] == "pin_failed"
        files.update(
            target(
                {
                    "kit/skills/tidy/SKILL.md": _skill("tidy"),
                    "kit/.claude-plugin/plugin.json": b'{"license":"MIT"}',
                    "kit/.mcp.json": b'{"mcpServers":{"local":{"command":"never-run"}}}',
                    "LICENSE.md": b"terms",
                }
            )
        )
        assert client.get(url).json()["status"] == "pin_failed"
        info = client.post(f"{url}/resolve").json()
        assert info == client.get(url).json()
        assert (info["source"], info["repo"], info["source_path"]) == (
            "acme/plugins",
            "team/notes",
            "kit",
        )
        assert (info["commit"], info["license"], info["license_file"]) == (SHA, "MIT", "LICENSE.md")
        assert not info["installed"] and not info["updated"]
        preview = f"{url}/files/skills/tidy/SKILL.md"
        pin = {"commit": info["revision"]}
        assert client.get(preview, params=pin).json()["content"] == _skill("tidy").decode()
        for stale in ({}, {"commit": SHA}, {"commit": "other:" + SHA}):
            assert client.get(preview, params=stale).status_code == 409
            assert client.post(url, params=stale).status_code == 400
        assert client.post(url, params=pin).json() == {"added": ["tidy"]}
        installed = client.get(url).json()
        assert installed["installed"] and installed["added"] == 1
        assert not installed["update_available"]
        assert not client.get("/api/mcp/servers").json() and not config.exists()
        files.update(marketplace({**spec, "path": "other"}))
        client.post("/api/skills/sources", json=address)
        assert not client.get(url).json()["installed"]


def test_marketplace_selection_change_shows_update_at_the_same_package_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import plugin_sources

    from ..test_external_plugin_sources import ID, SHA, URL, marketplace, target
    from ..test_plugin_resolution import _skill

    spec = {"source": "url", "url": URL, "sha": SHA}
    files = marketplace(spec, selection=["skills/old"])
    files.update(target({f"skills/{n}/SKILL.md": _skill(n) for n in ("old", "new")}))
    monkeypatch.setattr(plugin_sources, "_download", files.__getitem__)
    listing = "/api/skills/plugins"
    url = f"{listing}/{ID}"
    address = {"address": "acme/plugins"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        client.post("/api/skills/sources", json=address)
        first = client.post(f"{url}/resolve").json()
        pin = {"commit": first["revision"]}
        assert client.post(url, params=pin).json() == {"added": ["old"]}
        assert not client.get(url).json()["update_available"]

        # Only the marketplace changes. Both skills exist in the same upstream tree.
        for key, data in marketplace(spec, selection=["skills/new"]).items():
            files[key.replace("c0ffee", "decade")] = data.replace(b"c0ffee", b"decade")
        client.post("/api/skills/sources", json=address)
        row = next(item for item in client.get(listing).json() if item["id"] == ID)
        assert row["installed"] and row["update_available"]
        current = client.post(f"{url}/resolve").json()
        assert first["commit"] == current["commit"] == SHA
        assert current["revision"] != first["revision"]
        assert current["skills"] == ["new"] and current["added"] == 0
        assert current["installed"] and current["update_available"]
        assert client.get(f"{url}/files/skills/new/SKILL.md", params=pin).status_code == 409
