"""Rules edited in the workspace dialog are visible to real approval decisions."""

from pathlib import Path

import pytest

from coscribe.conversation import WorkspaceFolders, WorkspacePermissions
from coscribe.runtime import Environments

from .helpers import FakeToolCallingChatModel, _client_lg

URL = "/api/threads/reports/rules"


def test_confirm_change_and_revoke_one_permission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    folders = WorkspaceFolders(tmp_path / "state")

    def decide(path: str) -> str | None:
        permissions = WorkspacePermissions(folders.accepted_settings(root), root)
        choice = permissions.decide("Write", {"path": path}, "WRITE_LOCAL")
        return choice[0] if choice else None

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        initial = client.get(URL).json()
        assert initial["editable"] and not initial["rules"]
        assert (
            initial["workspace"] == client.get(URL.replace("rules", "memory")).json()["workspace"]
        )
        data = {
            "workspace": initial["workspace"],
            "expected_revision": initial["revision"],
            "id": None,
            "verdict": "allow",
            "rule": "Edit(drafts/**)",
            "description": "Drafts",
        }
        assert client.put(URL, json={**data, "rule": "Edit(*)"}).status_code == 422
        assert not (root / ".coscribe/settings.json").exists()
        view = client.put(URL, json=data).json()
        assert decide("drafts/one.md") == "allow"
        assert decide("approved/one.md") is None
        assert client.put(URL, json=data).status_code == 409
        row = view["rules"][0]
        assert row["description"] == "Drafts"
        data.update(id=row["id"], expected_revision=view["revision"], verdict="deny")
        revised = client.put(URL, json=data).json()
        assert revised["rules"][0]["id"] == row["id"]
        assert decide("drafts/one.md") == "deny"
        key = {
            "id": row["id"],
            "expected_revision": revised["revision"],
            "workspace": data["workspace"],
        }
        assert client.request("DELETE", URL, json=key).json()["rules"] == []
        assert decide("drafts/one.md") is None


def test_unreviewed_workspace_and_stale_or_missing_grants_do_not_accept_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    folder = root / ".coscribe"
    folder.mkdir(parents=True)
    connector = folder / "mcp.json"
    connector.write_bytes(b"{}")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        view = client.get(URL).json()
        assert not view["editable"]
        data = {
            "workspace": view["workspace"],
            "expected_revision": view["revision"],
            "id": None,
            "rule": "Write",
            "description": "All locations",
            "verdict": "allow",
        }
        assert client.put(URL, json=data).status_code == 403
        assert connector.read_bytes() == b"{}"
        assert not (folder / "settings.json").exists()
        other = tmp_path / "elsewhere"
        other.mkdir()
        envs = Environments(tmp_path / "state")
        envs.assign("reports", envs.with_folders([str(other)], "Other"))
        assert client.put(URL, json=data).status_code == 409
        assert not (other / ".coscribe").exists()
        other.rmdir()
        assert client.get(URL).status_code == 403
