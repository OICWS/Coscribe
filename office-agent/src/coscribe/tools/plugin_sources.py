"""Plugin sources the person adds to Discover: a GitHub repository with a `marketplace.json`
in the Claude form (in `.claude-plugin/`) or the Codex form (in `.agents/plugins/`),
decision 0058.

Adding a source pins it to the commit its branch points at then and records each listed
plugin's files with their git blob hashes; a file is downloaded at that commit and must match
its hash before anything lands, so what is added is what was listed. No one has reviewed an
added source, unlike Discover's own catalog (`skill_catalog.py`); the page says so. Only
plugins inside the repository can be installed. Keep the reason for each unavailable entry
without following external repositories, packages or commands.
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
from typing import Any
from urllib.parse import quote

import httpx

from ..state_files import read_state, write_state
from ._plugin_components import component_rows, components
from .skill_catalog import SOURCE_MARKER, SkillCatalogError, _download
from .skills import (
    _MANIFEST_PATHS,
    _default_skill_root,
    _plugin_skills,
    _skill_candidates,
    is_plugin_dir,
    parse_skill_frontmatter,
    plugin_manifest,
    plugin_requirements,
)

_STATE_FILE = "plugin_sources.json"
_API = "https://api.github.com/repos/{repo}"
_RAW = "https://raw.githubusercontent.com/{repo}/{commit}/{path}"
_MARKETPLACES = (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json")
_ADDRESS = re.compile(
    r"^(?:(?:https?://)?(?:www\.)?github\.com/)?([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?"
    r"(?:/tree/([^?#]+))?/?$"
)
_PLUGIN_MAX_BYTES = 50_000_000
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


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
    if not isinstance(source, str) or not source or "\\" in source or ":" in source:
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
    return value if isinstance(value, str) else ""


def _select(
    entry: dict[str, Any], manifest: dict[str, Any], files: dict[str, Any]
) -> tuple[list[PurePosixPath], set[PurePosixPath]]:
    available = {PurePosixPath(p).parent for p in files if PurePosixPath(p).name == "SKILL.md"}
    default = _default_skill_root(available, any(p in files for p in _MANIFEST_PATHS))
    selected = _skill_candidates(manifest.get("skills", entry.get("skills", default)), available)
    if "skills" in manifest and "skills" in entry:
        allowed = set(_skill_candidates(entry["skills"], available))
        selected = [p for p in selected if p in allowed]
    return selected, available.difference(selected)


def _include(path: str, selected: set[PurePosixPath], excluded: set[PurePosixPath]) -> bool:
    # A sibling skill's scripts and assets belong to that skill. Shared scripts, licenses
    # and notices outside skill directories still belong to the selected plugin.
    relative = PurePosixPath(path)
    if path in _MARKETPLACES or path.casefold() == SOURCE_MARKER.casefold():
        return False
    for parent in relative.parents:
        if parent in selected:
            return True
        if parent in excluded and (parent.parts or relative.name == "SKILL.md"):
            return False
    return True


def _files(
    blobs: dict[str, Any],
    files: dict[str, Any],
    prefix: str,
    selected: list[PurePosixPath],
    excluded: set[PurePosixPath],
) -> list[dict[str, Any]]:
    chosen = set(selected)
    included = [
        {"path": p, "sha": b["sha"], "size": b.get("size", 0)}
        for p, b in files.items()
        if _include(p, chosen, excluded)
    ]
    if prefix:
        # Repository licenses can cover files in subdirectories. Retain the original
        # location for verification without replacing a plugin's own terms.
        for legal in (
            "LICENSE",
            "LICENSE.md",
            "LICENSE.txt",
            "NOTICE",
            "NOTICE.md",
            "NOTICE.txt",
            "THIRD_PARTY_NOTICES.md",
        ):
            if legal in blobs and legal not in files:
                blob = blobs[legal]
                included.append(
                    {
                        "path": legal,
                        "src": legal,
                        "sha": blob["sha"],
                        "size": blob.get("size", 0),
                    }
                )
    return included


def _apply_marketplace_roots(staging: Path, plugin: dict[str, Any]) -> None:
    # Once installed, the folder has no marketplace. A local manifest must carry its
    # nonstandard roots for the loader and for export, preserving all other metadata.
    expected = plugin["skill_paths"]
    if not expected or expected == ["SKILL.md"]:
        return
    if all(path.startswith("skills/") and path.count("/") <= 2 for path in expected):
        return
    manifest = plugin_manifest(staging)
    if manifest is not None and "skills" in manifest:
        return
    roots = [str(PurePosixPath(path).parent) for path in expected]
    path = next(
        (staging / p for p in _MANIFEST_PATHS if (staging / p).is_file()), staging / "plugin.json"
    )
    data = manifest if manifest is not None else {"name": plugin["name"]}
    path.write_text(json.dumps({**data, "skills": roots}), encoding="utf-8")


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
        except (ValueError, LookupError, TypeError, AttributeError) as exc:
            # An answer not in the shape GitHub's API or the marketplace format promise.
            raise SkillCatalogError(f"Couldn't read {repo} as a plugin source") from exc
        self._save([s for s in self.sources(changing=True) if s["repo"] != repo] + [source])
        return source

    def _read(self, repo: str, ref: str | None) -> dict[str, Any]:
        api = _API.format(repo=repo)
        commit_info = json.loads(self._get(f"{api}/commits/{quote(ref or 'HEAD', safe='')}"))
        commit = commit_info["sha"]
        tree = json.loads(self._get(f"{api}/git/trees/{commit}?recursive=1"))
        if tree.get("truncated"):
            raise SkillCatalogError(f"{repo} is too large to read as a plugin source")
        blobs = {e["path"]: e for e in tree["tree"] if e.get("type") == "blob"}
        found = next((path for path in _MARKETPLACES if path in blobs), None)
        if found is None:
            raise SkillCatalogError(
                f"{repo} has no marketplace.json ({' or '.join(_MARKETPLACES)})"
            )
        marketplace = json.loads(self._verified(repo, commit, found, blobs[found]["sha"]))
        metadata = marketplace.get("metadata") or {}
        plugin_root = str(metadata.get("pluginRoot") or "").removeprefix("./").strip("/")
        owner = _author(marketplace.get("owner"))

        def read(entry: dict[str, Any]) -> dict[str, Any]:
            name = entry.get("name")
            path = _local_path(entry, plugin_root)
            if path is None or not isinstance(name, str) or not _NAME.fullmatch(name):
                source = entry.get("source")
                kind = source.get("source") if isinstance(source, dict) else None
                reason = "external" if kind and kind != "local" else "invalid"
                if kind == "command":
                    reason = "command"
                return {
                    "name": str(name or ""),
                    "reason": reason,
                    "requirements": [],
                    "license": str(entry.get("license") or ""),
                }
            prefix = f"{path}/" if path else ""
            files = {
                p[len(prefix) :]: b
                for p, b in blobs.items()
                if p.startswith(prefix) and not p.startswith(".git/")
            }
            manifest: dict[str, Any] = {}
            manifest_path = next((m for m in _MANIFEST_PATHS if m in files), None)
            if manifest_path:
                raw = self._verified(
                    repo, commit, prefix + manifest_path, files[manifest_path]["sha"]
                )
                try:
                    manifest = json.loads(raw)
                    if not isinstance(manifest, dict):
                        raise ValueError
                except ValueError:
                    return {"name": name, "reason": "invalid", "requirements": [], "license": ""}
            selected, excluded = _select(entry, manifest, files)
            metadata = {
                "name": name,
                "license": str(manifest.get("license") or entry.get("license") or ""),
                "requirements": plugin_requirements(
                    {**entry, **manifest}, {p.split("/", 1)[0] for p in files}
                ),
            }
            # Marketplace-only declarations and unsupported LSP configurations leave
            # nothing that the installed inventory can display or remove.
            present = plugin_requirements(manifest, {p.split("/", 1)[0] for p in files})
            if not selected and (not set(present).difference({"lsp"}) or "skills" in entry):
                reason = "invalid" if excluded and "skills" in entry else "no_skills"
                return {**metadata, "reason": reason}
            interface = manifest.get("interface") or {}
            return {
                **metadata,
                "title": interface.get("displayName") or entry.get("displayName") or name,
                "description": entry.get("description")
                or manifest.get("description")
                or interface.get("shortDescription")
                or "",
                "version": entry.get("version") or manifest.get("version") or "",
                "author": _author(entry.get("author")) or _author(manifest.get("author")) or owner,
                "path": path,
                "skills": sorted(p.name or name for p in selected),
                "skill_paths": [str(p / "SKILL.md") for p in selected],
                "files": _files(blobs, files, prefix, selected, excluded),
            }

        with ThreadPoolExecutor(max_workers=8) as pool:
            entries = list(
                pool.map(
                    read,
                    (e if isinstance(e, dict) else {} for e in marketplace.get("plugins") or []),
                )
            )
        unsupported = [p for p in entries if "reason" in p]
        return {
            "repo": repo,
            "ref": ref,
            "commit": commit,
            "updated": (commit_info.get("commit") or {}).get("committer", {}).get("date", ""),
            "name": marketplace.get("name") or repo,
            "plugins": [p for p in entries if "reason" not in p],
            "unsupported": unsupported,
            "elsewhere": sum(p["reason"] != "no_skills" for p in unsupported),
        }

    def _verified(self, repo: str, commit: str, path: str, sha: str) -> bytes:
        data = self._get(_RAW.format(repo=repo, commit=commit, path=quote(path)))
        if _git_blob_sha(data) != sha:
            raise SkillCatalogError(f"{path} didn't match what the source listed")
        return data

    def remove(self, repo: str) -> None:
        sources = self.sources(changing=True)
        kept = [s for s in sources if s["repo"] != repo]
        if len(kept) == len(sources):
            raise SkillCatalogError(f"{repo!r} isn't a source")
        self._save(kept)

    def _pinned(self, source: dict[str, Any]) -> dict[str, Any]:
        if "unsupported" in source:
            return source
        # An old index counted recursive files. Rebuild at its original revision only.
        try:
            refreshed = self._read(source["repo"], source["commit"])
            if refreshed["commit"] == source["commit"]:
                return {**refreshed, "ref": source.get("ref")}
        except (ValueError, LookupError, TypeError, AttributeError) as exc:
            raise SkillCatalogError("Unable to read the pinned index") from exc
        raise SkillCatalogError("The source no longer matches the pinned commit")

    def discover(self) -> list[dict[str, Any]]:
        original = self.sources()
        result = []
        cache = []
        for source in original:
            try:
                current = self._pinned(source)
                cache.append(current)
            except SkillCatalogError:
                # Show an unavailable source without advertising stale counts or
                # losing its pin. The next visit can retry when back online.
                cache.append(source)
                unavailable = {"name": source["repo"], "reason": "unverified", "requirements": []}
                current = {**source, "plugins": [], "unsupported": [unavailable]}
            result.append(current)
        if cache != original and self.sources(changing=True) == original:
            self._save(cache)
        return result

    def plugin(
        self, plugin_id: str, expected_commit: str | None = None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """A source's plugin by its id, `gh:<owner>:<repo>:<name>`."""
        parts = plugin_id.split(":", 3)
        if len(parts) == 4 and parts[0] == "gh":
            repo = f"{parts[1]}/{parts[2]}"
            for source in self.sources():
                if source["repo"] == repo:
                    if expected_commit is not None and source["commit"] != expected_commit:
                        raise SkillCatalogError("Source changed since preview. Refresh Discover.")
                    source = self._pinned(source)
                    found = next((p for p in source["plugins"] if p["name"] == parts[3]), None)
                    if found is not None:
                        return source, found
        raise SkillCatalogError(f"{plugin_id!r} isn't in Discover")

    def file(self, plugin_id: str, path: str, expected_commit: str | None = None) -> bytes:
        source, plugin = self.plugin(plugin_id, expected_commit)
        entry = next((f for f in plugin["files"] if f["path"] == path), None)
        if entry is None:
            raise SkillCatalogError(f"No such file: {path!r}")
        return self._checked(source, plugin, entry)

    def _checked(
        self, source: dict[str, Any], plugin: dict[str, Any], entry: dict[str, Any]
    ) -> bytes:
        prefix = f"{plugin['path']}/" if plugin["path"] else ""
        return self._verified(
            source["repo"], source["commit"], entry.get("src", prefix + entry["path"]), entry["sha"]
        )

    def describe(self, plugin_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Resolve frontmatter names on demand. One marketplace may contain hundreds
        of skills, and their directory names need not match the names they register."""
        source, plugin = self.plugin(plugin_id)
        files = {f["path"]: f for f in plugin["files"]}

        def detail(path: str) -> dict[str, str]:
            data = self._checked(source, plugin, files[path])
            try:
                name, description, _ = parse_skill_frontmatter(data.decode("utf-8"))
            except Exception as exc:
                raise SkillCatalogError(f"Invalid SKILL.md at {path}") from exc
            return {"name": name, "description": description}

        paths = plugin["skill_paths"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            details = list(pool.map(detail, paths))

        def read_json(relative: str) -> Any:
            path = str(PurePosixPath(relative))
            file = files.get(path)
            if not path.endswith(".json") or not file or file["size"] > 500_000:
                return {}
            data = self._checked(source, plugin, file)
            try:
                return json.loads(data)
            except ValueError:
                return {}

        def documents(relative: str) -> list[tuple[str, str]]:
            # Only file names are needed for a preview. Fetch no command or agent bodies.
            folder = PurePosixPath(relative)
            return [
                (p.stem, "")
                for p in map(PurePosixPath, files)
                if p.suffix == ".md" and p.is_relative_to(folder)
            ]

        manifest: dict[str, Any] = next((read_json(m) for m in _MANIFEST_PATHS if m in files), {})
        rows = component_rows(manifest, read_json, documents)
        rows.extend({"kind": "skill", **d} for d in details)
        return source, {
            **plugin,
            "skills": [d["name"] for d in details],
            "skill_details": details,
            "components": [
                {"kind": r["kind"], "name": r["name"], "description": ""}
                for r in rows
                if re.fullmatch(r"[\w .-]{1,100}", r["name"])
            ],
        }

    def install(
        self, skills_dir: Path, plugin_id: str, expected_commit: str | None = None
    ) -> list[str]:
        """Downloads the selected files into `<skills_dir>/<name>`; returns its skills' names."""
        source, plugin = self.plugin(plugin_id, expected_commit)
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
            expected = plugin["skill_paths"]
            _apply_marketplace_roots(staging, plugin)
            if is_plugin_dir(staging):
                loaded = _plugin_skills(staging)
                names = [s.name for s in loaded]
                actual = {(s.dir / "SKILL.md").relative_to(staging).as_posix() for s in loaded}
            elif (staging / "SKILL.md").is_file():
                try:
                    name, _, _ = parse_skill_frontmatter(
                        (staging / "SKILL.md").read_text(encoding="utf-8")
                    )
                except Exception as exc:
                    raise SkillCatalogError("Invalid SKILL.md") from exc
                names, actual = [name], {"SKILL.md"}
            else:
                names, actual = [], set()
            if set(expected) != actual:
                raise SkillCatalogError("The plugin's skills did not match its listing")
            if not names and not components(staging, plugin_manifest(staging) or {}):
                raise SkillCatalogError("The plugin has no supported components")
            (staging / SOURCE_MARKER).write_text(
                json.dumps(
                    {
                        "repo": source["repo"],
                        "commit": source["commit"],
                        "plugin": plugin["name"],
                        "license": plugin.get("license", ""),
                    }
                ),
                encoding="utf-8",
            )
            staging.rename(target)
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
        return names
