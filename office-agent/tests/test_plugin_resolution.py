"""A plugin's advertised skills, verified files and installed skills agree."""

import json
from pathlib import Path

import pytest

from coscribe.tools import PluginSources, SkillCatalogError, load_skills

from .test_plugin_sources import _API, _RAW, _blob, fake_github


def _urls(repo: dict[str, bytes]) -> dict[str, bytes]:
    tree = [
        {"path": path, "type": "blob", "sha": _blob(data), "size": len(data)}
        for path, data in repo.items()
    ]
    return {
        f"{_API}/commits/HEAD": fake_github()[f"{_API}/commits/HEAD"],
        f"{_API}/git/trees/c0ffee?recursive=1": json.dumps({"tree": tree}).encode(),
        **{f"{_RAW}/{path}": data for path, data in repo.items()},
    }


def _skill(name: str) -> bytes:
    return f"---\nname: {name}\ndescription: Use {name}\n---\n".encode()


def _anthropic() -> dict[str, bytes]:
    # anthropics/skills@719bc4d7. One repository root, five different selections.
    groups = GROUPS
    entries = [
        {
            "name": name,
            "source": "./",
            "strict": False,
            "skills": [f"./skills/{n}" for n in group.split()],
        }
        for name, group in groups.items()
    ]
    repo = {
        ".claude-plugin/marketplace.json": json.dumps({"plugins": entries}).encode(),
        "THIRD_PARTY_NOTICES.md": b"notices",
        "scripts/shared.py": b"shared",
    }
    for group in groups.values():
        for skill in group.split():
            repo[f"skills/{skill}/SKILL.md"] = _skill(skill)
            repo[f"skills/{skill}/LICENSE.txt"] = b"terms"
    return repo


GROUPS = {
    "document-skills": "xlsx docx pptx pdf",
    "example-skills": (
        "algorithmic-art brand-guidelines canvas-design doc-coauthoring frontend-design "
        "internal-comms mcp-builder skill-creator slack-gif-creator theme-factory "
        "web-artifacts-builder webapp-testing"
    ),
    "claude-api": "claude-api",
    "academy-guide": "academy-guide",
    "discernment-nudge": "discernment-nudge",
}


@pytest.mark.parametrize("count", [1, 2])
def test_adding_one_then_four_does_not_install_sibling_packages(tmp_path: Path, count: int) -> None:
    sources = PluginSources(tmp_path, fetch=_urls(_anthropic()).__getitem__)
    sources.add("acme/plugins")
    for name in ["discernment-nudge", "document-skills"][:count]:
        added = sources.install(tmp_path / "skills", f"gh:acme:plugins:{name}")
    assert len(added) == [1, 4][count - 1]
    assert len(load_skills(tmp_path / "skills")) == [1, 5][count - 1]


def test_claude_packages_sharing_a_root_keep_only_their_declared_skills(tmp_path: Path) -> None:
    repo = _anthropic()
    groups = GROUPS
    files = _urls(repo)
    requests: list[str] = []

    def fetch(url: str) -> bytes:
        requests.append(url)
        return files[url]

    sources = PluginSources(tmp_path, fetch=fetch)
    source = sources.add("acme/plugins")
    assert [len(p["skills"]) for p in source["plugins"]] == [4, 12, 1, 1, 1]
    for plugin in source["plugins"]:
        name = plugin["name"]
        names = sorted(groups[name].split())
        assert sorted(plugin["skills"]) == names
        expected = {"THIRD_PARTY_NOTICES.md", "scripts/shared.py"} | {
            path for path in repo if path.startswith(tuple(f"skills/{n}/" for n in names))
        }
        assert {f["path"] for f in plugin["files"]} == expected
        requests.clear()
        installed = sources.install(tmp_path / "skills", f"gh:acme:plugins:{name}")
        assert sorted(installed) == names
        assert set(requests) == {f"{_RAW}/{path}" for path in expected}
        loaded = load_skills(tmp_path / "skills")
        assert sorted(s.name for s in loaded if s.plugin == name) == names
    with pytest.raises(SkillCatalogError, match="No such file"):
        sources.file("gh:acme:plugins:document-skills", "skills/claude-api/SKILL.md")


@pytest.mark.parametrize(
    ("name", "count", "first", "nested"),
    [
        (
            "plugin-eval",
            5,
            "evaluate-plugin",
            "fixtures/minimal-plugin/skills/minimal-plugin-skill",
        ),
        ("zoom", 27, "meeting-sdk", "skills/meeting-sdk/web/client-view"),
        ("data-analytics", 15, "build-report", "skills/build-report/report-to-pdf"),
    ],
)
def test_codex_ignores_fixture_and_deeply_nested_skills(
    tmp_path: Path, name: str, count: int, first: str, nested: str
) -> None:
    # openai/plugins@e9ae26d8 uses a local path object and a single skills directory.
    entry = {"name": name, "source": {"source": "local", "path": f"./plugins/{name}"}}
    manifest = {"name": name, "skills": "./skills/", "license": "Proprietary"}
    prefix = f"plugins/{name}/"
    names = [first, *(f"sample-{i}" for i in range(count - 1))]
    repo = {
        ".agents/plugins/marketplace.json": json.dumps({"plugins": [entry]}).encode(),
        prefix + ".codex-plugin/plugin.json": json.dumps(manifest).encode(),
        prefix + ".app.json": b"{}",
        prefix + ".mcp.json": b'{"mcpServers":{"demo":{"command":"never-run"}}}',
        **{
            prefix + nested + f"/sample-{i}/SKILL.md": _skill(f"nested-{i}")
            for i in range(13 if name == "zoom" else 1)
        },
        **{f"{prefix}skills/{n}/SKILL.md": _skill(n) for n in names},
    }
    sources = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    [plugin] = sources.add("acme/plugins")["plugins"]
    assert plugin["skills"] == sorted(names)
    assert not any(f["path"].startswith(nested + "/") for f in plugin["files"])
    assert sources.install(tmp_path / "skills", f"gh:acme:plugins:{name}") == sorted(names)
    assert [s.name for s in load_skills(tmp_path / "skills")] == sorted(names)


@pytest.mark.parametrize(
    "manifest,expected",
    [
        (".claude-plugin/plugin.json", ["extra", "normal"]),
        (".codex-plugin/plugin.json", ["extra"]),
        ("plugin.json", ["extra"]),
    ],
)
def test_only_a_claude_manifest_adds_to_the_default_folder(
    tmp_path: Path, manifest: str, expected: list[str]
) -> None:
    repo = {
        ".claude-plugin/marketplace.json": json.dumps(
            {"plugins": [{"name": "demo", "source": "./demo", "description": "Demo"}]}
        ).encode(),
        "demo/" + manifest: b'{"skills":["./extra"]}',
        "demo/skills/normal/SKILL.md": _skill("normal"),
        "demo/extra/addition/SKILL.md": _skill("extra"),
    }
    source = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    [plugin] = source.add("acme/plugins")["plugins"]
    root = tmp_path / "skills"
    assert sorted(source.install(root, "gh:acme:plugins:demo")) == expected
    assert sorted(s.name for s in load_skills(root)) == expected
    assert len(plugin["skills"]) == len(expected)


def test_existing_install_and_switch_survive_an_add(tmp_path: Path) -> None:
    from coscribe.tools import disabled_skill_names, set_skill_enabled

    folder = tmp_path / "skills" / "legacy"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_bytes(_skill("keep-me"))
    set_skill_enabled(tmp_path, "keep-me", False)
    disabled_before = disabled_skill_names(tmp_path)
    source = PluginSources(tmp_path, fetch=_urls(_anthropic()).__getitem__)
    source.add("acme/plugins")
    source.install(tmp_path / "skills", "gh:acme:plugins:discernment-nudge")
    assert (folder / "SKILL.md").read_bytes() == _skill("keep-me")
    assert disabled_skill_names(tmp_path) == disabled_before


@pytest.mark.parametrize("with_manifest", [False, True])
def test_marketplace_root_overrides_claude_manifest_and_resolves_custom_paths(
    tmp_path: Path,
    with_manifest: bool,
) -> None:
    repo = {
        ".claude-plugin/marketplace.json": (
            b'{"plugins":[{"name":"notes","source":"./","skills":["./library/tidy"]}]}'
        ),
        ".claude-plugin/plugin.json": b'{"skills":["./other"]}',
        "skills/default/SKILL.md": _skill("default"),
        "library/tidy/SKILL.md": _skill("daily"),
        "other/SKILL.md": _skill("other"),
    }
    manifest = ".claude-plugin/plugin.json"
    if not with_manifest:
        del repo[manifest]
    source = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    [plugin] = source.add("acme/plugins")["plugins"]
    assert plugin["skills"] == ["tidy"]
    assert source.install(tmp_path / "skills", "gh:acme:plugins:notes") == ["daily"]
    assert [s.name for s in load_skills(tmp_path / "skills")] == ["daily"]
    from coscribe.tools import save_uploaded_skill
    from coscribe.web.routes.skills import _archive

    exported = _archive(tmp_path / "skills/notes")
    restored = tmp_path / "restored"
    assert save_uploaded_skill(restored, "notes.zip", exported).name == "daily"
    assert [s.name for s in load_skills(restored)] == ["daily"]
    assert not (restored / "notes/.coscribe-source.json").exists()
    if with_manifest:
        assert (restored / "notes" / manifest).read_bytes() == repo[manifest]


def test_old_recursive_index_is_resolved_at_original_commit(tmp_path: Path) -> None:
    files = _urls(_anthropic())
    files[f"{_API}/commits/c0ffee"] = files.pop(f"{_API}/commits/HEAD")
    source = PluginSources(tmp_path, fetch=files.__getitem__)
    (tmp_path / "plugin_sources.json").write_text(
        json.dumps([{"repo": "acme/plugins", "commit": "c0ffee", "ref": None, "plugins": []}]),
        encoding="utf-8",
    )
    assert [len(p["skills"]) for p in source.discover()[0]["plugins"]] == [4, 12, 1, 1, 1]
    assert source.install(tmp_path / "skills", "gh:acme:plugins:discernment-nudge") == [
        "discernment-nudge"
    ]
