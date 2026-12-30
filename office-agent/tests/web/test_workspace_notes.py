"""Workspace Memory endpoints resolve the live folder and the version that was actually read."""

from pathlib import Path

import pytest

from coscribe.runtime import Environments
from coscribe.tools import WorkspaceScope

from .helpers import FakeToolCallingChatModel, _client_lg

BASE = "/api/threads/notes/memory"
NOTE = BASE + "/files/team.md"


def test_file_round_trip_rejects_stale_deletes_and_saves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.get(BASE)
        assert response.headers["Cache-Control"] == "no-store"
        initial = response.json()
        assert initial["files"] == [] and not initial["auto"]
        assert not (root / ".coscribe/memory").exists()
        folder = {"workspace": initial["workspace"]}
        prefs = dict(**folder, expected_revision=initial["revision"], goal="Reports", auto=True)
        assert client.put(BASE, json=prefs).json()["auto"]
        assert client.put(BASE, json=prefs).status_code == 409
        data = dict(**folder, text="Quarterly", expected_revision=None)
        result = client.put(NOTE, json=data).json()
        assert result["trusted"]
        assert client.get(NOTE, params=folder).json() == result
        assert client.put(NOTE, json=data).status_code == 409
        assert client.put(BASE + "/files/file.txt", json=data).status_code == 422
        assert client.get(BASE + "/files/missing.md", params=folder).status_code == 404
        path = root / ".coscribe/memory/team.md"
        path.write_bytes(b"Outside")
        version = dict(**folder, expected_revision=result["revision"])
        assert client.put(NOTE, json=dict(**version, text="Later")).status_code == 409
        assert client.request("DELETE", NOTE, json=version).status_code == 409
        assert path.read_bytes() == b"Outside"
        new = client.get(NOTE, params=folder).json()
        assert not new["trusted"]
        version["expected_revision"] = new["revision"]
        assert client.put(NOTE, json=dict(**version, text=new["text"])).json()["trusted"]
        assert client.request("DELETE", NOTE, json=version).is_success
        assert not path.exists()


def test_changed_workspace_does_not_follow_an_old_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        folder = {"workspace": client.get(BASE).json()["workspace"]}
        data = dict(**folder, expected_revision=None, text="Don't move this")
        assert client.put(NOTE, json=data).is_success
        environments = Environments(tmp_path / "state")
        environments.assign("notes", environments.with_folders([str(other)], "Other"))
        assert client.get(NOTE, params=folder).status_code == 409
        assert client.put(NOTE, json=data).status_code == 409
        assert not (other / ".coscribe").exists()
        assert client.get(BASE).json()["files"] == []
        other.rmdir()
        assert client.get(BASE).status_code == 403


def test_archive_requires_the_reviewed_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        folder = {"workspace": client.get(BASE).json()["workspace"]}
        index = BASE + "/files/MEMORY.md"
        text = "- Completed: 2026 annual report\n" * 440
        first = client.put(index, json=dict(**folder, expected_revision=None, text=text)).json()
        body = dict(**folder, expected_revision=first["revision"])
        url = BASE + "/archive"
        archived = client.post(url, json=body).json()
        assert len(archived["text"].encode()) < 12288
        assert client.post(url, json=body).status_code == 409


def test_memory_is_protected_from_file_tools(tmp_path: Path) -> None:
    scope = WorkspaceScope(tmp_path)
    for name in (".coscribe/memory", ".coscribe/memory/foo.md", ".COSCRIBE/Memory/nested/x.md"):
        with pytest.raises(PermissionError):
            scope.resolve(name, write=True)
    assert scope.resolve("team/memory.md", write=True) == tmp_path / "team/memory.md"
