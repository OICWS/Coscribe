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
    identify_skills,
    is_plugin_dir,
    load_builtin_skills,
    load_skills,
    plugin_manifest,
    skill_lookup,
)

CATALOG_PATH = Path(__file__).resolve().parent.parent / "skill_catalog.json"
# Written into a Discover skill's folder on install, so the folder is known
# to have come from the catalog (it can be removed and added back).
SOURCE_MARKER = ".coscribe-source.json"
_STATE_FILE = "skills.json"
# Built-in skills that stay off until the user switches them on in Settings.
DEFAULT_OFF_SKILLS = frozenset({"markdown"})
_RAW_URL = "https://raw.githubusercontent.com/{repo}/{commit}/{src}"

SkillSource = Literal["builtin", "anthropic", "github", "custom"]


class SkillCatalogError(ValueError):
    """Something the user should see: unknown name, already added, a failed
    or mismatched download."""


def load_catalog() -> dict[str, Any]:
    catalog: dict[str, Any] = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return catalog


def _marker(folder: Path) -> dict[str, Any]:
    try:
        data = json.loads((folder / SOURCE_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def skill_source(skill: SkillInfo, builtin_names: set[str]) -> SkillSource:
    # The old name set is only a fallback for callers without a real folder.
    if skill.builtin or (not skill.dir.exists() and skill.name in builtin_names):
        return "builtin"
    marker = _marker(skill.plugin_dir or skill.dir)
    if not marker.get("repo"):
        return "custom"
    return "github" if "plugin" in marker else "anthropic"


class SkillInventory(list[SkillInfo]):
    """Read-only Settings view of the existing loader, including packages with no skills."""

    def __init__(self, root: Path, *, create: bool = True, state_dir: Path | None = None) -> None:
        self.root = root
        local = load_skills(root, create_if_missing=create)
        skills = identify_skills(load_builtin_skills() + local)
        if state_dir is not None:
            state = _read_state(state_dir)
            skills = [s for s in skills if _enabled(s, state)]
        super().__init__(skills)

    def lookup(self, *, commands: bool = False) -> dict[str, SkillInfo]:
        return skill_lookup(self, commands=commands)

    def key(self, folder: Path) -> str:
        if folder.is_relative_to(_BUILTIN_SKILLS_DIR):
            return "builtin/" + folder.relative_to(_BUILTIN_SKILLS_DIR).as_posix()
        package = self.root / folder.relative_to(self.root).parts[0]
        marker = _marker(package)
        return "/".join(
            (
                "user",
                str(marker.get("repo") or ""),
                str(marker.get("commit") or ""),
                folder.relative_to(self.root).as_posix(),
            )
        )

    def folders(self) -> list[Path]:
        return [
            f
            for root in (_BUILTIN_SKILLS_DIR, self.root)
            for f in sorted(root.iterdir())
            if not f.name.startswith(".") and f.is_dir() and not f.is_symlink() and is_plugin_dir(f)
        ]

    def folder(self, name: str, plugin: bool, source_id: str | None) -> Path | None:
        if plugin:
            matches = [
                f
                for f in self.folders()
                if (plugin_manifest(f) or {}).get("name", f.name) == name
                and (source_id is None or self.key(f) == source_id)
            ]
            return matches[0] if len(matches) == 1 else None
        skill = self.lookup().get(name)
        if skill and (source_id is None or self.key(skill.dir) == source_id):
            return skill.dir
        return None

    def provenance(self, folder: Path) -> dict[str, Any]:
        if folder.is_relative_to(_BUILTIN_SKILLS_DIR):
            return {"origin": "builtin", "source": "builtin"}
        marker = _marker(folder)
        repo = marker.get("repo")
        if isinstance(repo, str) and marker.get("plugin"):
            return {
                "origin": "custom",
                "source": "github",
                "source_repo": repo,
                "commit": marker.get("commit"),
            }
        if repo and marker.get("name") == folder.name:
            return {
                "origin": "official",
                "source": "anthropic",
                "source_repo": repo,
                "commit": marker.get("commit"),
            }
        return {"origin": "custom" if marker.get("upload") else "local", "source": "custom"}

    def packages(self) -> list[dict[str, Any]]:
        result = []
        for folder in self.folders():
            manifest = plugin_manifest(folder) or {}
            skills = [s for s in self if s.plugin_dir == folder]
            parts = components(folder, manifest)
            parts.extend(
                {
                    "kind": "skill",
                    "name": s.name,
                    "description": s.description,
                    "path": (s.dir / "SKILL.md").relative_to(folder).as_posix(),
                }
                for s in skills
            )
            if not parts:
                continue
            author = manifest.get("author")
            result.append(
                {
                    "name": str(manifest.get("name") or folder.name),
                    "description": str(manifest.get("description") or ""),
                    "version": str(manifest.get("version") or ""),
                    "author": str(
                        (author.get("name") if isinstance(author, dict) else author) or ""
                    ),
                    "license": str(manifest.get("license") or ""),
                    "tools": [],
                    "unused": [],
                    **((skills[0].plugin_info() or {}) if skills else {}),
                    "source_id": self.key(folder),
                    "components": parts,
                    "updated": datetime.fromtimestamp(folder.stat().st_mtime, UTC).isoformat(),
                    **self.provenance(folder),
                }
            )
        return result


def _read_state(state_dir: Path, *, changing: bool = False) -> dict[str, set[str]]:
    data = read_state(state_dir / _STATE_FILE, dict, changing=changing)
    return {key: {str(name) for name in data.get(key, [])} for key in ("disabled", "enabled")}


def disabled_skill_names(state_dir: Path) -> set[str]:
    state = _read_state(state_dir)
    return state["disabled"] | (DEFAULT_OFF_SKILLS - state["enabled"])


def set_skill_enabled(
    state_dir: Path, name: str, enabled: bool, *, legacy: str | None = None
) -> None:
    state = _read_state(state_dir, changing=True)
    state["disabled"].discard(name)
    state["enabled"].discard(name)
    if name in DEFAULT_OFF_SKILLS:
        if enabled:
            state["enabled"].add(name)
    elif (
        enabled
        and ":" in name
        and (
            (legacy or name.partition(":")[2]) in state["disabled"] or legacy in DEFAULT_OFF_SKILLS
        )
    ):
        state["enabled"].add(name)
    elif not enabled:
        state["disabled"].add(name)
    saved = {key: sorted(names) for key, names in state.items() if names}
    write_state(state_dir / _STATE_FILE, saved, indent=1)


def _enabled(skill: SkillInfo, state: dict[str, set[str]]) -> bool:
    if skill.identity in state["disabled"]:
        return False
    if skill.identity in state["enabled"]:
        return True
    if skill.name in state["disabled"]:
        return False
    return not (skill.builtin and skill.name in DEFAULT_OFF_SKILLS - state["enabled"])


def all_skills(
    skills_dir: Path, *, create: bool = True, state_dir: Path | None = None
) -> SkillInventory:
    """Return the same list as before. Pass state_dir to apply the user's switches."""
    return SkillInventory(skills_dir, create=create, state_dir=state_dir)


def enabled_skill_names(skills_dir: Path, state_dir: Path) -> set[str]:
    return {s.call_name for s in all_skills(skills_dir, state_dir=state_dir)}


def remove_skill(
    skills_dir: Path,
    state_dir: Path,
    name: str,
    *,
    plugin: bool = False,
    source_id: str | None = None,
) -> list[str]:
    """Deletes a user or Discover skill's folder, or with `plugin` the folder of the plugin
    called `name` with all its skills; returns the names of the skills removed. Built-in skills
    can only be switched off."""
    inventory = SkillInventory(skills_dir)
    folder = inventory.folder(name, plugin, source_id)
    if folder is None:
        raise SkillCatalogError(f"No such skill or plugin: {name!r}")
    if folder.is_relative_to(_BUILTIN_SKILLS_DIR):
        raise SkillCatalogError(f"{name!r} is built into Coscribe -- switch it off instead")
    skills = [s for s in inventory if (s.plugin_dir if plugin else s.dir) == folder]
    if not plugin and skills[0].plugin_dir is not None:
        raise SkillCatalogError(f"{name!r} is part of the plugin {skills[0].plugin!r}")
    if not folder.resolve().is_relative_to(Path(skills_dir).resolve()):
        raise SkillCatalogError(f"{name!r} is outside the skills directory")
    state = _read_state(state_dir, changing=True)
    shutil.rmtree(folder)
    for names in state.values():
        names.difference_update(s.identity for s in skills)
        names.difference_update(s.name for s in skills if not s.ambiguous)
    write_state(state_dir / _STATE_FILE, {k: sorted(v) for k, v in state.items() if v}, indent=1)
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
    if target.exists() or any(s.name == name and not s.plugin for s in all_skills(root)):
        raise SkillCatalogError(f"A skill named {name!r} is already added")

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
    added: list[str] = []
    try:
        for name in plugin["skills"]:
            if (Path(skills_dir) / name).exists():
                continue
            try:
                install_catalog_skill(skills_dir, name, fetch=fetch)
            except SkillCatalogError as exc:
                if "already added" in str(exc):
                    continue
                raise
            added.append(name)
    except SkillCatalogError:
        for name in added:
            shutil.rmtree(Path(skills_dir) / name, ignore_errors=True)
        raise
    return added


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
