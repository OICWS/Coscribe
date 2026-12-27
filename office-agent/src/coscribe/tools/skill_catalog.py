"""Skills a user can add from Settings > Skills > Discover, and which skills
are switched on.

Discover lists Apache-2.0 skills from github.com/anthropics/skills and
github.com/anthropics/knowledge-work-plugins, each pinned to one commit in
`skill_catalog.json` (regenerate with scripts/build_skill_catalog.py). Nothing
is bundled: Add downloads a skill's files at its commit into the user's skills
directory and checks each against the catalog's SHA-256, so a changed or
truncated download never lands.

On/off is one global setting per skill, stored in `<state_dir>/skills.json`
as the set of switched-off names plus the set of default-off skills the user
switched on; every other skill is offered to the model in every conversation.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from ..state_files import read_state, write_state
from ._plugin_components import components
from .skills import (
    _BUILTIN_SKILLS_DIR,
    SkillInfo,
    _preferred_skills,
    is_plugin_dir,
    load_builtin_skills,
    load_skills,
    plugin_manifest,
    save_uploaded_plugin,
    slugify_skill_name,
)

CATALOG_PATH = Path(__file__).resolve().parent.parent / "skill_catalog.json"
# Written into a Discover skill's folder on install, so the folder is known
# to have come from the catalog (it can be removed and added back).
SOURCE_MARKER = ".coscribe-source.json"
_STATE_FILE = "skills.json"
# Built-in skills that stay off until the user switches them on in Settings.
DEFAULT_OFF_SKILLS = frozenset({"markdown"})
_RAW_URL = "https://raw.githubusercontent.com/{repo}/{commit}/{src}"
_APP_COMMANDS = frozenset(
    "compact clear doctor fork init create-skill plan accept-edits auto bypass stop "
    "saveworkflow".split()
)

SkillSource = Literal["builtin", "anthropic", "github", "custom"]


class SkillCatalogError(ValueError):
    """Something the user should see: unknown name, already added, a failed
    or mismatched download."""


def load_catalog() -> dict[str, Any]:
    catalog: dict[str, Any] = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return catalog


def skill_source(skill: SkillInfo, builtin_names: set[str]) -> SkillSource:
    if skill.name in builtin_names:
        return "builtin"
    try:
        marker = json.loads(
            ((skill.plugin_dir or skill.dir) / SOURCE_MARKER).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return "custom"
    # A plugin added from a source the person added carries the plugin's name; Discover's
    # own catalog marks each skill.
    if not isinstance(marker, dict) or "repo" not in marker:
        return "custom"
    return "github" if "plugin" in marker else "anthropic"


def _read_state(state_dir: Path, *, changing: bool = False) -> dict[str, set[str]]:
    data = read_state(state_dir / _STATE_FILE, dict, changing=changing)
    return {key: {str(name) for name in data.get(key, [])} for key in ("disabled", "enabled")}


def disabled_skill_names(state_dir: Path) -> set[str]:
    state = _read_state(state_dir)
    return state["disabled"] | (DEFAULT_OFF_SKILLS - state["enabled"])


def set_skill_enabled(state_dir: Path, name: str, enabled: bool) -> None:
    state = _read_state(state_dir, changing=True)
    state["disabled"].discard(name)
    state["enabled"].discard(name)
    if name in DEFAULT_OFF_SKILLS:
        if enabled:
            state["enabled"].add(name)
    elif not enabled:
        state["disabled"].add(name)
    saved = {key: sorted(names) for key, names in state.items() if names}
    write_state(state_dir / _STATE_FILE, saved, indent=1)


class SkillInventory:
    """One scan shared by Settings, slash commands and the existing skill tools."""

    def __init__(self, skills_dir: Path, state_dir: Path | None, *, create: bool = True):
        self.root = Path(skills_dir)
        self.state = state_dir / "skill-sources.json" if state_dir is not None else None
        self.bundled = load_builtin_skills()
        self.candidates = self.bundled + load_skills(
            self.root, create_if_missing=create, include_conflicts=True
        )
        self.groups: dict[str, list[SkillInfo]] = {}
        choices = read_state(self.state, dict) if self.state else {}
        self.selected = _preferred_skills(self.candidates)
        for skill in self.candidates:
            self.groups.setdefault(skill.name, []).append(skill)
            if choices.get(skill.name) == self.key(skill.dir):
                self.selected[skill.name] = skill

    marker = SOURCE_MARKER

    def upload(self, filename: str, content: bytes) -> SkillInfo | Path:
        uploaded = save_uploaded_plugin(self.root, filename, content)
        folder = uploaded if isinstance(uploaded, Path) else (uploaded.plugin_dir or uploaded.dir)
        (folder / SOURCE_MARKER).write_text('{"upload":true}', encoding="utf-8")
        return uploaded

    def commands(self, enabled: set[str]) -> dict[str, SkillInfo]:
        """Keep existing slash commands usable when plugins share a directory slug."""
        skills = [s for name, s in self.selected.items() if name in enabled]
        slugs = {s.slug for s in skills}
        commands: dict[str, SkillInfo] = {}
        for skill in skills:
            slug = skill.slug
            if slug in commands or slug in _APP_COMMANDS:
                # An alias must not take a later skill's ordinary command.
                stem = f"{slugify_skill_name(skill.plugin or skill.name)}-{slug}"
                slug = stem
                number = 2
                while slug in commands or slug in slugs or slug in _APP_COMMANDS:
                    slug = f"{stem}-{number}"
                    number += 1
            commands[slug] = skill
        return commands

    def key(self, folder: Path) -> str:
        if folder.is_relative_to(_BUILTIN_SKILLS_DIR):
            return "builtin/" + folder.relative_to(_BUILTIN_SKILLS_DIR).as_posix()
        return "user/" + folder.relative_to(self.root).as_posix()

    def select(self, name: str, source_id: str) -> None:
        if not self.state or not any(
            self.key(s.dir) == source_id for s in self.groups.get(name, [])
        ):
            raise SkillCatalogError("Unknown skill source")
        choices = read_state(self.state, dict, changing=True)
        choices[name] = source_id
        write_state(self.state, choices, indent=1)

    def keep_choices(self, previous: SkillInventory) -> None:
        # Directory order can put a new download ahead of the copy already in use.
        for name, group in self.groups.items():
            if (
                len(group) > 1
                and (old := previous.selected.get(name))
                and self.selected[name].dir != old.dir
            ):
                self.select(name, self.key(old.dir))
                self.selected[name] = old

    def folders(self) -> list[Path]:
        folders = dict.fromkeys(s.plugin_dir for s in self.bundled if s.plugin_dir)
        if self.root.is_dir():
            for folder in sorted(self.root.iterdir()):
                if (
                    not folder.name.startswith(".")
                    and folder.is_dir()
                    and not folder.is_symlink()
                    and is_plugin_dir(folder)
                ):
                    folders[folder] = None
        return list(folders)

    def folder(self, name: str, plugin: bool, source_id: str | None) -> Path | None:
        if plugin:
            matches = [
                p
                for p in self.folders()
                if (not source_id or self.key(p) == source_id)
                and str((plugin_manifest(p) or {}).get("name") or p.name) == name
            ]
        elif source_id:
            matches = [s.dir for s in self.groups.get(name, []) if self.key(s.dir) == source_id]
        else:
            skill = self.selected.get(name)
            return skill.dir if skill else None
        return matches[0] if len(matches) == 1 else None

    def provenance(self, folder: Path) -> dict[str, Any]:
        if folder.is_relative_to(_BUILTIN_SKILLS_DIR):
            return {"origin": "builtin", "source": "builtin"}
        marker = _marker(folder)
        repo = marker.get("repo")
        if isinstance(repo, str) and "plugin" in marker:
            return {
                "origin": "custom",
                "source": "github",
                "source_repo": repo,
                "commit": marker.get("commit"),
                "license": marker.get("license", ""),
            }
        if _catalog_copy(folder, marker):
            return {
                "origin": "official",
                "source": "anthropic",
                "source_repo": repo,
                "commit": marker.get("commit"),
            }
        return {"origin": "custom" if marker.get("upload") else "local", "source": "custom"}

    def installed(self) -> dict[str, dict[str, Any]]:
        entries = {}
        for folder in self.root.iterdir():
            if folder.name.startswith(".") or not folder.is_dir():
                continue
            marker = _marker(folder)
            repo = marker.get("repo")
            if isinstance(repo, str) and marker.get("plugin"):
                entries[f"gh:{repo.replace('/', ':')}:{marker['plugin']}"] = marker
            elif _catalog_copy(folder, marker):
                entries[marker["name"]] = marker
        return entries

    def packages(self) -> dict[Path, dict[str, Any]]:
        result: dict[Path, dict[str, Any]] = {}
        for folder in self.folders():
            manifest = plugin_manifest(folder) or {}
            skills = [s for s in self.candidates if s.plugin_dir == folder]
            parts = components(folder, manifest)
            parts.extend(
                {"kind": "skill", "name": s.name, "description": s.description} for s in skills
            )
            if not parts:
                continue
            author = manifest.get("author")
            result[folder] = {
                "name": str(manifest.get("name") or folder.name),
                "description": str(manifest.get("description") or ""),
                "version": str(manifest.get("version") or ""),
                "author": str((author.get("name") if isinstance(author, dict) else author) or ""),
                "license": str(manifest.get("license") or ""),
                "tools": [],
                "unused": [],
                **((skills[0].plugin_info() or {}) if skills else {}),
                "source_id": self.key(folder),
                "components": parts,
                "updated": datetime.fromtimestamp(folder.stat().st_mtime, UTC).isoformat(),
                **self.provenance(folder),
            }
        return result


def _catalog_copy(folder: Path, marker: dict[str, Any]) -> bool:
    name = marker.get("name")
    return bool(
        isinstance(name, str) and marker.get("repo") and folder.name in (name, f"{name}-catalog")
    )


def _marker(folder: Path) -> dict[str, Any]:
    try:
        data = json.loads((folder / SOURCE_MARKER).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def all_skills(
    skills_dir: Path, state_dir: Path | None = None, *, create: bool = True
) -> list[SkillInfo]:
    return list(SkillInventory(skills_dir, state_dir, create=create).selected.values())


def enabled_skill_names(skills_dir: Path, state_dir: Path) -> set[str]:
    disabled = disabled_skill_names(state_dir)
    return {skill.name for skill in all_skills(skills_dir, state_dir) if skill.name not in disabled}


def remove_skill(
    skills_dir: Path,
    state_dir: Path,
    name: str,
    *,
    plugin: bool = False,
    source_id: str | None = None,
) -> list[str]:
    inventory = SkillInventory(skills_dir, state_dir)
    folder = inventory.folder(name, plugin, source_id)
    if folder is None or folder.parent != Path(skills_dir) or folder.is_symlink():
        raise SkillCatalogError(f"{name!r} is part of the plugin or not a removable folder")
    skills = [s for s in inventory.candidates if (s.plugin_dir if plugin else s.dir) == folder]
    if not plugin and any(s.plugin_dir is not None for s in skills):
        raise SkillCatalogError(f"{name!r} is part of the plugin")
    if not folder.resolve().is_relative_to(Path(skills_dir).resolve()):
        raise SkillCatalogError(f"{name!r} is outside the skills directory")
    # A replacement must remember Off. Removing the active copy must never
    # silently activate a different package with the same skill name.
    for skill in skills:
        if inventory.selected[skill.name].dir == skill.dir and any(
            (s.plugin_dir or s.dir) != folder for s in inventory.groups[skill.name]
        ):
            set_skill_enabled(state_dir, skill.name, False)
    shutil.rmtree(folder)
    return [skill.name for skill in skills]


def _download(url: str) -> bytes:
    import httpx

    # trust_env picks up HTTPS_PROXY, same as coscribe's other downloads.
    with httpx.Client(timeout=60, follow_redirects=True, trust_env=True) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.content


def install_catalog_skill(
    skills_dir: Path, name: str, *, fetch: Callable[[str], bytes] | None = None
) -> Path:
    fetch = fetch or _download
    catalog = load_catalog()
    entry = next((s for s in catalog["skills"] if s["name"] == name), None)
    if entry is None:
        raise SkillCatalogError(f"{name!r} isn't in Discover")
    root = Path(skills_dir)
    root.mkdir(parents=True, exist_ok=True)
    target = root / name
    alternate = root / f"{name}-catalog"
    for folder in (target, alternate):
        marker = _marker(folder)
        if marker.get("name") == name and _catalog_copy(folder, marker):
            raise SkillCatalogError(f"A skill named {name!r} is already added")
    if target.exists():
        target = alternate
        if target.exists():
            raise SkillCatalogError(f"The catalog folder for {name!r} is occupied")

    # Downloaded into a sibling temp folder and moved into place whole, so a
    # failure part-way never leaves a half-written skill that would load.
    staging = Path(tempfile.mkdtemp(prefix=f".{name}-", dir=root))
    try:
        # An entry names its own repository, commit and folder; one that
        # doesn't is in the catalog's default repository under skills/<name>.
        repo = entry.get("repo", catalog["repo"])
        commit = entry.get("commit", catalog["commit"])
        folder = entry.get("path", f"skills/{name}")
        for file in entry["files"]:
            # `src` is where a file lives when that isn't inside the skill's
            # folder (a plugin's license file).
            url = _RAW_URL.format(
                repo=repo, commit=commit, src=file.get("src", f"{folder}/{file['path']}")
            )
            try:
                data = fetch(url)
            except Exception as exc:  # noqa: BLE001 -- any network failure is the user's to see
                raise SkillCatalogError(f"Couldn't download {file['path']}: {exc}") from exc
            if hashlib.sha256(data).hexdigest() != file["sha256"]:
                raise SkillCatalogError(f"{file['path']} didn't match the expected contents")
            dest = (staging / file["path"]).resolve()
            if not dest.is_relative_to(staging.resolve()):
                raise SkillCatalogError(f"Unsafe path in catalog: {file['path']}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        (staging / SOURCE_MARKER).write_text(
            json.dumps({"repo": repo, "commit": commit, "name": name}),
            encoding="utf-8",
        )
        staging.rename(target)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    return target


def get_plugin(plugin_id: str) -> dict[str, Any]:
    plugin = next((p for p in load_catalog()["plugins"] if p["id"] == plugin_id), None)
    if plugin is None:
        raise SkillCatalogError(f"{plugin_id!r} isn't in Discover")
    plugin_dict: dict[str, Any] = plugin
    return plugin_dict


def install_plugin(
    skills_dir: Path, plugin_id: str, *, fetch: Callable[[str], bytes] | None = None
) -> list[str]:
    """Adds every skill of a plugin that isn't there yet. All or nothing: if
    one download fails, the skills this call already added are removed again,
    so Add can simply be pressed once more."""
    plugin = get_plugin(plugin_id)
    added: dict[str, Path] = {}
    try:
        for name in plugin["skills"]:
            try:
                added[name] = install_catalog_skill(skills_dir, name, fetch=fetch)
            except SkillCatalogError as exc:
                if "already added" in str(exc):
                    continue
                raise
    except SkillCatalogError:
        for folder in added.values():
            shutil.rmtree(folder, ignore_errors=True)
        raise
    return list(added)


_preview_cache: dict[tuple[str, str], bytes] = {}


def plugin_file(plugin_id: str, path: str, *, fetch: Callable[[str], bytes] | None = None) -> bytes:
    """One file of a plugin as pinned in the catalog, for previewing before
    anything is added. Only paths the catalog lists can be asked for, and the
    download is checked against the catalog's SHA-256 like an install is."""
    plugin = get_plugin(plugin_id)
    file = next((f for f in plugin["files"] if f["path"] == path), None)
    if file is None:
        raise SkillCatalogError(f"No such file: {path!r}")
    key = (plugin["commit"], f"{plugin['path']}/{path}")
    cached = _preview_cache.get(key)
    if cached is not None:
        return cached
    url = _RAW_URL.format(repo=plugin["repo"], commit=plugin["commit"], src=key[1])
    try:
        data = (fetch or _download)(url)
    except Exception as exc:  # noqa: BLE001 -- any network failure is the user's to see
        raise SkillCatalogError(f"Couldn't download {path}: {exc}") from exc
    if hashlib.sha256(data).hexdigest() != file["sha256"]:
        raise SkillCatalogError(f"{path} didn't match the expected contents")
    _preview_cache[key] = data
    return data
