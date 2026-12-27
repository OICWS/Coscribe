"""A package can consist of any nonempty subset of the six component kinds."""

import itertools
from pathlib import Path

import pytest

from coscribe.tools import SkillInventory

_PARTS = {
    "skill": ("SKILL.md", "---\nname: work\ndescription: Prepare a draft\n---\nDraft"),
    "mcp": (".mcp.json", '{"mcpServers":{"local":{"command":"do-not-run"}}}'),
    "connector": ("connectors.json", '{"connectors":{"calendar":{}}}'),
    "hook": ("hooks/hooks.json", '{"hooks":{"SessionStart":[]}}'),
    "command": ("commands/brief.md", "Prepare today's brief."),
    "agent": ("agents/desk.md", "Prepare a draft."),
}


@pytest.mark.parametrize(
    "kinds", [c for size in range(1, len(_PARTS) + 1) for c in itertools.combinations(_PARTS, size)]
)
def test_component_combinations(tmp_path: Path, kinds: tuple[str, ...]) -> None:
    root = tmp_path / "skills"
    folder = root / "suite"
    for part in kinds:
        path, content = _PARTS[part]
        file = folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
    inventory = SkillInventory(root, tmp_path / "state")
    assert ("work" in inventory.selected) == ("skill" in kinds)
    if kinds == ("skill",):
        assert inventory.selected["work"].plugin_dir is None
    else:
        package = inventory.packages()[folder]
        assert {r["kind"] for r in package["components"]} == set(kinds)
        assert not package["tools"]
        assert inventory.folder("suite", True, package["source_id"]) == folder
    assert not (tmp_path / "state").exists()
