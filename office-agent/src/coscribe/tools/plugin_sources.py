"""Plugin sources the person adds to Discover: a GitHub repository with a `marketplace.json`
in the Claude form (in `.claude-plugin/`) or the Codex form (in `.agents/plugins/`),
decision 0058.

The marketplace and each plugin it points to can have different commits. Looking up
every remote tree when adding a marketplace would exhaust GitHub's anonymous quota.
Pin those trees when their details are first opened, before preview or installation.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import shutil
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from threading import Lock
from typing import Any
from urllib.parse import quote
from weakref import WeakValueDictionary

import httpx

from ..state_files import read_state, write_state
from ._plugin_components import component_rows, manifest_at, portable, usable
from .skill_catalog import SOURCE_MARKER, SkillCatalogError, _download
from .skills import _SKILL_SELECTION, _skill_paths, load_skills

_STATE_FILE = "plugin_sources.json"
_API = "https://api.github.com/repos/{repo}"
_RAW = "https://raw.githubusercontent.com/{repo}/{commit}/{path}"
_MARKETPLACES = (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json")
_ADDRESS = re.compile(
    r"^(?:(?:https?://)?(?:www\.)?github\.com/)?([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?"
    r"(?:/tree/([^?#]+))?/?$"
)
_PLUGIN_MAX_BYTES = 50_000_000
_PLUGIN_MAX_FILES = 100_000  # Keep expanded copies within GitHub's recursive tree limit.
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_GITHUB = re.compile(r"https://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?", re.I)
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_INDEX_LOCK = Lock()
_OPEN_LOCKS: WeakValueDictionary[tuple[Path, str], Lock] = WeakValueDictionary()
_READ_ERRORS = (ValueError, LookupError, TypeError, AttributeError)
_LICENSE = re.compile(r"(?:licen[cs]e|copying)(?:\.(?:md|txt|rst))?", re.I)


class _ChangedBlob(SkillCatalogError):
    """A preview must not offer installation after a blob check failed."""


class _InvalidLink(SkillCatalogError):
    """The link has no finite target inside this plugin at the pinned commit."""


def parse_address(address: str) -> tuple[str, str | None]:
    """`owner/repo`, or a github.com address, optionally `/tree/<branch>`."""
    match = _ADDRESS.match(address.strip())
    if match is None:
        raise SkillCatalogError(
            "Give a GitHub repository as owner/name or https://github.com/owner/name"
        )
    owner, name, ref = match.groups()
    return f"{owner}/{name}", ref


def _git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def _local_path(entry: dict[str, Any], plugin_root: str) -> str | None:
    """Where in the repository a marketplace entry's plugin is, or None when it lives
    elsewhere. Claude writes a relative path string; Codex `{"source": "local", "path"}`."""
    source = entry.get("source")
    if isinstance(source, dict) and source.get("source") == "local":
        source = source.get("path")
    if not isinstance(source, str):
        return None
    if not source.startswith("./") and plugin_root:
        source = f"{plugin_root}/{source}"
    path = posixpath.normpath(source.removeprefix("./"))
    if path.startswith(("..", "/")):
        return None
    return "" if path == "." else path


def _author(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("name")
    return _text(value)


def _text(value: object) -> str:
    # A malformed label in one entry must not break search in the whole list.
    return value if isinstance(value, str) else ""


def _relative(path: str) -> bool:
    # Git paths are POSIX paths even when installation is on Windows.
    return not any(c in path for c in ("\\", ":", "\0")) and all(
        part and not part.endswith((" ", ".")) and part.lower() != ".git"
        for part in path.split("/")
    )


def _external(spec: dict[str, Any]) -> dict[str, Any]:
    if spec["source"] == "command":
        return {"status": "command"}
    match = _GITHUB.fullmatch(str(spec.get("url", "")))
    if not match or match[1].endswith(("/.", "/..")):
        return {"status": "host"}
    remote: dict[str, Any] = {"repo": match[1], "status": "pending"}
    raw = spec.get("path", "")
    if not isinstance(raw, str) or raw.removeprefix("./").startswith("/"):
        return {**remote, "status": "invalid"}
    path = raw.removeprefix("./").removesuffix("/") if raw != "." else ""
    if (not path and spec["source"] == "git-subdir") or (path and not _relative(path)):
        return {**remote, "status": "invalid"}
    remote["path"] = path
    if "sha" in spec:
        sha = spec["sha"]
        if not isinstance(sha, str) or not _SHA.fullmatch(sha):
            return {**remote, "status": "invalid_pin"}
        remote["commit"] = sha.lower()
    else:
        ref = spec.get("ref", "HEAD")
        if not isinstance(ref, str) or not ref.strip() or ref in (".", ".."):
            return {**remote, "status": "invalid_pin"}
        remote["ref"] = ref
    return remote


def _folder(blobs: dict[str, Any], path: str) -> dict[str, Any]:
    prefix = f"{path}/" if path else ""
    return {
        p[len(prefix) :]: b
        for p, b in blobs.items()
        if p.startswith(prefix) and not p.startswith(".git/")
    }


def _link_targets(links: dict[str, str], folders: dict[str, dict[str, str]]) -> dict[str, str]:
    """Resolve a chain to a file or directory in the plugin's own tree."""
    resolved: dict[str, str] = {}
    active: set[str] = set()

    def follow(path: str) -> str:
        if path not in links:
            return path
        if path in resolved:
            return resolved[path]
        if path in active:
            raise _InvalidLink
        active.add(path)
        target = links[path]
        if not target or target.startswith("/"):
            raise _InvalidLink
        # Resolve each component before '..' so a directory alias cannot mask
        # an escape or a missing intermediate folder.
        node = posixpath.dirname(path)
        for part in target.split("/"):
            if node not in folders:
                raise _InvalidLink
            if part in ("", "."):
                continue
            if part == ".." and node:
                node = posixpath.dirname(node)
            elif part in folders[node]:
                node = follow(folders[node][part])
            else:
                raise _InvalidLink
        active.remove(path)
        resolved[path] = node
        return node

    return {path: follow(path) for path in links}


def _link_copies(files: dict[str, Any], read: Callable[[str], bytes]) -> dict[str, Any]:
    """Map each install path to its actual Git blob. Never create links on disk."""
    links = [p for p, blob in files.items() if blob.get("mode") == "120000"]
    if not links:
        return files
    folders: dict[str, dict[str, str]] = {}
    for path in files:
        if not _relative(path):
            raise _InvalidLink
        while path:
            parent, name = posixpath.split(path)
            folders.setdefault(parent, {})[name] = path
            path = parent

    copies: dict[str, Any] = {}
    active: set[str] = set()

    def copy(path: str, dest: str) -> None:
        source = targets.get(path, path)
        # A link to an ancestor is a cycle even when the link chain itself ends.
        if source in active or len(copies) >= _PLUGIN_MAX_FILES:
            raise _InvalidLink
        if source in files:
            copies[dest] = files[source]
            return
        active.add(source)
        for name, child in folders[source].items():
            copy(child, posixpath.join(dest, name))
        active.remove(source)

    try:
        targets = _link_targets({p: read(p).decode("utf-8") for p in links}, folders)
        copy("", "")
    except RecursionError as exc:
        raise _InvalidLink from exc
    return copies


def _listing(entry: dict[str, Any], root: str, owner: str) -> dict[str, Any] | None:
    name = entry.get("name")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        return None
    spec = entry.get("source")
    if isinstance(spec, dict) and spec.get("source") in ("url", "git-subdir", "command"):
        location = _external(spec)
        selection = entry.get("skills")
    else:
        path = _local_path(entry, root)
        if path is None:
            return None
        location = {"path": path}
        selection = entry.get("skills") if not path else None
    return {
        "name": name,
        "title": _text(entry.get("displayName")) or name,
        "description": _text(entry.get("description")),
        "version": _text(entry.get("version")),
        "author": _author(entry.get("author")) or ("" if "status" in location else owner),
        "selection": selection,
        "skills": [],
        "skill_paths": [],
        "files": [],
        "components": [],
        **location,
    }


def _include(path: str, selected: set[PurePosixPath], excluded: set[PurePosixPath]) -> bool:
    # A sibling skill's scripts and assets belong to that skill. Shared scripts, licenses
    # and notices outside skill directories still belong to the selected plugin.
    relative = PurePosixPath(path)
    if path in _MARKETPLACES or path.casefold() in (SOURCE_MARKER, _SKILL_SELECTION):
        return False
    for parent in relative.parents:
        if parent in selected:
            return True
        if parent in excluded and (parent.parts or relative.name == "SKILL.md"):
            return False
    return True


class PluginSources:
    """The sources kept in `<state_dir>/plugin_sources.json`, each with the plugins it listed
    when it was added. `fetch` downloads a URL's bytes (replaced in tests)."""

    def __init__(self, state_dir: Path, *, fetch: Callable[[str], bytes] | None = None) -> None:
        self._path = Path(state_dir) / _STATE_FILE
        self._fetch = fetch or _download

    def sources(self, *, changing: bool = False) -> list[dict[str, Any]]:
        return read_state(self._path, list, changing=changing)

    def _save(self, sources: list[dict[str, Any]]) -> None:
        write_state(self._path, sources, indent=1)

    def _get(self, url: str) -> bytes:
        try:
            return self._fetch(url)
        except (httpx.HTTPError, OSError, LookupError) as exc:
            raise SkillCatalogError(f"Couldn't download {url}: {exc}") from exc

    def add(self, address: str) -> dict[str, Any]:
        """Reads the repository's marketplace at its branch's current commit; adding a source
        again re-reads it at the newest commit."""
        repo, ref = parse_address(address)
        try:
            source = self._read(repo, ref)
        except SkillCatalogError:
            raise
        except _READ_ERRORS as exc:
            # An answer not in the shape GitHub's API or the marketplace format promise.
            raise SkillCatalogError(f"Couldn't read {repo} as a plugin source") from exc
        with _INDEX_LOCK:
            self._save([s for s in self.sources(changing=True) if s["repo"] != repo] + [source])
        return source

    def _tree(self, repo: str, commit: str) -> dict[str, Any]:
        api = _API.format(repo=repo)
        tree = json.loads(self._get(f"{api}/git/trees/{commit}?recursive=1"))
        if tree.get("truncated"):
            raise SkillCatalogError(f"{repo} is too large to read as a plugin source")
        return {e["path"]: e for e in tree["tree"] if e.get("type") == "blob"}

    def _read(self, repo: str, ref: str | None) -> dict[str, Any]:
        api = _API.format(repo=repo)
        commit_info = json.loads(self._get(f"{api}/commits/{quote(ref or 'HEAD', safe='')}"))
        commit = commit_info["sha"]
        blobs = self._tree(repo, commit)
        found = next((path for path in _MARKETPLACES if path in blobs), None)
        if found is None:
            raise SkillCatalogError(
                f"{repo} has no marketplace.json ({' or '.join(_MARKETPLACES)})"
            )
        marketplace = json.loads(self._verified(repo, commit, found, blobs[found]["sha"]))
        metadata = marketplace.get("metadata") or {}
        plugin_root = str(metadata.get("pluginRoot") or "").removeprefix("./").strip("/")
        owner = _author(marketplace.get("owner"))
        entries = marketplace.get("plugins") or []
        plugins = [
            plugin
            for entry in entries
            if isinstance(entry, dict) and (plugin := _listing(entry, plugin_root, owner))
        ]

        def local(plugin: dict[str, Any]) -> dict[str, Any]:
            if "status" in plugin:
                return plugin
            try:
                return self._describe(repo, commit, plugin, _folder(blobs, plugin["path"]))
            except _InvalidLink:
                return {**plugin, "status": "invalid"}
            except _ChangedBlob:
                return {**plugin, "status": "unverified"}
            except _READ_ERRORS:
                return {**plugin, "status": "unreadable"}

        with ThreadPoolExecutor(max_workers=8) as pool:
            plugins = list(pool.map(local, plugins))
        return {
            "repo": repo,
            "resolved": 2,
            "ref": ref,
            "commit": commit,
            "updated": (commit_info.get("commit") or {}).get("committer", {}).get("date", ""),
            "name": marketplace.get("name") or repo,
            "plugins": plugins,
            "elsewhere": len(entries) - len(plugins),
        }

    def _verified(self, repo: str, commit: str, path: str, sha: str) -> bytes:
        data = self._get(_RAW.format(repo=repo, commit=commit, path=quote(path)))
        if _git_blob_sha(data) != sha:
            raise _ChangedBlob(f"{path} didn't match what the source listed")
        return data

    def _describe(
        self, repo: str, commit: str, listing: dict[str, Any], files: dict[str, Any]
    ) -> dict[str, Any]:
        plugin = listing.copy()
        plugin.pop("status", None)
        prefix = f"{plugin['path']}/" if plugin["path"] else ""

        def data(path: str) -> bytes:
            blob = files[path]
            return self._verified(repo, commit, blob["path"], blob["sha"])

        files = _link_copies(files, data)
        manifest_path, manifest = manifest_at(files.__contains__, data)
        available = {PurePosixPath(p).parent for p in files if PurePosixPath(p).name == "SKILL.md"}
        plugin["subset"] = plugin["selection"] is not None
        selected = _skill_paths(available, manifest, manifest_path, plugin["selection"])
        chosen = set(selected)
        excluded = available - chosen
        plugin["skill_paths"] = [str(p) for p in selected]
        plugin["skills"] = sorted(p.name or plugin["name"] for p in selected)
        plugin["files"] = [
            {
                "path": p,
                "sha": b["sha"],
                "size": b.get("size", 0),
                **({"target": b["path"]} if b["path"] != prefix + p else {}),
            }
            for p, b in files.items()
            if _include(p, chosen, excluded)
        ]
        plugin["components"] = component_rows(
            (f["path"] for f in plugin["files"]),
            manifest,
            data,
            fixed=portable(manifest_path, manifest),
            preview=True,
        )
        plugin["license"] = _text(manifest.get("license"))
        interface = manifest.get("interface") or {}
        plugin["description"] = (
            plugin["description"]
            or _text(manifest.get("description"))
            or _text(interface.get("shortDescription"))
        )
        plugin["title"] = _text(interface.get("displayName")) or plugin["title"]
        plugin["version"] = plugin["version"] or _text(manifest.get("version"))
        plugin["author"] = plugin["author"] or _author(manifest.get("author"))
        if not plugin["skills"] and not plugin["components"]:
            plugin["status"] = "no_skills"
        return plugin

    def remove(self, repo: str) -> None:
        with _INDEX_LOCK:
            sources = self.sources(changing=True)
            kept = [s for s in sources if s["repo"] != repo]
            if len(kept) == len(sources):
                raise SkillCatalogError(f"{repo!r} isn't a source")
            self._save(kept)

    def _pinned(self, source: dict[str, Any]) -> dict[str, Any]:
        if source.get("resolved") == 2:
            return source
        # An old index counted recursive files. Rebuild at its original revision only.
        try:
            refreshed = self._read(source["repo"], source["commit"])
            if refreshed["commit"] == source["commit"]:
                return {**refreshed, "ref": source.get("ref")}
        except _READ_ERRORS as exc:
            raise SkillCatalogError("Unable to read the pinned index") from exc
        raise SkillCatalogError("The source no longer matches the pinned commit")

    def discover(self) -> list[dict[str, Any]]:
        result = []
        for source in self.sources():
            try:
                result.append(self._pinned(source))
            except SkillCatalogError:
                # Leave the user's pin intact for retry without advertising a stale count.
                continue
        return result

    def plugin(self, plugin_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """A source's plugin by its id, `gh:<owner>:<repo>:<name>`."""
        parts = plugin_id.split(":", 3)
        if len(parts) == 4 and parts[0] == "gh":
            repo = f"{parts[1]}/{parts[2]}"
            for source in self.sources():
                if source["repo"] == repo:
                    source = self._pinned(source)
                    found = next((p for p in source["plugins"] if p["name"] == parts[3]), None)
                    if found is not None:
                        return source, found
        raise SkillCatalogError(f"{plugin_id!r} isn't in Discover")

    def _resolve(self, market_commit: str, listing: dict[str, Any]) -> dict[str, Any]:
        item = listing.copy()
        repo, path = item["repo"], item["path"]
        if not item.get("commit"):
            api = _API.format(repo=repo)
            try:
                info = json.loads(self._get(f"{api}/commits/{quote(item['ref'], safe='')}"))
                if not _SHA.fullmatch(info["sha"]):
                    return {**item, "status": "pin_failed"}
                item["commit"] = info["sha"].lower()
            except _READ_ERRORS:
                return {**item, "status": "pin_failed"}
        # Keep a successful pin even when the tree or manifest needs a retry.
        commit = item["commit"]
        try:
            tree = self._tree(repo, commit)
            files = _folder(tree, path)
            if not files:
                return {**item, "status": "missing_folder"}
            if any(not _relative(p) for p in files):
                return {**item, "status": "invalid"}
            if any(not _SHA.fullmatch(b["sha"]) for b in files.values()):
                return {**item, "status": "unverified"}
            plugin = self._describe(repo, commit, item, files)
        except _InvalidLink:
            return {**item, "status": "invalid"}
        except _ChangedBlob:
            return {**item, "status": "unverified"}
        except _READ_ERRORS:
            return {**item, "status": "unreadable"}
        prefix = path + "/" if path else ""
        license_file = next((prefix + p for p in files if _LICENSE.fullmatch(p)), None)
        plugin["license_file"] = license_file or next(
            (p for p in tree if _LICENSE.fullmatch(p)), None
        )
        # Both revisions matter: a new marketplace can select another folder
        # or another subset from exactly the same upstream commit.
        plugin["revision"] = f"{market_commit}:{commit}"
        return plugin

    def resolve(self, plugin_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Save the pin or failure for one opened row. Listing and preview GETs stay read-only."""
        # Two windows can open the same unpinned row together. Share the first
        # resolution without making unrelated rows wait for GitHub.
        with _INDEX_LOCK:
            lock = _OPEN_LOCKS.setdefault((self._path, plugin_id), Lock())
        with lock:
            return self._open(plugin_id)

    def _open(self, plugin_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        source, item = self.plugin(plugin_id)
        if not item.get("repo") or item.get("status") not in (
            "pending",
            "pin_failed",
            "unreadable",
            "unverified",
            "missing_folder",
        ):
            return source, item
        return self._save_row(source, item, self._resolve(source["commit"], item))

    def _save_row(
        self, source: dict[str, Any], item: dict[str, Any], resolved: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        # Other details, source removal and re-adding a marketplace can all
        # finish during a remote read. Only replace the row we actually read.
        with _INDEX_LOCK:
            sources = self.sources(changing=True)
            for index, current in enumerate(sources):
                if current["repo"] != source["repo"] or current["commit"] != source["commit"]:
                    continue
                if current.get("resolved") != 2:
                    sources[index] = current = source
                for pos, saved in enumerate(current["plugins"]):
                    if saved["name"] != item["name"]:
                        continue
                    if saved != item:
                        return current, saved
                    current["plugins"][pos] = resolved
                    self._save(sources)
                    return current, resolved
        raise SkillCatalogError("The source has changed. Refresh the plugin.")

    def _reviewed(
        self, plugin_id: str, commit: str | None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        source, plugin = self.plugin(plugin_id)
        if plugin.get("repo"):
            if not commit or commit != plugin.get("revision"):
                raise SkillCatalogError("The source has changed. Refresh the plugin.")
        elif commit is not None and source["commit"] != commit:
            raise SkillCatalogError("The source has changed. Refresh the plugin.")
        if plugin.get("status") not in (None, "no_skills"):
            raise SkillCatalogError("Plugin not available")
        return source, plugin

    def file(self, plugin_id: str, path: str, *, commit: str | None = None) -> bytes:
        source, plugin = self._reviewed(plugin_id, commit)
        entry = next((f for f in plugin["files"] if f["path"] == path), None)
        if entry is None:
            raise SkillCatalogError(f"No such file: {path!r}")
        return self._checked(source, plugin, entry)

    def _checked(
        self, source: dict[str, Any], plugin: dict[str, Any], entry: dict[str, Any]
    ) -> bytes:
        prefix = f"{plugin['path']}/" if plugin["path"] else ""
        return self._verified(
            plugin.get("repo", source["repo"]),
            plugin.get("commit", source["commit"]),
            entry.get("target", prefix + entry["path"]),
            entry["sha"],
        )

    def install(self, skills_dir: Path, plugin_id: str, *, commit: str | None = None) -> list[str]:
        """Downloads the resolved package into `<skills_dir>/<name>`; returns its skills' names."""
        source, plugin = self._reviewed(plugin_id, commit)
        if not plugin["skills"] and not usable(plugin.get("components", [])):
            raise SkillCatalogError("Plugin components not supported yet")
        root = Path(skills_dir)
        root.mkdir(parents=True, exist_ok=True)
        target = root / plugin["name"]
        if target.exists():
            raise SkillCatalogError(f"A plugin or skill named {plugin['name']!r} is already added")
        if sum(f["size"] for f in plugin["files"]) > _PLUGIN_MAX_BYTES:
            raise SkillCatalogError(f"{plugin['name']} is over 50 MB")
        staging = Path(tempfile.mkdtemp(prefix=f".{plugin['name']}-", dir=root))
        try:
            for entry in plugin["files"]:
                dest = (staging / entry["path"]).resolve()
                if not dest.is_relative_to(staging.resolve()):
                    raise SkillCatalogError(f"Unsafe path in the source: {entry['path']}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(self._checked(source, plugin, entry))
            # Export keeps the selected paths but omits private source provenance.
            # Never edit the downloaded manifest to record the marketplace override.
            marker = {"repo": source["repo"], "commit": source["commit"], "plugin": plugin["name"]}
            if plugin.get("repo"):
                marker.update(
                    marketplace=source["repo"],
                    marketplace_commit=source["commit"],
                    repo=plugin["repo"],
                    commit=plugin["commit"],
                    path=plugin["path"],
                )
            if plugin.get("subset"):
                (staging / _SKILL_SELECTION).write_text(
                    json.dumps({"skill_paths": plugin["skill_paths"]}), encoding="utf-8"
                )
            (staging / SOURCE_MARKER).write_text(
                json.dumps(marker),
                encoding="utf-8",
            )
            staging.rename(target)
        except SkillCatalogError as exc:
            if plugin.get("repo"):
                # A package can fail after its manifest passed. Retain the pin
                # and selection for Retry, but withdraw the unverified preview.
                status = "unverified" if isinstance(exc, _ChangedBlob) else "unreadable"
                failed: dict[str, Any] = dict(
                    plugin, status=status, files=[], skills=[], skill_paths=[], components=[]
                )
                self._save_row(source, plugin, failed)
            raise
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
        return [s.name for s in load_skills(root) if s.plugin_dir == target or s.dir == target]
