"""The same plugin owns each name in Settings, chat tools and slash commands."""

from pathlib import Path

import pytest

from coscribe.tools import (
    all_skills,
    build_skill_tools,
    enabled_skill_names,
    load_skills,
    remove_skill,
    set_skill_enabled,
)


def install(root: Path, owner: str) -> None:
    folder = root / owner / "skills/onboarding" if owner != "local" else root / "onboarding"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: onboarding\ndescription: Welcome\n---\nFrom {owner}", encoding="utf-8"
    )
    (folder / "origin").write_text(owner, encoding="utf-8")


def test_shared_name_survives_filtering_files_and_removal(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    for owner in ("a", "b", "local"):
        install(root, owner)
    installed = load_skills(root)
    assert len(installed) == 3
    load, read = build_skill_tools(installed)
    for owner in ("a", "b", "local"):
        assert f"From {owner}" in load(f"{owner}:onboarding")
        assert read(f"{owner}:onboarding", "origin") == owner
    with pytest.raises(ValueError):
        load("onboarding")
    set_skill_enabled(tmp_path, "a:onboarding", False)
    enabled = enabled_skill_names(root, tmp_path)
    assert "a:onboarding" not in enabled
    assert {"b:onboarding", "local:onboarding"} <= enabled
    remove_skill(root, tmp_path, "b", plugin=True)
    assert "a:onboarding" not in enabled_skill_names(root, tmp_path)
    assert (root / "a/skills/onboarding/origin").read_text(encoding="utf-8") == "a"
    remove_skill(root, tmp_path, "local:onboarding")
    set_skill_enabled(tmp_path, "a:onboarding", True)
    load, _ = build_skill_tools(all_skills(root))
    assert load("onboarding") == load("a:onboarding")


def test_legacy_disabled_name_remains_off_until_explicitly_enabled(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    install(root, "a")
    set_skill_enabled(tmp_path, "onboarding", False)
    assert not {"onboarding", "a:onboarding"} & enabled_skill_names(root, tmp_path)
    set_skill_enabled(tmp_path, "a:onboarding", True)
    assert {"onboarding", "a:onboarding"} & enabled_skill_names(root, tmp_path)


@pytest.mark.parametrize("fixed", [True, False])
def test_portable_manifest_is_opt_in_and_precedes_vendor_manifest(
    tmp_path: Path, fixed: bool
) -> None:
    import json

    from coscribe.tools._plugin_components import PORTABLE

    folder = tmp_path / "pack"
    for name in ["skills/one", "skills/folder/nested", "extra/two"]:
        (folder / name).mkdir(parents=True)
        (folder / name / "SKILL.md").write_text(
            f"---\nname: {Path(name).name}\ndescription: Example\n---\nHello", encoding="utf-8"
        )
    (folder / ".claude-plugin").mkdir()
    (folder / ".claude-plugin/plugin.json").write_text('{"name":"other"}', encoding="utf-8")
    root = {"name": "pack", "$schema": PORTABLE if fixed else "unknown", "skills": ["./extra"]}
    (folder / "plugin.json").write_text(json.dumps(root), encoding="utf-8")
    (folder / ".mcp.json").write_text(
        '{"mcpServers":{"legacy":{"command":"never"}}}', encoding="utf-8"
    )
    (folder / "mcp.json").write_text(
        '{"mcpServers":{"portable":{"type":"stdio","command":"never"}}}', encoding="utf-8"
    )
    (folder / "hooks.json").write_text("{}", encoding="utf-8")
    expected = {"pack:one"} if fixed else {"pack:two"}
    assert {s.identity for s in load_skills(tmp_path)} == expected
    package = next(p for p in all_skills(tmp_path).packages() if p["name"] == "pack")
    names = {part["name"] for part in package["components"]}
    assert {"portable", "hooks"} <= names
    assert ("legacy" in names) != fixed


def test_source_declares_connector_or_unsupported_only(tmp_path: Path) -> None:
    import json

    from coscribe.tools import PluginSources, SkillCatalogError

    from .test_plugin_resolution import _urls

    repo = {
        ".claude-plugin/marketplace.json": json.dumps(
            {"plugins": [{"name": name, "source": "./" + name} for name in ("mail", "inert")]}
        ).encode(),
        "mail/.mcp.json": b'{"mcpServers":{"messages":{"command":"never","args":["local"]}}}',
        "inert/commands/draft.md": b"Open a draft",
        "inert/agents/check.md": b"Check it",
        "inert/hooks.json": b"{}",
    }
    urls = _urls(repo)
    sources = PluginSources(tmp_path, fetch=urls.__getitem__)
    source = sources.add("acme/plugins")
    mail, inert = source["plugins"]
    assert mail["components"] == [
        {"kind": "mcp", "name": "messages", "path": ".mcp.json", "description": ""}
    ]
    assert {part["kind"] for part in inert["components"]} == {"hook", "command", "agent"}
    root = tmp_path / "skills"
    with pytest.raises(SkillCatalogError, match="not supported yet"):
        sources.install(root, "gh:acme:plugins:inert")
    with pytest.raises(SkillCatalogError, match="changed"):
        sources.install(root, "gh:acme:plugins:mail", commit="expired")
    assert not root.exists()
    assert sources.install(root, "gh:acme:plugins:mail", commit="c0ffee") == []
    installed = next(p for p in all_skills(root).packages() if p["name"] == "mail")
    assert installed["source_repo"] == "acme/plugins"
    assert installed["components"][0]["name"] == "messages"


def test_development_copies_keep_distinct_commands_and_switches(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    for folder in ("sample", "dev", "My Copy"):
        install(root, folder)
        (root / folder / "plugin.json").write_text('{"name":"sample"}', encoding="utf-8")
    copies = all_skills(root)
    for skill in (s for s in copies if s.plugin == "sample"):
        assert copies.lookup()[skill.identity] is skill
        assert copies.lookup(commands=True)[skill.command.lower()] is skill
        assert " " not in skill.command
    dev = copies.lookup()["local:dev:sample:onboarding"]
    set_skill_enabled(tmp_path, dev.identity, False)
    assert dev.identity not in enabled_skill_names(root, tmp_path)
    assert "sample:onboarding" in enabled_skill_names(root, tmp_path)


def test_member_paths_distinguish_matching_directories_under_different_roots(
    tmp_path: Path,
) -> None:
    package = tmp_path / "kit"
    for root in ("skills", "extra"):
        folder = package / root / "start"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: onboarding\ndescription: Start\n---\nFrom {root}", encoding="utf-8"
        )
    (package / "plugin.json").write_text('{"skills":["skills","extra"]}', encoding="utf-8")
    inventory = all_skills(tmp_path)
    members = [member for member in inventory if member.plugin == "kit"]
    assert len(members) == 2
    for member in members:
        assert inventory.lookup()[member.identity] is member
        assert inventory.lookup(commands=True)[member.command] is member
    assert "kit:start" not in inventory.lookup(commands=True)
