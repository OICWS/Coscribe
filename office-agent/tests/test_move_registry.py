"""Both rename entry points keep the registry binding with the file it names."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from coscribe.conversation import ArtifactRegistry

from .web.helpers import FakeToolCallingChatModel, _client_lg, _run_turn, _tool_call


def _registered(root: Path) -> tuple[ArtifactRegistry, Path, str]:
    source = root / "workspace" / "plan.md"
    source.parent.mkdir()
    source.write_bytes(b"---\ncoscribe: doc\n---\n\nOriginal")
    registry = ArtifactRegistry(root / "state")
    registry.adopt([str(source)], [str(source.parent)], "first")
    return registry, source, registry.entries()[0]["id"]


@pytest.mark.parametrize("menu", [True, False], ids=["artifact-rename", "MoveFile"])
def test_move_preserves_the_registered_identity_when_the_path_is_reused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, menu: bool
) -> None:
    registry, source, identity = _registered(tmp_path)
    target = source.with_name("archive.md")
    move = _tool_call("move", "MoveFile", {"source": source.name, "destination": target.name})
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[move]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        if menu:
            response = client.post(f"/api/artifacts/{identity}/rename", json={"name": "archive"})
            assert response.status_code == 200 and response.json()["id"] == identity
        else:
            _run_turn(client, "first", "archive the plan")
    assert not source.exists() and target.read_bytes().endswith(b"Original")
    source.write_bytes(b"---\ncoscribe: doc\n---\n\nReplacement")
    registry.adopt([str(source)], [str(source.parent)], "second")
    rows = {r["location"]: r["id"] for r in registry.entries()}
    assert rows[str(target)] == identity != rows[str(source)]


def test_a_failed_registry_write_rolls_back_the_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, source, identity = _registered(tmp_path)
    before = registry.entries()

    def locked(*_: object) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(ArtifactRegistry, "_save", locked)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.post(f"/api/artifacts/{identity}/rename", json={"name": "archive"})
    assert response.status_code == 409
    assert registry.entries() == before and source.read_bytes().endswith(b"Original")
    assert not source.with_name("archive.md").exists()


def test_stale_menu_rename_cannot_rebind_the_new_owner_of_an_old_path(tmp_path: Path) -> None:
    registry, source, identity = _registered(tmp_path)
    archive = source.rename(source.with_name("archive.md"))
    registry.moved(source, archive, artifact=identity)
    source.write_bytes(b"replacement")
    registry.adopt([str(source)], [str(source.parent)], "second")
    before = registry.entries()

    with pytest.raises(OSError, match="binding changed"):
        registry.moved(source, source.with_name("stale.md"), artifact=identity)
    assert registry.entries() == before
