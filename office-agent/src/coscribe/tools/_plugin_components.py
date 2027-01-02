"""Metadata for Settings. Never import or execute files from a plugin."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

PORTABLE = "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json"
_MARKERS = (".mcp.json", "mcp.json", ".app.json", ".connectors.json", "connectors.json")
_MANIFEST_PATHS = ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json")


def manifest_at(
    exists: Callable[[str], bool], read: Callable[[str], bytes]
) -> tuple[str | None, dict[str, Any]]:
    for path in _MANIFEST_PATHS:
        if exists(path):
            data = json.loads(read(path))
            return path, data if isinstance(data, dict) else {}
    return None, {}


def portable(path: str | None, manifest: dict[str, Any]) -> bool:
    return path == "plugin.json" and manifest.get("$schema") == PORTABLE


def has_components(folder: Path) -> bool:
    return any((folder / p).is_file() for p in _MARKERS)


def _metadata(data: bytes) -> dict[str, Any]:
    text = data.decode("utf-8")
    if not text.startswith("---"):
        return {}
    raw = yaml.safe_load(text.split("---", 2)[1])
    return raw if isinstance(raw, dict) else {}


def component_rows(
    files: Iterable[str],
    manifest: dict[str, Any],
    read: Callable[[str], bytes],
    *,
    fixed: bool,
    preview: bool = False,
) -> list[dict[str, Any]]:
    paths = set(files)
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    def add(kind: str, name: str, path: str, item: Any = None) -> None:
        if not name or (kind, name, path) in seen:
            return
        seen.add((kind, name, path))
        item = item if isinstance(item, dict) else {}
        row: dict[str, Any] = {
            "kind": kind,
            "name": name,
            "path": path,
            "description": str(item.get("description") or ""),
        }
        if kind == "agent" and isinstance(item.get("model"), str):
            row["model"] = item["model"]
        if kind in {"mcp", "connector"} and not preview:
            # Matched in Settings only. No credentials, environment values or headers.
            url = item.get("url") or item.get("server_url")
            if isinstance(url, str) and url.startswith(("https://", "http://")):
                row["endpoint"] = url
            elif isinstance(item.get("command"), str):
                row.update(command=item["command"], args=item.get("args", []))
        rows.append(row)

    manifest_path = next((path for path in _MANIFEST_PATHS if path in paths), "")
    _services(paths, manifest, manifest_path, add, read, fixed)
    if "hooks.json" in paths or (
        not fixed and (manifest.get("hooks") or any(p.startswith("hooks/") for p in paths))
    ):
        add("hook", "hooks", "")
    if not fixed:
        _documents(paths, manifest, manifest_path, add, None if preview else read)
    return rows


def _documents(
    paths: set[str],
    manifest: dict[str, Any],
    manifest_path: str,
    add: Callable[..., None],
    read: Callable[[str], bytes] | None,
) -> None:
    for kind in ("agent", "command"):
        key = kind + "s"
        declared = manifest.get(key) or []
        roots = [key, *(declared if isinstance(declared, list) else [declared])]
        for part in roots:
            if isinstance(part, dict):
                add(kind, str(part.get("name") or key), manifest_path, part)
                continue
            if not isinstance(part, str):
                continue
            root = part.removeprefix("./")
            for path in sorted(paths):
                if not path.endswith(".md") or not (path == root or path.startswith(root + "/")):
                    continue
                try:
                    meta = {} if read is None else _metadata(read(path))
                except (OSError, ValueError, yaml.YAMLError):
                    meta = {}
                add(kind, str(meta.get("name") or PurePosixPath(path).stem), path, meta)


def components(folder: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    def read(path: str) -> bytes:
        file = folder / path
        if not file.resolve().is_relative_to(folder.resolve()) or file.stat().st_size > 500_000:
            return b""
        return file.read_bytes()

    paths = [
        p.relative_to(folder).as_posix()
        for p in folder.rglob("*")
        if p.is_file() and not p.is_symlink()
    ]
    return component_rows(
        paths,
        manifest,
        read,
        fixed=portable("plugin.json" if "plugin.json" in paths else None, manifest),
    )


def usable(rows: list[dict[str, Any]]) -> bool:
    return any(item["kind"] in ("mcp", "connector") for item in rows)


def _services(
    paths: set[str],
    manifest: dict[str, Any],
    manifest_path: str,
    add: Callable[..., None],
    read: Callable[[str], bytes],
    fixed: bool,
) -> None:
    def entries(key: str, value: Any, path: str) -> None:
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    add("connector", str(item.get("name") or item.get("id") or ""), path, item)
                elif isinstance(item, str):
                    add("connector", item, path)
        elif isinstance(value, dict):
            for name, config in value.items():
                local = key == "mcpServers" and isinstance(config, dict) and "command" in config
                add("mcp" if local else "connector", name, path, config)

    for key, defaults in (
        ("mcpServers", (".mcp.json", "mcp.json")),
        ("connectors", ("connectors.json", ".connectors.json")),
        ("apps", (".app.json",)),
    ):
        declared = None if fixed else manifest.get(key)
        entries(key, declared, manifest_path)
        candidates = [
            *defaults,
            *([declared.removeprefix("./")] if isinstance(declared, str) else []),
        ]
        for path in candidates:
            if path not in paths or (fixed and path != "mcp.json"):
                continue
            try:
                data = json.loads(read(path))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                # An optional declaration can be malformed. A failed download
                # or blob check must still invalidate the entire preview.
                continue
            if isinstance(data, dict):
                entries(key, data.get(key, {} if fixed else data), path)


def _workspace_manifest(
    entry: Path, paths: set[Path], read: Callable[[Path], bytes]
) -> tuple[str | None, dict[str, Any]]:
    return manifest_at(lambda name: entry / name in paths, lambda name: read(entry / name))


def workspace_members(
    root: Path,
    files: dict[Path, Path],
    roots: dict[Path, Path],
    read: Callable[[Path], bytes],
    select: Callable[..., list[PurePosixPath]],
) -> Iterable[tuple[Path, str | None, list[PurePosixPath]]]:
    """Apply the existing plugin selection rules to a verified file list only."""
    groups: dict[Path, set[Path]] = {}
    for path in files:
        parts = path.relative_to(root).parts
        if len(parts) > 1 and not parts[0].startswith("."):
            groups.setdefault(root / parts[0], set()).add(path)
    for entry in sorted(groups):
        if entry not in roots:
            continue
        paths = groups[entry]
        try:
            marker = entry / ".coscribe-skills.json"
            selection = json.loads(read(marker)).get("skill_paths") if marker in paths else None
            manifest_path, manifest = _workspace_manifest(entry, paths, read)
            if not isinstance(selection, list):
                selection = None
            if not manifest_path and selection is None and entry / "SKILL.md" in paths:
                yield entry, None, [PurePosixPath()]
                continue
            boundary = roots[entry]
            tree = {
                PurePosixPath(p.parent.relative_to(entry))
                for p in paths
                if p.name == "SKILL.md" and files[p].is_relative_to(boundary)
            }
            selected = select(tree, manifest, manifest_path, selection)
            yield entry, str(manifest.get("name") or entry.name), selected
        except (OSError, RuntimeError, ValueError, AttributeError):
            continue
