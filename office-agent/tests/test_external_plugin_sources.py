"""A marketplace can list more repositories than one GitHub client can query at once."""

import json
from pathlib import Path

import pytest

from coscribe.tools import PluginSources, SkillCatalogError, all_skills, load_skills, plugin_sources

from .test_plugin_resolution import _skill, _urls
from .test_plugin_sources import _API, _RAW, _blob

ID = "gh:acme:plugins:notes"
SHA = "ab" * 20
API = "https://api.github.com/repos/team/notes"
RAW = f"https://raw.githubusercontent.com/team/notes/{SHA}"
URL = "https://github.com/team/notes.git"
MARKET = ".claude-plugin/marketplace.json"


def marketplace(spec, *, market=MARKET, selection=None, commit="c0ffee"):
    entries = [
        {"name": "notes", "source": spec, "skills": selection},
        {"name": "here", "source": "./here"},
        {"name": "editor", "source": {"source": "command", "command": "never-run"}},
        {"name": "lsp", "source": "./lsp"},
    ]
    files = _urls(
        {
            market: json.dumps({"plugins": entries}).encode(),
            "here/skills/local/SKILL.md": _skill("local"),
            "lsp/.claude-plugin/plugin.json": b'{"name":"lsp","lspServers":{}}',
        }
    )
    return {
        key.replace("c0ffee", commit): data.replace(b"c0ffee", commit.encode())
        for key, data in files.items()
    }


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
    spec = {"source": kind, "url": URL, "sha": SHA.upper(), "ref": "moving"}
    spec["path"] = f"./{folder}/" if folder else "."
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
        prefix + ".claude-plugin/plugin.json": json.dumps(
            {
                "name": "notes",
                "license": "MIT",
                "version": "2.0",
                "author": {"name": "Team"},
                "interface": {"shortDescription": "Tidy notes"},
            }
        ).encode(),
        prefix + "skills/tidy/SKILL.md": _skill("tidy"),
        prefix + "skills/hidden/SKILL.md": _skill("hidden"),
        prefix + ".mcp.json": b"not json",
        prefix + "mcp.json": b'{"mcpServers":{"mail":{"command":"never-run"}}}',
        "LICENSE": b"Package terms",
    }
    if folder:
        packages["kit-extra/skills/neighbor/SKILL.md"] = _skill("neighbor")
        packages["kit/LICENSE.txt"] = b"Plugin terms"
    files.update(target(packages))
    market, row = sources.resolve(ID)
    assert market["repo"] == "acme/plugins"
    assert (row["repo"], row["commit"], row["path"]) == ("team/notes", SHA, folder)
    assert row["revision"] == f"{market['commit']}:{SHA}"
    assert (row["author"], row["version"], row["description"]) == ("Team", "2.0", "Tidy notes")
    assert row["license"] == "MIT"
    assert row["license_file"] == ("kit/LICENSE.txt" if folder else "LICENSE")
    assert row["skills"] == ["tidy"]
    assert all("target" not in entry for entry in row["files"])
    assert row["components"] == [
        {"kind": "mcp", "name": "mail", "path": "mcp.json", "description": ""}
    ]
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
    files[link] = b'{"sha":"unresolved"}'
    assert sources.resolve(ID)[1]["status"] == "pin_failed"
    files[link] = json.dumps({"sha": SHA.upper()}).encode()
    assert sources.resolve(ID)[1]["status"] == "unreadable"
    assert sources.discover()[0]["plugins"][0]["status"] == "unreadable"
    assert sources.plugin("gh:acme:plugins:here")[1]["skills"] == ["local"]

    files.update(
        target(
            {
                "kit/skills/tidy/SKILL.md": _skill("tidy"),
                "kit/.mcp.json": b'{"mcpServers":{"mail":{"command":"never-run"}}}',
            }
        )
    )
    del files[link]
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    _, row = sources.resolve(ID)
    assert row["skills"] == ["tidy"] and row["commit"] == SHA
    assert not row["license"]
    del files[f"{RAW}/kit/skills/tidy/SKILL.md"]
    for failure, message in (("unreadable", "Couldn't download"), ("unverified", "didn't match")):
        if failure == "unverified":
            files[f"{RAW}/kit/skills/tidy/SKILL.md"] = b"changed"
        with pytest.raises(SkillCatalogError, match=message):
            sources.install(tmp_path / "skills", ID, commit=row["revision"])
        assert not list((tmp_path / "skills").iterdir())
        failed = sources.discover()[0]["plugins"][0]
        assert failed["status"] == failure
        for field in ("files", "skills", "skill_paths", "components"):
            assert failed[field] == []
        with pytest.raises(SkillCatalogError, match="not available"):
            sources.install(tmp_path / "skills", ID, commit=row["revision"])
        assert sources.resolve(ID)[1]["revision"] == row["revision"]
    files[f"{RAW}/kit/skills/tidy/SKILL.md"] = _skill("tidy")
    assert sources.install(tmp_path / "skills", ID, commit=row["revision"]) == ["tidy"]


@pytest.mark.parametrize(
    "bad",
    [
        {"path": "../sibling"},
        {"path": "folder/../sibling"},
        {"path": "/absolute"},
        {"path": "folder\\outside"},
        {"path": "D:/other"},
        {"path": "kit/.Git/config"},
        {"path": "kit /sub"},
        {"path": "kit\0"},
        {"path": ""},
        {"url": "https://github.com.invalid/org/name"},
        {"url": "https://github.com/team/."},
        {"url": "https://github.com/team/.."},
        {"url": "file:///somewhere"},
        {"ref": "."},
        {"ref": ".."},
        {"ref": " "},
        {"ref": None},
        {"sha": "main"},
        {"sha": "1" * 39},
        {"sha": ""},
    ],
)
def test_bad_locations_and_pins_stay_visible_and_cannot_be_followed(tmp_path: Path, bad):
    files = marketplace({"source": "git-subdir", "url": URL, "path": "kit", **bad})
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


@pytest.mark.parametrize("refresh", [False, True])
def test_late_detail_never_restores_a_deleted_or_replaced_source(tmp_path: Path, refresh: bool):
    spec = {"source": "url", "url": URL, "sha": SHA}
    files = marketplace(spec)
    files.update(target({"skills/tidy/SKILL.md": _skill("tidy")}))

    def fetch(url: str) -> bytes:
        if url.startswith(API):
            other = PluginSources(tmp_path, fetch=files.__getitem__)
            other.remove("acme/plugins")
            if refresh:
                files.update(marketplace(spec, commit="decade"))
                other.add("acme/plugins")
        return files[url]

    sources = PluginSources(tmp_path, fetch=fetch)
    sources.add("acme/plugins")
    with pytest.raises(SkillCatalogError, match="changed"):
        sources.resolve(ID)
    if refresh:
        source, row = sources.plugin(ID)
        assert source["commit"] == "decade" and row["status"] == "pending"
    else:
        assert sources.sources() == []


def test_legacy_index_keeps_its_pin_when_first_opening_an_external_entry(tmp_path: Path):
    files = marketplace({"source": "url", "url": URL, "sha": SHA})
    files[f"{_API}/commits/c0ffee"] = files.pop(f"{_API}/commits/HEAD")
    files.update(target({"skills/tidy/SKILL.md": _skill("tidy")}))
    old = {"repo": "acme/plugins", "commit": "c0ffee", "ref": "release", "plugins": []}
    (tmp_path / "plugin_sources.json").write_text(json.dumps([old]), encoding="utf-8")
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.resolve(ID)
    files.clear()
    source, row = PluginSources(tmp_path, fetch=files.__getitem__).plugin(ID)
    assert (source["ref"], source["commit"]) == ("release", "c0ffee")
    assert row["revision"] == f"c0ffee:{SHA}" and row["skills"] == ["tidy"]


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


@pytest.mark.parametrize(
    "change,status",
    [
        ({"mode": "120000"}, "invalid"),
        ({"sha": "bad"}, "unverified"),
        ({"truncated": True}, "unreadable"),
    ],
)
def test_incomplete_or_unverifiable_tree_is_rejected_before_preview(tmp_path: Path, change, status):
    files = marketplace({"source": "url", "url": URL, "sha": SHA})
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    tree = target({"skills/tidy/SKILL.md": b"missing"})
    url = f"{API}/git/trees/{SHA}?recursive=1"
    response = json.loads(tree[url])
    if "truncated" in change:
        response.update(change)
    else:
        response["tree"][0].update(change)
    files.update(tree)
    files[url] = json.dumps(response).encode()
    _, row = sources.resolve(ID)
    assert row["status"] == status and row["files"] == []


def linked_package(tmp_path: Path, links: dict[str, str]):
    files = marketplace({"source": "git-subdir", "url": URL, "path": "kit", "sha": SHA})
    blobs = {
        "outside": b"not in this plugin",
        "kit/skills/tidy/SKILL.md": _skill("tidy"),
        "kit/shared/run": b"script contents",
        "kit/shared/docs/guide.md": b"guide",
        **{f"kit/{path}": value.encode() for path, value in links.items()},
    }
    files.update(target(blobs))
    url = f"{API}/git/trees/{SHA}?recursive=1"
    tree = json.loads(files[url])
    for entry in tree["tree"]:
        if entry["path"].removeprefix("kit/") in links:
            entry["mode"] = "120000"
    files[url] = json.dumps(tree).encode()
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    return sources, files


def test_file_and_folder_links_preview_and_install_verified_copies(tmp_path: Path):
    links = {"skills/tidy/scripts": "../../shared/", "tool": "./skills/tidy/scripts/run"}
    sources, files = linked_package(tmp_path, links)
    _, row = sources.resolve(ID)
    assert "status" not in row
    pin = row["revision"]
    copies = {
        "tool": "shared/run",
        "skills/tidy/scripts/run": "shared/run",
        "skills/tidy/scripts/docs/guide.md": "shared/docs/guide.md",
    }
    saved = PluginSources(tmp_path, fetch=files.__getitem__)
    skills = tmp_path / "skills"
    assert saved.install(skills, ID, commit=pin) == ["tidy"]
    for alias, original in copies.items():
        data = files[f"{RAW}/kit/{original}"]
        entry = next(f for f in row["files"] if f["path"] == alias)
        assert (entry["sha"], entry["size"]) == (_blob(data), len(data))
        assert saved.file(ID, alias, commit=pin) == data
        assert (skills / "notes" / alias).read_bytes() == data
    assert not any(p.is_symlink() for p in skills.rglob("*"))


def test_folder_copies_count_toward_the_file_limit(tmp_path: Path, monkeypatch):
    sources, _ = linked_package(tmp_path, {"alias": "shared"})
    # Three regular files and two copies.
    monkeypatch.setattr(plugin_sources, "_PLUGIN_MAX_FILES", 4)
    assert sources.resolve(ID)[1]["status"] == "invalid"


@pytest.mark.parametrize(
    "links",
    [
        {"link": "../outside"},
        {"link": "/shared/run"},
        {"link": ""},
        {"link": "missing"},
        {"link": "missing/../shared/run"},
        {"link": "shared/run/."},
        {"a": "b", "b": "a"},
        {"shared/self": "."},
        {"a": "shared", "shared/b": "../a"},
    ],
)
def test_invalid_link_rejects_the_package(tmp_path: Path, links):
    sources, _ = linked_package(tmp_path, links)
    _, row = sources.resolve(ID)
    assert row["status"] == "invalid" and not row["files"]
    with pytest.raises(SkillCatalogError):
        sources.install(tmp_path / "skills", ID, commit=row.get("revision"))
    assert not (tmp_path / "skills").exists()


def test_local_marketplace_link_cannot_reach_a_sibling_plugin(tmp_path: Path):
    files = marketplace({"source": "url", "url": URL, "sha": SHA})
    url = f"{_API}/git/trees/c0ffee?recursive=1"
    tree = json.loads(files[url])
    path, link = "here/alias", b"../lsp"
    tree["tree"].append({"type": "blob", "mode": "120000", "path": path, "sha": _blob(link)})
    files[url] = json.dumps(tree).encode()
    files[f"{_RAW}/{path}"] = link
    source = PluginSources(tmp_path, fetch=files.__getitem__).add("acme/plugins")
    rows = {p["name"]: p for p in source["plugins"]}
    assert rows["here"]["status"] == "invalid" and rows["lsp"]["status"] == "no_skills"


def test_changed_link_or_target_cannot_install(tmp_path: Path):
    sources, files = linked_package(tmp_path, {"tool": "shared/run"})
    files[f"{RAW}/kit/tool"] = b"other"
    assert sources.resolve(ID)[1]["status"] == "unverified"
    files[f"{RAW}/kit/tool"] = b"shared/run"
    pin = sources.resolve(ID)[1]["revision"]
    files[f"{RAW}/kit/shared/run"] = b"changed"
    with pytest.raises(SkillCatalogError, match="didn't match"):
        sources.file(ID, "tool", commit=pin)
    with pytest.raises(SkillCatalogError, match="didn't match"):
        sources.install(tmp_path / "skills", ID, commit=pin)
    assert not list((tmp_path / "skills").iterdir())


@pytest.mark.parametrize(("folder", "name"), [("skills/fix-test/", "fix-test"), ("", "notes")])
def test_unnamed_skill_loads_under_its_folder_name_after_install(tmp_path: Path, folder, name):
    files = marketplace({"source": "url", "url": URL, "sha": SHA})
    files.update(target({f"{folder}SKILL.md": b"---\ndescription: Fix a test\n---\nBody"}))
    sources = PluginSources(tmp_path, fetch=files.__getitem__)
    sources.add("acme/plugins")
    _, row = sources.resolve(ID)
    skills = tmp_path / "skills"
    assert sources.install(skills, ID, commit=row["revision"]) == row["skills"] == [name]
    assert [skill.name for skill in load_skills(skills)] == [name]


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
