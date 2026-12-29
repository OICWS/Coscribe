"""A marketplace can list more repositories than one GitHub client can query at once."""

import json
from pathlib import Path

import pytest

from coscribe.tools import PluginSources, SkillCatalogError, all_skills, load_skills

from .test_plugin_resolution import _skill, _urls
from .test_plugin_sources import _blob

ID = "gh:acme:plugins:notes"
SHA = "1" * 40
API = "https://api.github.com/repos/team/notes"
RAW = f"https://raw.githubusercontent.com/team/notes/{SHA}"
URL = "https://github.com/team/notes.git"
MARKET = ".claude-plugin/marketplace.json"


def marketplace(spec, *, market=MARKET, selection=None):
    entries = [
        {"name": "notes", "source": spec, "skills": selection},
        {"name": "here", "source": "./here"},
        {"name": "editor", "source": {"source": "command", "command": "never-run"}},
        {"name": "lsp", "source": "./lsp"},
    ]
    return _urls(
        {
            market: json.dumps({"plugins": entries}).encode(),
            "here/skills/local/SKILL.md": _skill("local"),
            "lsp/.claude-plugin/plugin.json": b'{"name":"lsp","lspServers":{}}',
        }
    )


def target(files, ref="HEAD", sha=SHA):
    tree = [
        {"path": path, "sha": _blob(data), "size": len(data), "type": "blob"}
        for path, data in files.items()
    ]
    return {
        f"{API}/commits/{ref}": json.dumps({"sha": sha}).encode(),
        f"{API}/git/trees/{sha}?recursive=1": json.dumps({"tree": tree}).encode(),
        **{f"{RAW}/{path}": data for path, data in files.items()},
    }


@pytest.mark.parametrize("kind,folder", [("url", ""), ("url", "kit"), ("git-subdir", "kit")])
def test_only_opened_entry_reads_its_pinned_folder_and_selected_skills(
    tmp_path: Path, kind: str, folder: str
) -> None:
    spec = {"source": kind, "url": URL, "sha": SHA, "ref": "moving"}
    if folder:
        spec["path"] = "./" + folder
    files = marketplace(spec, selection=["./skills/tidy"])
    calls = []

    def fetch(url):
        calls.append(url)
        return files[url]

    sources = PluginSources(tmp_path, fetch=fetch)
    listing = sources.add("acme/plugins")
    assert [p["name"] for p in listing["plugins"]] == ["notes", "here", "editor", "lsp"]
    assert listing["elsewhere"] == 0
    [saved] = sources.discover()
    assert saved["plugins"][0]["status"] == "pending"
    assert saved["plugins"][2]["status"] == "command"
    assert saved["plugins"][3]["status"] == "no_skills"
    assert "never-run" not in json.dumps(saved)
    with pytest.raises(SkillCatalogError):
        sources.install(tmp_path / "skills", "gh:acme:plugins:editor")
    assert not any("team/notes" in url for url in calls)

    prefix = folder + "/" if folder else ""
    packages = {
        prefix + ".claude-plugin/plugin.json": b'{"name":"notes","license":"MIT"}',
        prefix + "skills/tidy/SKILL.md": _skill("tidy"),
        prefix + "skills/hidden/SKILL.md": _skill("hidden"),
        prefix + ".mcp.json": b'{"mcpServers":{"mail":{"command":"never-run"}}}',
        "LICENSE": b"Package terms",
    }
    if folder:
        packages["kit-extra/skills/neighbor/SKILL.md"] = _skill("neighbor")
    files.update(target(packages))
    market, row = sources.resolve(ID)
    assert market["repo"] == "acme/plugins"
    assert (row["repo"], row["commit"], row["path"]) == ("team/notes", SHA, folder)
    assert row["license"] == "MIT" and row["license_file"] == "LICENSE"
    assert row["skills"] == ["tidy"]
    assert row["components"][0]["name"] == "mail"
    assert sources.file(ID, "skills/tidy/SKILL.md", commit=row["revision"]) == _skill("tidy")
    skills = tmp_path / "skills"
    assert sources.install(skills, ID, commit=row["revision"]) == ["tidy"]
    assert [s.name for s in load_skills(skills)] == ["tidy"]
    assert not (skills / "notes/skills/hidden").exists()
    assert not (skills / "notes/kit-extra").exists()
    assert not (tmp_path / "mcp.json").exists()
    info = next(p for p in all_skills(skills).packages() if p["name"] == "notes")
    assert (info["source_repo"], info["commit"]) == ("team/notes", SHA)
    assert not any("/commits/moving" in url or "neighbor" in url for url in calls)


@pytest.mark.parametrize("ref", ["", "release/v1"])
def test_missing_sha_is_pinned_once_across_restarts_and_a_failed_read(tmp_path: Path, ref: str):
    spec = {"source": "git-subdir", "url": URL, "path": "kit"}
    if ref:
        spec["ref"] = ref
    files = marketplace(spec, market=".agents/plugins/marketplace.json")
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    assert sources.resolve(ID)[1]["status"] == "pin_failed"
    link = f"{API}/commits/" + ("release%2Fv1" if ref else "HEAD")
    files[link] = json.dumps({"sha": SHA}).encode()
    assert sources.resolve(ID)[1]["status"] == "unreadable"
    assert sources.discover()[0]["plugins"][0]["status"] == "unreadable"
    assert sources.plugin("gh:acme:plugins:here")[1]["skills"] == ["local"]

    files.update(target({"kit/skills/tidy/SKILL.md": _skill("tidy")}))
    del files[link]
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    _, row = sources.resolve(ID)
    assert row["skills"] == ["tidy"] and row["commit"] == SHA
    assert not row["license"]
    files[f"{RAW}/kit/skills/tidy/SKILL.md"] = b"changed"
    with pytest.raises(SkillCatalogError, match="didn't match"):
        sources.install(tmp_path / "skills", ID, commit=row["revision"])
    assert not list((tmp_path / "skills").iterdir())
    assert sources.discover()[0]["plugins"][0]["status"] == "unverified"
    files[f"{RAW}/kit/skills/tidy/SKILL.md"] = _skill("tidy")
    assert sources.resolve(ID)[1]["revision"] == row["revision"]
    assert sources.install(tmp_path / "skills", ID, commit=row["revision"]) == ["tidy"]


@pytest.mark.parametrize(
    "bad",
    [
        {"path": "../sibling"},
        {"path": "folder/../sibling"},
        {"path": "/absolute"},
        {"path": "folder\\outside"},
        {"path": "D:/other"},
        {"path": ""},
        {"url": "https://github.com.invalid/org/name"},
        {"url": "file:///somewhere"},
        {"sha": "main"},
        {"sha": "1" * 39},
        {"sha": ""},
    ],
)
def test_bad_locations_and_pins_stay_visible_and_cannot_be_followed(tmp_path: Path, bad):
    files = marketplace({"source": "git-subdir", "url": URL, "path": "kit", "sha": SHA, **bad})
    calls = []

    def fetch(url):
        calls.append(url)
        return files[url]

    sources = PluginSources(tmp_path, fetch=fetch)
    sources.add("acme/plugins")
    before = calls.copy()
    assert sources.resolve(ID)[1]["status"] in {"invalid", "invalid_pin", "host"}
    with pytest.raises(SkillCatalogError):
        sources.install(tmp_path / "skills", ID)
    assert not (tmp_path / "skills").exists()
    assert calls == before


@pytest.mark.parametrize("path", [".claude-plugin/plugin.json", ".mcp.json"])
def test_failed_metadata_hash_is_not_a_partial_preview(tmp_path: Path, path: str) -> None:
    files = marketplace({"source": "url", "url": URL, "sha": SHA})
    files.update(target({path: b"{}", "skills/tidy/SKILL.md": _skill("tidy")}))
    files[f"{RAW}/{path}"] = b'{"license":"MIT"}'
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    _, row = sources.resolve(ID)
    assert row["status"] == "unverified" and not row["files"]
    assert sources.discover()[0]["plugins"][0]["status"] == "unverified"
    with pytest.raises(SkillCatalogError):
        sources.install(tmp_path / "skills", ID, commit=SHA)


def test_deleted_source_stays_removed_if_a_detail_read_finishes_late(tmp_path: Path) -> None:
    files = marketplace({"source": "url", "url": URL, "sha": SHA})
    files.update(target({"skills/tidy/SKILL.md": _skill("tidy")}))

    def fetch(url: str) -> bytes:
        if url.startswith(API):
            PluginSources(tmp_path).remove("acme/plugins")
        return files[url]

    sources = PluginSources(tmp_path, fetch=fetch)
    sources.add("acme/plugins")
    with pytest.raises(SkillCatalogError, match="changed"):
        sources.resolve(ID)
    assert sources.sources() == []


@pytest.mark.parametrize("path", ["/", ".//", "../", "\\outside"])
def test_invalid_url_subdirectory_cannot_select_repository_root(tmp_path: Path, path: str) -> None:
    files = marketplace({"source": "url", "url": URL, "sha": SHA, "path": path})
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    assert sources.resolve(ID)[1]["status"] == "invalid"


def test_invalid_tree_never_offers_add(tmp_path: Path):
    files = marketplace({"source": "git-subdir", "url": URL, "path": "kit", "sha": SHA})
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    files.update(target({"kit2/skills/tidy/SKILL.md": _skill("elsewhere")}))
    assert sources.resolve(ID)[1]["status"] == "missing_folder"
    files.update(target({"kit/../other/SKILL.md": _skill("unknown")}))
    assert sources.resolve(ID)[1]["status"] == "invalid"


def test_two_opens_share_the_same_pin_and_tree(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    files = marketplace({"source": "url", "url": URL})
    files.update(target({"skills/tidy/SKILL.md": _skill("tidy")}))
    calls = []
    start = Barrier(2)

    def fetch(url):
        calls.append(url)
        return files[url]

    def open_plugin():
        start.wait(timeout=5)
        return PluginSources(tmp_path, fetch=fetch).resolve(ID)[1]

    PluginSources(tmp_path, fetch=fetch).add("acme/plugins")
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(open_plugin) for _ in range(2)]
    assert pending[0].result()["revision"] == pending[1].result()["revision"]
    assert calls.count(f"{API}/commits/HEAD") == 1
    assert calls.count(f"{API}/git/trees/{SHA}?recursive=1") == 1


def test_unreadable_display_metadata_cannot_break_marketplace_search(tmp_path: Path):
    spec = {"source": "url", "url": URL, "sha": SHA}
    entry = {"name": "notes", "source": spec, "displayName": [], "description": {"en": "Notes"}}
    files = _urls({MARKET: json.dumps({"plugins": [entry]}).encode()})
    manifest = {"description": ["not a label"], "interface": {"displayName": 42}}
    files.update(target({".claude-plugin/plugin.json": json.dumps(manifest).encode()}))
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    for row in (sources.plugin(ID)[1], sources.resolve(ID)[1]):
        assert row["title"] == "notes"
        assert row["description"] == ""
