"""Resolve MCP file arguments within the directory shared by the operator."""

import stat
from pathlib import Path, PureWindowsPath

from mcp.server.fastmcp.exceptions import ToolError

_MAX_FILE_BYTES = 64 * 1024 * 1024


def relative_path(path: str) -> Path:
    relative = Path(path)
    windows = PureWindowsPath(path)
    if (
        relative.anchor
        or windows.anchor
        or any(
            part == ".."
            or ":" in part
            or part.endswith((" ", "."))
            or PureWindowsPath(part).is_reserved()
            for part in windows.parts
        )
    ):
        raise ToolError("Use an ordinary relative path within the configured folder.")
    return relative


def local_entry(path: Path) -> bool:
    """A directory entry advertised or opened directly by the engine must belong here."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == getattr(
        stat, "IO_REPARSE_TAG_MOUNT_POINT", None
    ):
        return False
    return stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)


def scoped_path(root: Path, path: str) -> Path:
    relative = relative_path(path)
    try:
        resolved = (root / relative).resolve(strict=True)
        # Windows path comparison folds case even in case-sensitive directories. Require
        # the actual ancestor to identify the configured directory after alias expansion.
        ancestor = Path(*resolved.parts[: len(root.parts)])
        inside = resolved.is_relative_to(root) and ancestor.samefile(root) and local_entry(resolved)
    except (OSError, RuntimeError, ValueError):
        raise ToolError("The path is unavailable.") from None
    if not inside:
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


def scoped_output(root: Path, path: str, extension: str) -> Path:
    """Resolve the existing parent without following a link at the output name."""
    target = relative_path(path)
    if target.suffix.lower() != extension:
        raise ToolError(f"Choose an output ending in {extension}.")
    parent = scoped_path(root, str(target.parent))
    if not parent.is_dir():
        raise ToolError("Choose an existing output directory.")
    out = parent / target.name
    if out.is_symlink() or (out.exists() and (not out.is_file() or not local_entry(out))):
        raise ToolError("Choose a regular output file.")
    return out
