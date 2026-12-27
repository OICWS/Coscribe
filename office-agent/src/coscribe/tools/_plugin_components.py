"""Read-only inventory. Only display metadata crosses from a declaration into Settings."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import yaml

_MARKERS = (
    ".mcp.json",
    "mcp.json",
    ".app.json",
    "hooks.json",
    ".connectors.json",
    "connectors.json",
)
_PARTS = ("hooks", "agents", "commands", "connectors")


def component_path(path: str) -> bool:
    return path in _MARKERS or path.startswith(tuple(part + "/" for part in _PARTS))


def has_components(folder: Path) -> bool:
    return any((folder / p).is_file() for p in _MARKERS) or any(
        (folder / p).is_dir() for p in _PARTS
    )


def _text(root: Path, path: Path) -> str:
    try:
        if (
            path.resolve().is_relative_to(root.resolve())
            and path.is_file()
            and path.stat().st_size < 500_000
        ):
            return path.read_text(encoding="utf-8")
    except (OSError, ValueError, RuntimeError):
        pass
    return ""


def _json(root: Path, path: str) -> Any:
    try:
        return json.loads(_text(root, root / path))
    except ValueError:
        return {}


def components(folder: Path, manifest: dict[str, Any]) -> list[dict[str, str]]:
    def documents(part: str) -> Iterable[tuple[str, Any]]:
        path = folder / part
        if "\x00" in part or not path.resolve().is_relative_to(folder.resolve()):
            return
        for file in sorted(path.rglob("*.md")) if path.is_dir() else [path]:
            text = _text(folder, file)
            if not text:
                continue
            try:
                data = yaml.safe_load(text.split("---", 2)[1]) if text.startswith("---") else {}
            except yaml.YAMLError:
                data = {}
            meta = data if isinstance(data, dict) else {}
            yield str(meta.get("name") or file.stem), meta.get("description")

    return component_rows(manifest, lambda path: _json(folder, path), documents)


def _entries(add: Callable[..., None], kind: str, value: Any) -> None:
    if isinstance(value, dict):
        for name, item in value.items():
            if (
                kind == "mcp"
                and isinstance(item, dict)
                and (item.get("url") or item.get("type") in ("http", "sse"))
            ):
                add("connector", name)
            else:
                add(kind, name)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                add(kind, Path(item).stem)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                add(kind, item["name"], item.get("description"))


def component_rows(
    manifest: dict[str, Any],
    read_json: Callable[[str], Any],
    documents: Callable[[str], Iterable[tuple[str, Any]]],
) -> list[dict[str, str]]:
    rows: dict[tuple[str, str], dict[str, str]] = {}

    def add(kind: str, name: str, description: Any = "") -> None:
        if name:
            rows[kind, name] = {
                "kind": kind,
                "name": name,
                "description": description if isinstance(description, str) else "",
            }

    for key, kind, paths in (
        ("mcpServers", "mcp", (".mcp.json", "mcp.json")),
        ("connectors", "connector", (".connectors.json", "connectors.json")),
        ("apps", "connector", (".app.json",)),
        ("hooks", "hook", ("hooks/hooks.json", "hooks.json")),
    ):
        declared = manifest.get(key)
        _entries(add, kind, declared)
        for relative in (*paths, *([declared] if isinstance(declared, str) else [])):
            value = read_json(relative)
            _entries(add, kind, value.get(key, value) if isinstance(value, dict) else value)
    for key, kind in (("agents", "agent"), ("commands", "command"), ("connectors", "connector")):
        declared = manifest.get(key)
        if isinstance(declared, dict):
            _entries(add, kind, declared)
        items = declared if isinstance(declared, list) else [declared or key]
        for part in items:
            if isinstance(part, dict):
                _entries(add, kind, [part])
                continue
            if not isinstance(part, str):
                continue
            for name, description in documents(part):
                add(kind, name, description)
    return list(rows.values())
