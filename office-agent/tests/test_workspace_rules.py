"""Editing one file rule must not accept other changes made in a workspace."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from coscribe.conversation.workspace_folder import WorkspaceFolders, fingerprint
from coscribe.conversation.workspace_memory import MemoryConflict
from coscribe.conversation.workspace_permissions import WorkspacePermissions
from coscribe.conversation.workspace_rules import WorkspaceRules
from coscribe.tools import document_files


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "Sales"
    folder.mkdir()
    return folder.resolve()


def _settings(root: Path, settings: dict[str, Any]) -> Path:
    path = root / ".coscribe" / "settings.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(settings), encoding="utf-8")
    return path


def test_rules_use_the_existing_permissions_and_keep_the_same_id(
    root: Path, tmp_path: Path
) -> None:
    store = WorkspaceRules(tmp_path / "state", root)
    folders = WorkspaceFolders(tmp_path / "state")
    initial = store.view()
    assert initial["editable"] and not initial["rules"] and not (root / ".coscribe").exists()
    first = store.save(initial["revision"], None, "Edit(drafts/**)", "allow", "Update drafts")
    [row] = first["rules"]
    assert row["description"] == "Update drafts" and row["editable"]
    loaded = WorkspaceRules(tmp_path / "state", root).view()
    assert loaded == first
    rules = WorkspacePermissions(folders.accepted_settings(root), root)
    for tool in ("Edit", "MultiEdit", "Write"):
        assert rules.decide(tool, {"path": "drafts/reports/item.md"}) == (
            "allow",
            "Edit(drafts/**)",
        )
        assert not rules.decide(tool, {"path": "drafts/../reports/item.md"})
        assert not rules.decide(tool, {"path": "drafts/item.md"}, "EXTERNAL")
    with pytest.raises(MemoryConflict):
        store.remove(initial["revision"], row["id"])
    changed = store.save(first["revision"], row["id"], "MultiEdit", "ask", "Before writing")
    [updated] = changed["rules"]
    assert updated == {
        **row,
        "rule": "MultiEdit",
        "verdict": "ask",
        "description": "Before writing",
    }
    rules = WorkspacePermissions(folders.accepted_settings(root), root)
    assert rules.decide("MultiEdit", {"path": "docs"}) == ("ask", "MultiEdit")
    assert not rules.decide("Write", {"path": "drafts/item.md"})
    assert not store.remove(changed["revision"], row["id"])["rules"]
    assert folders.shown(root)["trusted"]


@pytest.mark.parametrize(
    "invalid",
    [
        "*",
        "Read",
        "Bash",
        "Write(*)",
        "Edit(**)",
        "Edit(./docs/**)",
        "Edit(docs/../**)",
        "Write(*/file.md)",
        "Write(docs/)",
        "Write(../../secret)",
        "Write(C:/test)",
        "MultiEdit(/tmp/file)",
        "Edit(.coscribe/settings.json)",
        "Edit(x//y)",
        "Write(CON.txt)",
        "Write(\\server\\share)",
        "RunPython",
        "Edit(x?y)",
        "Write( docs/**)",
        "Edit(./file)",
    ],
)
def test_invalid_scope_is_not_broadened(root: Path, tmp_path: Path, invalid: str) -> None:
    store = WorkspaceRules(tmp_path / "state", root)
    with pytest.raises(ValueError):
        store.save(store.view()["revision"], None, invalid, "allow", "")
    assert not (root / ".coscribe").exists()


def test_unapproved_and_external_changes_are_never_accepted(root: Path, tmp_path: Path) -> None:
    state = tmp_path / "state"
    path = _settings(root, {"permissions": {"allow": ["Write"]}})
    store = WorkspaceRules(state, root)
    current = store.view()
    assert not current["editable"] and not current["rules"][0]["editable"]
    with pytest.raises(PermissionError):
        store.save(current["revision"], None, "Edit", "deny", "")
    folders = WorkspaceFolders(state)
    folders.accept(root)
    before = store.view()
    path.write_bytes(b'{"permissions":{"allow":["RunPython"]}}')
    with pytest.raises(MemoryConflict):
        store.remove(before["revision"], before["rules"][0]["id"])
    assert not folders.accepted_settings(root)
    assert not store.view()["editable"]


def test_rules_that_outlived_their_file_are_confirmed_before_new_ones_are_saved(
    root: Path, tmp_path: Path
) -> None:
    state = tmp_path / "state"
    path = _settings(root, {"permissions": {"deny": ["Write"]}})
    folders = WorkspaceFolders(state)
    folders.accept(root)
    path.unlink()
    store = WorkspaceRules(state, root)

    waiting = store.view()
    with pytest.raises(PermissionError):
        store.save(waiting["revision"], None, "Edit", "ask", "")
    assert not waiting["editable"] and not path.exists()
    assert folders.accepted_settings(root) == {"permissions": {"deny": ["Write"]}}

    folders.accept(root)
    store.save(store.view()["revision"], None, "Edit", "ask", "")
    assert folders.accepted_settings(root)["permissions"] == {"ask": ["Edit"]}


def test_opaque_rules_are_retained_and_cannot_be_edited(root: Path, tmp_path: Path) -> None:
    state = tmp_path / "state"
    settings = {
        "permissions": {
            "ask": ["Edit(docs/**)", "github_*", 3, "Read", "Read"],
            "allow": ["*", "Write(docs/*)"],
            "future": {"anything": "yes"},
        },
        "env": {"REGION": "eu"},
        "other": [True, {"value": "preserved"}],
    }
    path = _settings(root, settings)
    folders = WorkspaceFolders(state)
    folders.accept(root)
    store = WorkspaceRules(state, root)
    loaded = store.view()
    row, *others = loaded["rules"]
    assert row["editable"] and not any(other["editable"] for other in others)
    assert len({item["id"] for item in others}) == len(others)
    with pytest.raises(ValueError):
        store.remove(loaded["revision"], others[0]["id"])
    changed = store.save(loaded["revision"], row["id"], "Write(docs/final.md)", "deny", "Final")
    assert changed["rules"][0]["id"] == row["id"]
    data = json.loads(path.read_bytes())
    expected = settings["permissions"]
    expected["ask"].pop(0)
    assert data["permissions"] == {**expected, "deny": ["Write(docs/final.md)"]}
    assert data["env"] == settings["env"] and data["other"] == settings["other"]
    assert folders.accepted_env(root) == {"REGION": "eu"}
    with pytest.raises(ValueError):
        store.save(changed["revision"], None, "Write(docs/final.md)", "deny", "")
    assert json.loads(path.read_bytes()) == data


def test_deleting_a_rule_cannot_activate_an_allow_after_the_cap(root: Path, tmp_path: Path) -> None:
    state = tmp_path / "state"
    path = _settings(root, {"permissions": {"allow": ["Edit", *[0] * 199, "Write"]}})
    before = path.read_bytes()
    folders = WorkspaceFolders(state)
    folders.accept(root)
    store = WorkspaceRules(state, root)
    shown = store.view()
    assert not shown["editable"]
    with pytest.raises(PermissionError):
        store.remove(shown["revision"], shown["rules"][0]["id"])
    assert path.read_bytes() == before


@pytest.mark.parametrize("file", ["mcp.json", "memory.md", "skills/a/SKILL.md", "settings.json"])
@pytest.mark.parametrize("when", ["before", "during", "after"])
def test_concurrent_change_does_not_gain_trust(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, file: str, when: str
) -> None:
    state = tmp_path / "state"
    settings = _settings(root, {"permissions": {"ask": ["Write"]}})
    folders = WorkspaceFolders(state)
    folders.accept(root)
    original = settings.read_bytes()
    accepted = fingerprint(root)
    store = WorkspaceRules(state, root)
    shown = store.view()
    other = root / ".coscribe" / file
    other.parent.mkdir(parents=True, exist_ok=True)
    change = b'{"permissions":{"allow":["RunPython"]}}'
    publish = document_files.publish_file

    def interfere(*args: Any, **kw: Any) -> None:
        if when == "during":
            other.write_bytes(change)
        publish(*args, **kw)
        if when == "after":
            other.write_bytes(change)

    if when == "before":
        other.write_bytes(change)
    monkeypatch.setattr(document_files, "publish_file", interfere)
    with pytest.raises(MemoryConflict):
        store.save(shown["revision"], None, "Write(docs/**)", "allow", "Docs")
    assert other.read_bytes() == change
    if when != "after" and file != "settings.json":
        assert settings.read_bytes() == original
    # The rule accepted earlier holds. The one that wasn't saved never does.
    assert folders.accepted_settings(root) == {"permissions": {"ask": ["Write"]}}
    assert folders.trust.trusted(root, accepted)


def test_bad_settings_and_redirects_are_not_replaced(root: Path, tmp_path: Path) -> None:
    state = tmp_path / "state"
    path = _settings(root, {})
    store = WorkspaceRules(state, root)
    for content in (b"[]", b"broken", b'{"permissions":{},"permissions":{}}'):
        path.write_bytes(content)
        WorkspaceFolders(state).accept(root)
        with pytest.raises(ValueError):
            store.view()
        assert path.read_bytes() == content
    target = tmp_path / "other"
    path.rename(target)
    os.link(target, path)
    with pytest.raises(PermissionError):
        store.view()
    path.unlink()
    try:
        path.symlink_to(target)
    except OSError:
        return
    with pytest.raises(PermissionError):
        store.view()


def test_rule_detail_edit_keeps_order_and_other_metadata(root: Path, tmp_path: Path) -> None:
    state = tmp_path / "state"
    folders = WorkspaceFolders(state)
    path = _settings(
        root,
        {
            "permissions": {"ask": ["Write(docs/file.md)", "Write"], "deny": ["Edit(docs/**)"]},
            "coscribeRuleDetails": {"unrelated": {"future": 1}},
        },
    )
    folders.accept(root)
    store = WorkspaceRules(state, root)
    shown = store.view()
    row = shown["rules"][1]
    updated = store.save(shown["revision"], row["id"], row["rule"], row["verdict"], "Confirm first")
    assert updated["rules"][1] == {**row, "description": "Confirm first"}
    raw = json.loads(path.read_bytes())
    assert raw["coscribeRuleDetails"]["unrelated"] == {"future": 1}
    assert raw["permissions"]["ask"] == ["Write(docs/file.md)", "Write"]
    rules = WorkspacePermissions(folders.accepted_settings(root), root)
    assert rules.decide("Write", {"path": "docs/file.md"}) == ("deny", "Edit(docs/**)")


def test_capped_lists_and_large_snapshots_never_receive_silent_grants(
    root: Path, tmp_path: Path
) -> None:
    state = tmp_path / "state"
    path = _settings(root, {"permissions": {"ask": [1] * 200}})
    folders = WorkspaceFolders(state)
    folders.accept(root)
    store = WorkspaceRules(state, root)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="limit"):
        store.save(store.view()["revision"], None, "Write", "ask", "")
    assert path.read_bytes() == before
    path.write_bytes(b'{"extra":"' + b"A" * 999970 + b'"}')
    before = path.read_bytes()
    folders.accept(root)
    with pytest.raises(ValueError, match="too large"):
        store.save(store.view()["revision"], None, "Write", "allow", "")
    assert path.read_bytes() == before
    (path.parent / "mcp.json").write_bytes(b"A" * 1_000_001)
    with pytest.raises(PermissionError):
        store.view()


def test_old_rules_do_not_match_a_replaced_workspace(root: Path, tmp_path: Path) -> None:
    store = WorkspaceRules(tmp_path / "state", root)
    before = store.view()
    root.rename(tmp_path / "moved")
    root.mkdir()
    with pytest.raises(MemoryConflict):
        store.save(before["revision"], None, "Write", "allow", "")
    new = WorkspaceRules(tmp_path / "state", root)
    with pytest.raises(MemoryConflict):
        new.save(before["revision"], None, "Write", "allow", "")
    assert not (root / ".coscribe").exists()


def test_folder_scope_cannot_follow_a_link_into_another_folder(
    root: Path,
    tmp_path: Path,
) -> None:
    store = WorkspaceRules(tmp_path / "state", root)
    first = store.save(store.view()["revision"], None, "Edit(drafts/**)", "allow", "Drafts")
    private = root / "internal"
    private.mkdir()
    drafts = root / "drafts"
    drafts.mkdir()
    files = WorkspaceFolders(tmp_path / "state")
    perms = WorkspacePermissions(files.accepted_settings(root), root)
    target = private / "file.md"
    target.write_bytes(b"kept")
    (drafts / "copy.md").hardlink_to(target)
    assert perms.decide("Write", {"path": "drafts/copy.md"}) is None
    try:
        (drafts / "linked").symlink_to(private, target_is_directory=True)
    except OSError:
        return
    path = {"path": "drafts/linked/report.docx"}
    assert perms.decide("Edit", path) is None
    store.save(first["revision"], None, "Edit(internal/**)", "deny", "Sensitive")
    perms = WorkspacePermissions(files.accepted_settings(root), root)
    assert perms.decide("MultiEdit", path) == ("deny", "Edit(internal/**)")
    assert perms.decide("MultiEdit", {"path": "drafts/normal.md"}) == ("allow", "Edit(drafts/**)")
