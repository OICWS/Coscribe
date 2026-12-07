"""Resolve MCP file arguments within the directory shared by the operator."""

from pathlib import Path

from mcp.server.fastmcp.exceptions import ToolError

_MAX_FILE_BYTES = 64 * 1024 * 1024


def scoped_path(root: Path, path: str) -> Path:
    relative = Path(path)
    if relative.anchor or ".." in relative.parts:
        raise ToolError("Use a path within the configured folder, relative to that folder.")
    try:
        resolved = (root / relative).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise ToolError("The path is unavailable.") from None
    if not resolved.is_relative_to(root):
        raise ToolError("The path must be inside the configured folder.")
    return resolved


def scoped_file(root: Path, path: str, extensions: frozenset[str]) -> Path:
    file = scoped_path(root, path)
    if file.suffix.lower() not in extensions or not file.is_file():
        raise ToolError("Choose an existing file of the requested format.")
    try:
        size = file.stat().st_size
    except OSError:
        raise ToolError("The file is unavailable.") from None
    if size > _MAX_FILE_BYTES:
        raise ToolError("The file exceeds the 64 MiB read limit.")
    return file
