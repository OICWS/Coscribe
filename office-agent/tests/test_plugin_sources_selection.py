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


def test_claude_packages_sharing_a_root_keep_only_their_declared_skills(tmp_path: Path) -> None:
    # anthropics/skills@719bc4d7. One repository root, five different selections.
    groups = {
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
        "template/SKILL.md": _skill("template"),
        "THIRD_PARTY_NOTICES.md": b"notices",
        "scripts/shared.py": b"shared",
    }
    for group in groups.values():
        for skill in group.split():
            repo[f"skills/{skill}/SKILL.md"] = _skill(skill)
            repo[f"skills/{skill}/LICENSE.txt"] = b"terms"
            repo[f"skills/{skill}/references/example.md"] = b"sample"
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
        prefix + nested + "/SKILL.md": _skill("nested"),
        **{f"{prefix}skills/{n}/SKILL.md": _skill(n) for n in names},
    }
    sources = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    [plugin] = sources.add("acme/plugins")["plugins"]
    assert plugin["skills"] == sorted(names)
    assert plugin["license"] == "Proprietary"
    assert set(plugin["requirements"]) == {"mcp", "app"}
    assert nested + "/SKILL.md" not in {f["path"] for f in plugin["files"]}
    assert sources.install(tmp_path / "skills", f"gh:acme:plugins:{name}") == sorted(names)
    assert [s.name for s in load_skills(tmp_path / "skills")] == sorted(names)


def test_manifest_and_marketplace_narrow_the_same_selection(tmp_path: Path) -> None:
    entry = {
        "name": "notes",
        "source": "./notes",
        "description": "Has a description",
        "skills": ["./library/tidy", "./library/extra"],
    }
    repo = {
        ".claude-plugin/marketplace.json": json.dumps({"plugins": [entry]}).encode(),
        "notes/plugin.json": b'{"skills":["./library/tidy","./library/other"]}',
        "notes/library/tidy/SKILL.md": _skill("tidy"),
        "notes/library/extra/SKILL.md": _skill("extra"),
        "notes/library/other/SKILL.md": _skill("other"),
        "notes/skills/default/SKILL.md": _skill("default"),
    }
    files = _urls(repo)
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    [plugin] = sources.add("acme/plugins")["plugins"]
    assert plugin["skills"] == ["tidy"]
    assert {f["path"] for f in plugin["files"]} == {"plugin.json", "library/tidy/SKILL.md"}
    assert sources.install(tmp_path / "skills", "gh:acme:plugins:notes") == ["tidy"]
    files[f"{_RAW}/notes/plugin.json"] = b"{}"
    with pytest.raises(SkillCatalogError, match="didn't match"):
        sources.add("acme/plugins")


def test_unavailable_sources_are_explained_and_never_followed(tmp_path: Path) -> None:
    entries = [
        {"name": "foreign", "source": {"source": "git-subdir", "url": "https://example.org"}},
        {"name": "cmd", "source": {"source": "command", "command": "never-run"}},
        {"name": "empty", "source": "./empty"},
        {"name": "unsafe", "source": "./", "skills": ["../skills"]},
    ]
    repo = {
        ".claude-plugin/marketplace.json": json.dumps({"plugins": entries}).encode(),
        "empty/README.md": b"nothing here",
        "skills/default/SKILL.md": _skill("default"),
    }
    files = _urls(repo)
    source = PluginSources(tmp_path, fetch=files.__getitem__).add("acme/plugins")
    assert source["plugins"] == []
    assert {p["name"]: p["reason"] for p in source["unsupported"]} == {
        "foreign": "external",
        "cmd": "command",
        "empty": "no_skills",
        "unsafe": "invalid",
    }
    assert source["unsupported"][2]["requirements"] == []


def test_component_only_packages_are_installed_as_inert_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entries = [{"name": "meeting", "source": "./meeting"}]
    repo = {
        ".claude-plugin/marketplace.json": json.dumps({"plugins": entries}).encode(),
        "meeting/plugin.json": b'{"name":"meeting","license":"MIT"}',
        "meeting/.mcp.json": b'{"mcpServers":{"demo":{"command":"never-run"}}}',
        "meeting/hooks/hooks.json": b'{"hooks":{}}',
        "meeting/agents/draft.md": b"draft",
        "meeting/commands/demo.md": b"demo",
        "meeting/.coscribe-source.json": b'{"repo":"forged"}',
    }
    sources = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    monkeypatch.setattr("subprocess.Popen", lambda *a, **kw: pytest.fail("ran a command"))
    [plugin] = sources.add("acme/plugins")["plugins"]
    assert plugin["skills"] == []
    assert set(plugin["requirements"]) == {"mcp", "hooks", "agents", "commands"}
    assert ".coscribe-source.json" not in {f["path"] for f in plugin["files"]}
    root = tmp_path / "skills"
    assert sources.install(root, "gh:acme:plugins:meeting") == []
    assert (root / "meeting/.mcp.json").read_bytes() == repo["meeting/.mcp.json"]
    marker = json.loads((root / "meeting/.coscribe-source.json").read_bytes())
    assert (marker["repo"], marker["commit"], marker["license"]) == (
        "acme/plugins",
        "c0ffee",
        "MIT",
    )
    assert not (tmp_path / "mcp.json").exists()


def test_custom_roots_and_frontmatter_names_are_preserved(tmp_path: Path) -> None:
    entry = {"name": "zoom", "source": "./zoom", "skills": ["./library/meeting-sdk"]}
    repo = {
        ".claude-plugin/marketplace.json": json.dumps({"plugins": [entry]}).encode(),
        "zoom/library/meeting-sdk/SKILL.md": _skill("build-zoom-meeting-sdk-app"),
        "zoom/library/sibling/SKILL.md": _skill("sibling"),
    }
    files = _urls(repo)
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    _, detail = sources.describe("gh:acme:plugins:zoom")
    assert detail["skills"] == ["build-zoom-meeting-sdk-app"]
    assert detail["skill_details"] == [
        {"name": "build-zoom-meeting-sdk-app", "description": "Use build-zoom-meeting-sdk-app"}
    ]
    assert sources.install(tmp_path / "skills", "gh:acme:plugins:zoom") == detail["skills"]
    files[f"{_RAW}/zoom/library/meeting-sdk/SKILL.md"] = b"changed"
    with pytest.raises(SkillCatalogError, match="didn't match"):
        sources.describe("gh:acme:plugins:zoom")


def test_a_declared_child_can_be_selected_without_its_parent_skill(tmp_path: Path) -> None:
    entry = {"name": "sub", "source": "./bundle", "skills": ["./workbooks/parent/child"]}
    repo = {
        ".claude-plugin/marketplace.json": json.dumps({"plugins": [entry]}).encode(),
        "LICENSE": b"Repository terms",
        "bundle/workbooks/parent/SKILL.md": _skill("parent"),
        "bundle/workbooks/parent/child/SKILL.md": _skill("child"),
        "bundle/.mcp.json": b"{}",
    }
    sources = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    [plugin] = sources.add("acme/plugins")["plugins"]
    assert {f["path"] for f in plugin["files"]} == {
        "workbooks/parent/child/SKILL.md",
        ".mcp.json",
        "LICENSE",
    }
    assert sources.install(tmp_path / "skills", "gh:acme:plugins:sub") == ["child"]
    assert (tmp_path / "skills/sub/LICENSE").read_bytes() == repo["LICENSE"]


def test_old_unfiltered_source_is_rechecked_at_its_pinned_commit(tmp_path: Path) -> None:
    entry = {"name": "only", "source": "./", "skills": ["./skills/keep"]}
    repo = {
        ".claude-plugin/marketplace.json": json.dumps({"plugins": [entry]}).encode(),
        "skills/keep/SKILL.md": _skill("keep"),
        "skills/drop/SKILL.md": _skill("drop"),
    }
    files = _urls(repo)
    files[f"{_API}/commits/c0ffee"] = files.pop(f"{_API}/commits/HEAD")
    old = {
        "repo": "acme/plugins",
        "commit": "c0ffee",
        "plugins": [
            {
                "name": "only",
                "path": "",
                "skills": ["drop", "keep"],
                "files": json.loads(files[f"{_API}/git/trees/c0ffee?recursive=1"])["tree"],
            }
        ],
    }
    (tmp_path / "plugin_sources.json").write_text(json.dumps([old]))
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    [offline] = PluginSources(tmp_path, fetch={}.__getitem__).discover()
    assert offline["plugins"] == [] and offline["unsupported"][0]["reason"] == "unverified"
    assert sources.sources() == [old]
    [listing] = sources.discover()
    assert listing["plugins"][0]["skills"] == ["keep"]
    assert listing["commit"] == "c0ffee"
    assert sources.sources() == [listing]
    assert sources.install(tmp_path / "skills", "gh:acme:plugins:only") == ["keep"]
    assert not (tmp_path / "skills/only/skills/drop").exists()


def test_details_read_verified_component_names_without_commands_or_credentials(
    tmp_path: Path,
) -> None:
    repo = {
        ".claude-plugin/marketplace.json": b'{"plugins":[{"name":"mixed","source":"./mixed"}]}',
        "mixed/plugin.json": b'{"mcpServers":"./config/services.json","skills":"./skills"}',
        "mixed/config/services.json": json.dumps(
            {
                "mcpServers": {
                    "local": {
                        "command": "do-not-run",
                        "args": ["sensitive"],
                        "env": {"token": "secret"},
                    },
                    "hosted": {
                        "url": "https://invalid.example/sensitive",
                        "headers": {"Authorization": "secret"},
                    },
                }
            }
        ).encode(),
        "mixed/hooks/hooks.json": b'{"hooks":{"PostToolUse":[{"command":"do-not-run"}]}}',
        "mixed/.app.json": b'{"apps":{"planner":{"token":"secret"}}}',
        "mixed/agents/summarise.md": b"private agent",
        "mixed/commands/build.md": b"private command",
        "mixed/skills/read/SKILL.md": _skill("read"),
        "mixed/scripts/launch.py": b"do-not-run",
    }
    files = _urls(repo)
    for path in ("agents/summarise.md", "commands/build.md", "scripts/launch.py"):
        del files[f"{_RAW}/mixed/{path}"]
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    _, plugin = sources.describe("gh:acme:plugins:mixed")
    assert {(row["kind"], row["name"]) for row in plugin["components"]} == {
        ("mcp", "local"),
        ("connector", "hosted"),
        ("connector", "planner"),
        ("hook", "PostToolUse"),
        ("agent", "summarise"),
        ("command", "build"),
        ("skill", "read"),
    }
    shown = json.dumps(plugin["components"])
    for hidden in ("https://", "secret", "token", "sensitive", "do-not-run"):
        assert hidden not in shown
    files[f"{_RAW}/mixed/config/services.json"] = b"{}"
    with pytest.raises(SkillCatalogError, match="didn't match"):
        sources.describe("gh:acme:plugins:mixed")


def test_marketplace_skills_extend_a_manifest_with_no_declared_roots(tmp_path: Path) -> None:
    repo = {
        ".claude-plugin/marketplace.json": json.dumps(
            {"plugins": [{"name": "meeting", "source": "./meeting", "skills": ["./library/one"]}]}
        ).encode(),
        "meeting/plugin.json": b'{"name":"meeting","version":"1.2.3"}',
        "meeting/library/one/SKILL.md": _skill("One"),
    }
    sources = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    sources.add("acme/plugins")
    _, detail = sources.describe("gh:acme:plugins:meeting")
    assert detail["skills"] == ["One"]
    assert sources.install(tmp_path / "skills", "gh:acme:plugins:meeting") == ["One"]
    [installed] = load_skills(tmp_path / "skills")
    assert installed.name == "One"
    assert (installed.plugin_info() or {})["version"] == "1.2.3"


def test_only_components_the_installed_inventory_can_show_are_offered(tmp_path: Path) -> None:
    repo = {
        ".claude-plugin/marketplace.json": json.dumps(
            {
                "plugins": [
                    {"name": "lsp", "source": "./lsp"},
                    {"name": "hooks", "source": "./hooks", "hooks": {"Stop": []}},
                ]
            }
        ).encode(),
        "lsp/.lsp.json": b"{}",
        "hooks/README.md": b"Documentation",
    }
    sources = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    source = sources.add("acme/plugins")
    assert source["plugins"] == []
    assert [p["name"] for p in source["unsupported"]] == ["lsp", "hooks"]
    for name in ("hooks", "lsp"):
        with pytest.raises(SkillCatalogError):
            sources.install(tmp_path / "skills", f"gh:acme:plugins:{name}")
    assert not (tmp_path / "skills").exists()


def test_manifest_keeps_legacy_children_when_root_has_a_skill(tmp_path: Path) -> None:
    repo = {
        ".claude-plugin/marketplace.json": b'{"plugins":[{"name":"pair","source":"./pair"}]}',
        "pair/plugin.json": b'{"name":"pair"}',
        "pair/SKILL.md": _skill("root"),
        "pair/skills/active/SKILL.md": _skill("active"),
    }
    for path, content in repo.items():
        target = tmp_path / "local" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    assert [s.name for s in load_skills(tmp_path / "local")] == ["active"]
    sources = PluginSources(tmp_path, fetch=_urls(repo).__getitem__)
    [plugin] = sources.add("acme/plugins")["plugins"]
    assert plugin["skills"] == ["active"]
    assert sources.install(tmp_path / "skills", "gh:acme:plugins:pair") == ["active"]
    assert [s.name for s in load_skills(tmp_path / "skills")] == ["active"]


@pytest.mark.parametrize("pair,winner", [("ss", "z"), ("ps", "z"), ("sp", "a"), ("pp", "a")])
def test_existing_install_keeps_model_choice(tmp_path: Path, pair: str, winner: str) -> None:
    from coscribe.tools import SkillInventory, build_skill_tools

    root, state = tmp_path / "skills", tmp_path / "state"
    for slug, kind in zip("az", pair, strict=True):
        folder = root / slug
        if kind == "p":
            folder = folder / "skills" / "nested"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_bytes(_skill("Review") + slug.encode())
    inventory = SkillInventory(root, state)
    assert len(inventory.groups["Review"]) == 2
    assert inventory.selected["Review"].body == winner
    assert build_skill_tools(load_skills(root))[0]("Review").endswith(winner)
    other = next(s for s in inventory.groups["Review"] if s.body != winner)
    inventory.select("Review", inventory.key(other.dir))
    assert SkillInventory(root, state).selected["Review"].body == other.body
