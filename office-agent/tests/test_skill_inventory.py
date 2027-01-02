"""Decision 0109. Synthetic workspace directories and a saved card answer."""

from pathlib import Path
from unittest.mock import Mock, call

import pytest

from coscribe.conversation import skill_inventory, workspace_folder
from coscribe.conversation.workspace_folder import WorkspaceTrust


@pytest.mark.parametrize("change", ["add", "edit"])
def test_a_changed_skill_inventory_needs_a_new_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    folder = tmp_path.resolve()
    entry = folder / ".coscribe" / "skills" / "reports"
    entry.mkdir(parents=True)
    (entry / "SKILL.md").write_text("Reports")
    shared = folder / "examples"
    shared.mkdir()
    (shared / "weekly.txt").write_text("Weekly")
    logical = entry / "examples"
    logical.mkdir()
    resolve = Path.resolve

    def mapped(path: Path, strict: bool = False) -> Path:
        if path.is_relative_to(logical):
            return resolve(shared / path.relative_to(logical), strict=strict)
        return resolve(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", mapped)
    trust = WorkspaceTrust(folder / "state")
    saved: dict[str, str] = {}
    monkeypatch.setattr(trust, "_all", lambda **kwargs: saved.copy())
    monkeypatch.setattr(
        workspace_folder, "write_state", lambda path, data, **kwargs: saved.update(data)
    )
    trust.accept(folder)
    initial = trust.snapshot(folder)
    assert "reports" in initial.entries
    assert trust.standing(folder, initial).trusted
    file = "daily.txt" if change == "add" else "weekly.txt"
    (shared / file).write_text("Updated")
    assert not trust.standing(folder, trust.snapshot(folder)).trusted
    trust.accept(folder)
    assert trust.standing(folder, trust.snapshot(folder)).trusted


def test_a_cycle_finishes_without_admitting_an_incomplete_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    skills = root / "skills"
    reports = skills / "reports"
    (reports / "examples").mkdir(parents=True)
    (skills / "charts").mkdir()
    visits: list[Path] = []

    def target(scope: object, path: Path, rules: object) -> Path:
        visits.append(path)
        assert len(visits) <= 4
        return reports if path.name == "examples" else path

    monkeypatch.setattr(skill_inventory, "_target", target)
    _, entries = skill_inventory.inventory(root, skills, list, 500)
    assert entries == {"charts"}
    assert len(visits) == 4


def test_context_requires_the_same_inventory_through_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = Path("project")
    folders = workspace_folder.WorkspaceFolders(Path("state"))
    entry = folder / ".coscribe" / "skills" / "weekly"
    document = entry / "SKILL.md"
    discovery = Mock(spec=skill_inventory.Discovery)
    discovery.roots = {entry: entry}
    discovery.files = {document: document}
    discovery.read.return_value = b"---\nname: Weekly\ndescription: Write a report\n---\n"
    accepted = workspace_folder.RuleSnapshot(
        None, "saved", "saved", entries=frozenset({"weekly"}), discovery=discovery
    )
    changed = accepted._replace(current="updated")
    snapshots = iter([accepted, accepted, accepted, changed])
    monkeypatch.setattr(folders.trust, "snapshot", lambda _: next(snapshots))
    monkeypatch.setattr(folders.trust, "trusted", lambda _, revision: revision == "saved")
    monkeypatch.setattr(workspace_folder, "read_notes", lambda _: "")
    assert "Weekly: Write a report" in folders.context("", [folder])
    assert "Weekly: Write a report" not in folders.context("", [folder])
    assert discovery.read.call_args_list == [call(document), call(document)]
