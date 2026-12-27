"""Acceptance checks that cross the source, management and runtime boundaries."""

from pathlib import Path

import pytest

from coscribe.tools import plugin_sources

from ..test_plugin_sources import fake_github
from .helpers import FakeToolCallingChatModel, _client_lg


def test_preview_and_refresh_preserve_local_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = fake_github()
    monkeypatch.setattr(plugin_sources, "_download", files.__getitem__)
    path = "/api/skills/plugins/gh:acme:plugins:notes"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        address = {"address": "acme/plugins"}
        assert client.post("/api/skills/sources", json=address).is_success
        detail = client.get(path).json()
        [skill] = detail["skill_details"]
        assert skill["path"] == "skills/tidy/SKILL.md"
        content = client.get(f"{path}/files/{skill['path']}").json()["content"]
        params = {"commit": "stale"}
        assert client.post(path, params=params).status_code == 400
        assert client.get(f"{path}/files/{skill['path']}", params=params).status_code == 409
        assert not (tmp_path / "skills" / "notes").exists()
        assert client.post(path, params={"commit": detail["commit"]}).json() == {"added": ["tidy"]}
        installed = tmp_path / "skills" / "notes" / skill["path"]
        assert installed.read_text(encoding="utf-8") == content
        assert not client.get(path).json()["update_available"]
        local = content + "\nMy local edits"
        installed.write_text(local, encoding="utf-8")
        files.update(
            {
                url.replace("c0ffee", "c0ffee22"): body.replace(b"c0ffee", b"c0ffee22")
                for url, body in files.items()
            }
        )
        assert client.post("/api/skills/sources", json=address).is_success
        refreshed = client.get(path).json()
        assert refreshed["installed"] and refreshed["update_available"]
        assert client.post(path).status_code == 400
        assert installed.read_text(encoding="utf-8") == local


def test_same_name_requests_bind_to_the_inspected_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("a", "b"):
        dest = tmp_path / "skills" / key
        dest.mkdir(parents=True)
        (dest / "SKILL.md").write_text(
            f"---\nname: Shared\ndescription: Copy {key}\n---\n{key}", encoding="utf-8"
        )
    path = "/api/skills/Shared"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        old = {"source_id": "user/a"}
        assert client.post(path + "/select", json=old).is_success
        assert client.post(path + "/select", json={"source_id": "user/b"}).is_success
        assert client.get(path + "/files/SKILL.md", params=old).json()["content"].endswith("a")
        assert client.get(path + "/files/SKILL.md").json()["content"].endswith("b")
        stale = client.post(path + "/enabled", params=old, json={"enabled": False})
        assert stale.status_code == 409
        assert client.delete(path, params=old).is_success
        assert not (tmp_path / "skills" / "a").exists()
        assert (tmp_path / "skills" / "b" / "SKILL.md").exists()
        assert client.delete(path, params=old).status_code == 400
        [row] = [s for s in client.get("/api/skills").json() if s["name"] == "Shared"]
        assert row["enabled"] and row["source_id"] == "user/b"


@pytest.mark.parametrize("replace", [False, True])
def test_removal_never_activates_a_different_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replace: bool
) -> None:
    root = tmp_path / "skills"
    for slug in ["a"] if replace else ["a", "b"]:
        folder = root / slug
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            "---\nname: Draft\ndescription: old\n---\nOld", encoding="utf-8"
        )
    path = "/api/skills/Draft"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.post(path + "/select", json={"source_id": "user/a"}).is_success
        if replace:
            assert client.post(path + "/enabled", json={"enabled": False}).is_success
        assert client.delete(path, params={"source_id": "user/a"}).is_success
        if replace:
            body = b"---\nname: Draft\ndescription: new\n---\nUpdated"
            assert client.post("/api/skills/upload", files={"file": ("draft.md", body)}).is_success
        [remaining] = [s for s in client.get("/api/skills").json() if s["name"] == "Draft"]
        assert not remaining["enabled"]
        assert client.post(path + "/enabled", json={"enabled": True}).is_success
        assert next(s for s in client.get("/api/skills").json() if s["name"] == "Draft")["enabled"]
