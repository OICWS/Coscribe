"""Local filesystem tools, scoped to a single workspace root.

Plain-text file I/O. Word/PDF documents have their own toolkit
(tools/office/document_tools.py); everything else (browser automation, email, ...) is
meant to arrive through MCP servers or Skills the user configures. See
ARCHITECTURE.md.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import re
import shutil
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Optional

from ..runtime import SAVED_STEP, current_agent, get_tool_metadata, tool_metadata
from . import document_files
from ._edit_every_format import fold_office_editors
from ._file_locks import file_lock, locked_by_path
from ._known_fields import refuse_unknown_fields
from ._office_search import GrepRequest, grep
from ._output_truncation import cap_read_output
from ._read_every_format import PreviewHandles, fold_office_readers
from ._revisions import OFFICE_SUFFIXES, Revisions, bind_revisions, observations, save_with_undo
from ._send_user_file import build_send_user_file_tools
from ._what_changed import after_a_tool
from ._workspace import WorkspaceScope
from .document_files import OnMove, interrupted_doc_moves, move_document, publish_text

DEFAULT_IGNORES = {".git", "__pycache__", ".venv", "node_modules"}

# What Chinese-locale Excel ("CSV (逗号分隔)") and Notepad save text as.
# GB18030 is a superset of GBK/GB2312, so it reads all three.
LEGACY_TEXT_ENCODING = "gb18030"
# zip (OOXML), PDF, OLE (legacy .doc/.xls/.ppt)
_BINARY_MAGIC = (b"PK\x03\x04", b"%PDF", b"\xd0\xcf\x11\xe0")
_PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff")


def _glob_part(part: str) -> str:
    out, i = "", 0
    while i < len(part):
        char = part[i]
        close = part.find("]", i + 2) if char == "[" else -1
        if char == "*":
            out += "[^/]*"
        elif char == "?":
            out += "[^/]"
        elif close != -1:
            inner = part[i + 1 : close]
            out += "[" + ("^" + inner[1:] if inner.startswith("!") else inner) + "]"
            i = close
        else:
            out += re.escape(char)
        i += 1
    return out


def _glob_regex(pattern: str) -> re.Pattern[str]:
    """A glob as `Path.rglob` reads it, `**` standing for any number of folders, matched against
    a `/`-separated relative path (case-blind on Windows, as its file names are)."""
    parts = pattern.replace("\\", "/").split("/")
    regex = ""
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        if part == "**":
            regex += ".*" if last else "(?:[^/]+/)*"
        else:
            regex += _glob_part(part) + ("" if last else "/")
    return re.compile(regex, re.IGNORECASE if os.name == "nt" else 0)


def _decode_text(raw: bytes) -> tuple[str, str] | None:
    """(text, encoding) for UTF-8 or legacy Chinese text, None for binary.
    Newlines are normalized the way `Path.read_text` does, so a multi-line
    `old_text` matches a CRLF file.

    GB18030 accepts most byte pairs, so a binary file would "decode" into
    noise; a NUL byte (never in either encoding's text) or a known file
    signature rules that out."""
    for encoding in ("utf-8", LEGACY_TEXT_ENCODING):
        if encoding != "utf-8" and (b"\x00" in raw or raw.startswith(_BINARY_MAGIC)):
            return None
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        return text.replace("\r\n", "\n").replace("\r", "\n"), encoding
    return None


def _legacy_encoding_note(path: str) -> str:
    return (
        f"[{path} is not UTF-8; decoded as GB18030 (GBK). A script reading it needs "
        "encoding='gb18030'.]\n"
    )


def _line_diff_stat(old_text: str, new_text: str) -> tuple[int, int]:
    """Line-level (added, removed) counts between two text blobs, via
    SequenceMatcher opcodes -- not a full unified diff, just the two totals
    the transcript's own "+N -M" badge needs (see transcriptGrouping.ts's
    diffStatOf). A `replace` opcode counts as removing its old span and
    adding its new one, same as `git diff --stat`'s own line-counting
    convention (a changed line is one removed + one added, not a wash)."""
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    added = removed = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "replace":
            removed += i2 - i1
            added += j2 - j1
        elif tag == "delete":
            removed += i2 - i1
        elif tag == "insert":
            added += j2 - j1
    return added, removed


class FileToolkit:
    def __init__(
        self,
        root: str | Path,
        *,
        extra_readable: Sequence[str | Path] = (),
        extra_writable: Sequence[str | Path] = (),
        extra_deletable: Sequence[str | Path] = (),
        protected: Sequence[str | Path] = (),
        revisions: Revisions | None = None,
        on_move: OnMove | None = None,
    ) -> None:
        self._scope = WorkspaceScope(
            root,
            extra_readable=extra_readable,
            extra_writable=extra_writable,
            extra_deletable=extra_deletable,
            protected=protected,
        )

        self._on_move = on_move
        self.previews = PreviewHandles()
        self._by_agent = revisions if revisions is not None else {}

    @property
    def _revisions(self) -> dict[Path, bytes]:
        return observations(self._by_agent)

    def _check_revision(self, path: Path, data: bytes | None) -> None:
        expected = self._revisions.get(path)
        if expected is None:
            if data is not None and current_agent.get() != SAVED_STEP:
                raise ValueError(
                    f"Read {self._relative(path)} before changing it: this conversation has not "
                    "read it yet (or the app restarted since), so a change could undo what is "
                    "there."
                )
            return
        if data is None or hashlib.sha256(data).digest() != expected:
            raise ValueError(
                f"{self._relative(path)} changed since this conversation last read or saved it. "
                "Read the current file and review the proposed changes before trying again."
            )

    def _carry_revision(self, source: Path, destination: Path) -> None:
        """A file moved or copied, or the files of a folder moved, are as known at their new
        place as they were at the old one."""
        for path in [p for p in self._revisions if p == destination or destination in p.parents]:
            del self._revisions[path]
        for path, known in list(self._revisions.items()):
            if path == source or source in path.parents:
                self._revisions[destination / path.relative_to(source)] = known

    def reading(self, path: str) -> Callable[[], None]:
        """Call the result once another format's reader has read `path`: from then on Edit and
        Write may change the file as it was before that read."""
        # These readers record the bytes under their own lock. A pre-read snapshot
        # could replace a newer revision after that lock has been released.
        if Path(path).suffix.lower() in OFFICE_SUFFIXES:
            return lambda: None
        file_path = self._resolve(path)
        data = file_path.read_bytes() if file_path.is_file() else None

        def done() -> None:
            if data is not None:
                self._revisions[file_path] = hashlib.sha256(data).digest()

        return done

    def changed_by(self, path: str, change: Callable[[], dict[str, object]]) -> dict[str, object]:
        """Run another format's editor on `path` under the file's lock and record what it saved."""
        file_path = self._resolve(path, write=True)
        with file_lock(file_path):
            if not file_path.is_file():
                raise ValueError(f"File does not exist: {path}")
            self._check_revision(file_path, before := file_path.read_bytes())
            result = self.previews.describe(change())
            after_a_tool(result, path, before, file_path, file_path)
            self._revisions[file_path] = hashlib.sha256(file_path.read_bytes()).digest()
        return result

    def _save(self, path: Path, text: str, encoding: str, previous: str | None) -> None:
        data = text.replace("\n", os.linesep).encode(encoding)
        # The revision the caller just checked, so a program that replaced the file since is
        # caught where the file is published.
        publish_text(
            path,
            text,
            encoding,
            expected=self._revisions.get(path),
            create_only=previous is None,
        )
        self._revisions[path] = hashlib.sha256(data).digest()

    @property
    def root(self) -> Path:
        return self._scope.root

    def _resolve(self, path: str, *, write: bool = False, delete: bool = False) -> Path:
        return self._scope.resolve(path, write=write, delete=delete)

    def _relative(self, path: Path) -> str:
        return self._scope.relative(path)

    def list_files(
        self, path: str = ".", pattern: str = "*", recursive: bool = True, folders: bool = False
    ) -> dict[str, object]:
        """List files (and with `folders`, folders) under the workspace matching a glob pattern,
        newest first. The walk never follows a pattern out of `path`, and every entry is
        resolved through the scope again, so a link pointing outside is left out."""
        base = self._resolve(path)
        if not base.exists():
            raise ValueError(f"Path does not exist: {path}")
        if not base.is_dir():
            raise ValueError(f"Path is not a directory: {path}")
        # As rglob did: a recursive pattern matches at any depth below `path`.
        matches = _glob_regex(f"**/{pattern}" if recursive else pattern).fullmatch
        depth = None if recursive or "**" in pattern else pattern.count("/") + 1
        found: list[tuple[float, str]] = []
        warnings = []
        for folder, dirs, names in os.walk(base):
            here = Path(folder)
            warnings.extend(interrupted_doc_moves(self._scope, here, dirs, names))
            level = len(here.relative_to(base).parts) + 1
            keep = depth is None or level < depth
            dirs[:] = sorted(d for d in dirs if d not in DEFAULT_IGNORES)
            entries = [here / name for name in names] + (
                [here / name for name in dirs] if folders else []
            )
            if not keep:
                dirs.clear()
            for entry in entries:
                if not matches(entry.relative_to(base).as_posix()):
                    continue
                try:
                    item = self._resolve(str(entry))
                    modified = item.stat().st_mtime
                except (OSError, ValueError):
                    continue
                shown = self._relative(item) + ("/" if item.is_dir() else "")
                found.append((-modified, shown))
        results = [shown for _, shown in sorted(found)]
        return {
            "files": results[:200],
            "truncated": len(results) > 200,
            "total_count": len(results),
            **({"warnings": warnings} if warnings else {}),
        }

    def read_file(
        self,
        path: str,
        head: Optional[int] = None,  # noqa: UP045
        tail: Optional[int] = None,  # noqa: UP045
        start_line: int = 1,
    ) -> str:
        """Read the text contents (UTF-8, or GBK/GB18030 with a note
        saying so) of a file under the workspace, in full or (via
        head/tail) just its first/last N lines; `start_line` (1-based)
        moves where `head` begins."""
        if head is not None and tail is not None:
            raise ValueError("head and tail cannot both be given -- pick one.")
        if start_line < 1:
            raise ValueError("start_line counts from 1.")
        if tail is not None and start_line > 1:
            raise ValueError("start_line goes with head, not tail.")
        file_path = self._resolve(path)
        if not file_path.exists():
            return self.previews.missing(path)
        if not file_path.is_file():
            raise ValueError(f"Path is not a file: {path}")
        if file_path.suffix.lower() in _PICTURES:
            raise ValueError(f"{path} is a picture: ViewImage shows it to you.")
        with file_lock(file_path):
            data = file_path.read_bytes()
            decoded = _decode_text(data)
            if decoded is not None:
                self._revisions[file_path] = hashlib.sha256(data).digest()
        if decoded is None:
            raise ValueError(
                f"{path} is neither text nor a Word, Excel, PowerPoint or PDF file, so Read "
                "can't show it."
            )
        content, encoding = decoded
        note = "" if encoding == "utf-8" else _legacy_encoding_note(path)
        if head is not None or start_line > 1:
            lines = content.splitlines(keepends=True)[start_line - 1 :]
            return note + "".join(lines if head is None else lines[:head])
        if tail is not None:
            return note + "".join(content.splitlines(keepends=True)[-tail:] if tail > 0 else [])
        return note + content

    def get_file_info(self, path: str) -> dict[str, object]:
        """Metadata for one file or directory under the workspace -- size
        and last-modified time, without reading its contents."""
        file_path = self._resolve(path)
        if not file_path.exists():
            raise ValueError(f"Path does not exist: {path}")
        stat = file_path.stat()
        is_dir = file_path.is_dir()
        return {
            "path": self._relative(file_path),
            "is_directory": is_dir,
            # A directory's own st_size is filesystem block-allocation
            # bookkeeping, not the size of its contents -- reporting it
            # would be misleading, so it's omitted rather than shown as a
            # number that looks meaningful but isn't.
            "size_bytes": None if is_dir else stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
        }

    def search_files(self, request: GrepRequest) -> dict[str, Any]:
        def text_of(raw: bytes) -> str | None:
            decoded = _decode_text(raw)
            return None if decoded is None else decoded[0]

        return grep(self._scope, request, text_of, frozenset(DEFAULT_IGNORES))

    @locked_by_path
    def write_file(self, path: str, content: str, overwrite: bool = True) -> dict[str, object]:
        """Write UTF-8 text content to a file under the workspace, creating parent dirs."""
        file_path = self._resolve(path, write=True)
        if file_path.exists() and file_path.is_dir():
            raise ValueError(f"Path is a directory: {path}")
        if file_path.exists() and not overwrite:
            raise FileExistsError(f"File already exists: {path}")
        data = file_path.read_bytes() if file_path.exists() else None
        self._check_revision(file_path, data)
        old_content = None if data is None else ""
        if data is not None:
            try:
                old_content = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeDecodeError:
                # A non-UTF-8 file can be replaced, but has no meaningful line diff.
                pass
        file_path.parent.mkdir(parents=True, exist_ok=True)
        save_with_undo(
            file_path, data, lambda: self._save(file_path, content, "utf-8", old_content)
        )
        added, removed = _line_diff_stat(old_content or "", content)
        return {
            "path": self._relative(file_path),
            "bytes_written": len(content.encode("utf-8")),
            "lines_added": added,
            "lines_removed": removed,
        }

    def _read_for_edit(self, path: str, file_path: Path) -> tuple[str, str]:
        """The text and the encoding to write it back in, so editing a GBK
        file doesn't silently turn it into UTF-8 the program that made it
        can't read."""
        try:
            data = file_path.read_bytes()
        except FileNotFoundError:
            self._check_revision(file_path, None)
            raise
        self._check_revision(file_path, data)
        decoded = _decode_text(data)
        if decoded is None:
            raise ValueError(f"{path} is not a text file, so it can't be edited as text.")
        return decoded

    @locked_by_path
    def edit_file(
        self, path: str, old_text: str, new_text: str, replace_all: bool = False
    ) -> dict[str, object]:
        """Replace an exact substring in a text file under the workspace,
        without rewriting the rest of it."""
        if not old_text:
            raise ValueError("old_text cannot be empty.")
        if old_text == new_text:
            raise ValueError("old_text and new_text are identical -- nothing to change.")
        file_path = self._resolve(path, write=True)
        if not file_path.exists():
            raise ValueError(f"File does not exist: {path}")
        if not file_path.is_file():
            raise ValueError(f"Path is not a file: {path}")
        content, encoding = self._read_for_edit(path, file_path)
        occurrences = content.count(old_text)
        if occurrences == 0:
            raise ValueError(f"old_text not found in {path}.")
        if occurrences > 1 and not replace_all:
            raise ValueError(
                f"old_text appears {occurrences} times in {path} -- ambiguous which one "
                "to replace. Include more surrounding context to make old_text unique, "
                "or pass replace_all=True to replace every occurrence."
            )
        new_content = content.replace(old_text, new_text)
        self._save(file_path, new_content, encoding, content)
        added, removed = _line_diff_stat(content, new_content)
        return {
            "path": self._relative(file_path),
            "replacements": occurrences if replace_all else 1,
            "lines_added": added,
            "lines_removed": removed,
        }

    @locked_by_path
    def edit_file_batch(self, path: str, edits: Sequence[Mapping[str, Any]]) -> dict[str, object]:
        """Apply Edit's edits to one file in order, each against the result of the ones before
        it, and write once: nothing is written unless every edit applies."""
        if not edits:
            raise ValueError("edits needs at least one {old_text, new_text} edit.")
        file_path = self._resolve(path, write=True)
        if not file_path.exists():
            raise ValueError(f"File does not exist: {path}")
        if not file_path.is_file():
            raise ValueError(f"Path is not a file: {path}")
        original_content, encoding = self._read_for_edit(path, file_path)
        content = original_content
        for index, edit in enumerate(edits):
            refuse_unknown_fields(edit, {"old_text", "new_text", "replace_all"}, f"edit {index}")
            old_text, new_text = edit.get("old_text"), edit.get("new_text")
            if not isinstance(old_text, str) or not old_text:
                raise ValueError(f"edit {index} has no old_text.")
            if not isinstance(new_text, str):
                raise ValueError(f'edit {index} has no new_text (to delete the text, pass "").')
            if old_text == new_text:
                raise ValueError(f"edit {index}: old_text and new_text are identical.")
            occurrences = content.count(old_text)
            if occurrences == 0:
                raise ValueError(
                    f"edit {index}'s old_text not found in {path} (checked against the "
                    "result of the edits before it)."
                )
            if occurrences > 1 and not edit.get("replace_all"):
                raise ValueError(
                    f"edit {index}'s old_text appears {occurrences} times in {path}: add "
                    "surrounding text to make it unique, or set its replace_all."
                )
            content = content.replace(old_text, new_text)

        self._save(file_path, content, encoding, original_content)
        added, removed = _line_diff_stat(original_content, content)
        return {
            "path": self._relative(file_path),
            "edits_applied": len(edits),
            "lines_added": added,
            "lines_removed": removed,
        }

    def delete_file(self, path: str) -> dict[str, object]:
        """Send one file to the Recycle Bin. Directories are rejected -- not
        the "rm -rf" this tool sounds like."""
        file_path = self._resolve(path, delete=True)
        if not file_path.exists():
            raise ValueError(f"File does not exist: {path}")
        if file_path.is_dir():
            raise ValueError(
                f"{path} is a folder. DeleteFile only removes a single file by sending it "
                "to the Recycle Bin. It cannot delete folders. Do not retry with a script or "
                "command. Leave it intact and tell the user they can remove it in File Explorer."
            )
        # Loaded on first use: only a delete needs it.
        from send2trash import send2trash

        send2trash(str(file_path))
        self._revisions.pop(file_path, None)
        return {"path": self._relative(file_path), "deleted": True, "recycle_bin": True}

    def move_file(
        self, source: str, destination: str, overwrite: bool = False
    ) -> dict[str, object]:
        """Move or rename a file or directory under the workspace."""
        source_path = self._resolve(source, delete=True)
        dest_path = self._resolve(destination, write=True)
        if not source_path.exists():
            raise ValueError(f"Source does not exist: {source}")
        replacing = dest_path.exists()
        if replacing:
            if dest_path.is_dir():
                # shutil.move would put the source inside this directory.
                raise ValueError(
                    f"Destination already exists and is a directory: {destination} "
                    "-- MoveFile won't merge into or replace an existing "
                    "directory. Give the full, new destination path instead."
                )
            if not overwrite:
                raise FileExistsError(f"Destination already exists: {destination}")
        if source_path.is_dir():
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source_path), str(dest_path))
        else:
            move_document(
                source_path, dest_path, overwrite=overwrite, scope=self._scope,
                on_move=self._on_move, known=self._revisions,
            )
        self._carry_revision(source_path, dest_path)
        self._revisions.pop(source_path, None)
        return {"source": self._relative(source_path), "destination": self._relative(dest_path)}

    def copy_file(
        self, source: str, destination: str, overwrite: bool = False
    ) -> dict[str, object]:
        """Copy one file under the workspace, byte-for-byte (unlike Write's
        UTF-8-text-only shape, this works for binary files too -- images,
        pdfs, any format). Directories are rejected -- use RunPython
        (shutil.copytree) for a whole directory."""
        source_path = self._resolve(source, write=False)
        dest_path = self._resolve(destination, write=True)
        if not source_path.exists():
            raise ValueError(f"Source does not exist: {source}")
        if source_path.is_dir():
            raise ValueError(
                f"Source is a directory: {source} -- CopyFile only copies a "
                "single file; use RunPython for a whole directory."
            )
        if dest_path.exists() and not overwrite:
            raise FileExistsError(f"Destination already exists: {destination}")
        if dest_path.is_dir():
            raise ValueError(
                f"Destination is a directory: {destination} -- give the copy's own file name."
            )
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        read, written = document_files.copy_document(
            source_path, dest_path, self._revisions.get(dest_path), self._scope
        )
        self._carry_revision(source_path, dest_path)
        if dest_path in self._revisions:
            self._revisions[dest_path] = bytes.fromhex(written)
        return {
            "source": self._relative(source_path),
            "destination": self._relative(dest_path),
            "receipt": {"source_sha256": read, "output_sha256": written},
        }


_Named = list[tuple[Callable[..., Any], str]]


def build_file_tools(
    root: str | Path,
    extra_readable: Sequence[str | Path] = (),
    extra_writable: Sequence[str | Path] = (),
    protected: Sequence[str | Path] = (),
    extra_deletable: Sequence[str | Path] = (),
    office_tools: Sequence[Callable[..., Any]] = (),
    *,
    revisions: Revisions | None = None,
    on_move: OnMove | None = None,
) -> list[Callable[..., Any]]:
    """File tools and Office readers folded into Read. Protected paths are never written."""
    revisions = revisions if revisions is not None else {}
    office_tools = bind_revisions(office_tools, revisions, after_a_tool)
    toolkit = FileToolkit(
        root, protected=protected, extra_deletable=extra_deletable, revisions=revisions,
        extra_readable=extra_readable, extra_writable=extra_writable, on_move=on_move,
    )

    def list_files(
        path: str = ".", pattern: str = "*", recursive: bool = True, folders: bool = False
    ) -> dict[str, object]:
        """List files under the workspace (or an allowed extra folder) by glob pattern,
        newest first, so the file just made or changed comes at the top. With `folders`,
        folders are listed too, each ending in "/".

        Returns `{"files": [...], "truncated": bool, "total_count": int}`, capped at 200
        entries: when `truncated` is true, narrow `path` or `pattern` (a subfolder, "*.pdf")
        and call again rather than assuming the list is complete.

        Args:
            path: directory to list, relative to the workspace root (or an allowed absolute path)
            pattern: glob pattern to filter by, e.g. "*.txt" or "reports/*.docx"
            recursive: whether to descend into subdirectories
            folders: list folders as well as files
        """
        return toolkit.list_files(path=path, pattern=pattern, recursive=recursive, folders=folders)

    def read_file(
        path: str,
        head: Optional[int] = None,  # noqa: UP045
        tail: Optional[int] = None,  # noqa: UP045
        start_line: int = 1,
    ) -> str:
        """Read the text contents of a file under the workspace. An
        absolute path outside the workspace root is also allowed if it
        falls under a configured extra-readable/extra-writable directory.

        A long file comes back cut at about 80,000 characters, with a note
        saying how to read on. Pass `head` (a number of lines, from line
        `start_line`) or `tail` (the last lines) to read just a part -- for
        a quick look at a large file, to page through it, or before
        deciding whether to read it all. For counting, filtering or
        summarising a big file, a script is the right tool, not reading it.

        Args:
            path: file to read, relative to the workspace root (or an
                allowed absolute path)
            head: if given, only this many lines, from start_line
            tail: if given, only the last this-many lines (mutually
                exclusive with head)
            start_line: the first line to read, counting from 1 (with head)
        """
        text = toolkit.read_file(path=path, head=head, tail=tail, start_line=start_line)
        if head is None and tail is None and start_line == 1:
            hint = "read the next part with Read(path, start_line=<line>, head=<lines>)"
        else:
            hint = "ask for fewer lines with head"
        return cap_read_output(text, hint)

    def get_file_info(path: str) -> dict[str, object]:
        """Metadata for one file or directory under the workspace (or a
        configured extra-readable/extra-writable directory) -- its size and
        last-modified time, without reading its contents. Useful before
        Read on a file that might be large, or to tell which of a few
        candidate files is newest.

        Args:
            path: file or directory to inspect, relative to the workspace
                root (or an allowed absolute path)
        """
        return toolkit.get_file_info(path=path)

    def search_files(
        query: str,
        path: str = ".",
        pattern: str = "*",
        regex: bool = False,
        ignore_case: bool = False,
        output_mode: Literal["content", "files_with_matches", "count"] = "content",
        context: int = 0,
        head_limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Search files under the workspace (or an allowed extra folder): text files by line,
        Word by paragraph or table cell (headers and notes too, not list numbers), Excel by sheet
        and cell (saved values), PowerPoint by slide, PDF by page and line. Use it to find where
        something is before reading a whole file; change it with Edit, or in bulk with RunPython.

        "content" returns `matches` (`{"path", location, "text"}`, with `before`/`after`
        when `context` is set), "files_with_matches" `files`, "count" `counts`. When
        `truncated` is true there is more: raise `offset` or narrow `path`/`pattern`.
        `skipped`, `partly_searched` and `not_searched` say what was not (fully) searched.

        Args:
            query: text to find, or (regex=True) a Python regular expression
            path: file or directory to search, relative to the workspace root
            pattern: glob pattern to filter files by, e.g. "*.docx"
            regex: treat query as a regular expression instead of literal text
            ignore_case: match regardless of letter case
            output_mode: "content", "files_with_matches" or "count"
            context: lines (or paragraphs, cells) to show around each match, up to 10
            head_limit: how many results to return, up to 500
            offset: how many results to skip, to page through a long result
        """
        request = GrepRequest(
            query, path, pattern, regex, ignore_case, output_mode, min(max(context, 0), 10),
            head_limit, offset,
        )  # fmt: skip
        return toolkit.search_files(request)

    def write_file(path: str, content: str, overwrite: bool = True) -> dict[str, object]:
        """Write text content to a file under the workspace, creating
        parent directories. An absolute path outside the workspace root is
        also allowed if it falls under a configured extra-writable
        directory (read-only extra directories reject writes). Replacing a
        file that already exists needs a Read of it in this conversation first.

        Args:
            path: file to write, relative to the workspace root (or an
                allowed writable absolute path)
            content: full text content to write
            overwrite: whether to replace the file if it already exists
        """
        return toolkit.write_file(path=path, content=content, overwrite=overwrite)

    def edit_file(
        path: str, old_text: str, new_text: str, replace_all: bool = False
    ) -> dict[str, object]:
        """Replace an exact substring in a text file under the workspace (or
        a configured extra-writable directory), without rewriting the rest
        of the file -- the tool to reach for instead of Read + Write
        when only part of a file needs to change, especially a large one
        where resending the whole thing wastes context.

        `old_text` must match exactly (including whitespace/indentation) and
        must be unique in the file, unless `replace_all=True` -- if it
        appears more than once, this raises rather than guessing which one
        you meant; include more surrounding context in `old_text` to make it
        unique instead. If `old_text` doesn't appear at all, this raises
        too, rather than silently doing nothing.

        The file must have been read in this conversation (Read) and not
        changed since. A Word (.docx) file is edited in place: `old_text` is text
        inside one paragraph as Read shows it, and the new text keeps the formatting
        around it (not a tracked change; ReplaceDocumentText makes one). Making
        several separate changes to the same file? Call
        MultiEdit instead of several Edit calls in a row -- one
        atomic write instead of several round trips.

        Args:
            path: file to edit, relative to the workspace root (or an
                allowed writable absolute path)
            old_text: exact text to find (must be unique unless replace_all)
            new_text: text to replace it with
            replace_all: replace every occurrence of old_text instead of
                requiring exactly one
        """
        return toolkit.edit_file(
            path=path, old_text=old_text, new_text=new_text, replace_all=replace_all
        )

    def edit_file_batch(path: str, edits: list[dict[str, Any]]) -> dict[str, object]:
        """Make several Edit changes to one file in one call and one write: each edit is
        `{"old_text", "new_text", "replace_all"?}` as in Edit, applied in order against the
        result of the ones before it. If any edit does not apply, the file is left untouched.
        A Word (.docx) file takes edits as Edit does, each inside one paragraph.

        Args:
            path: file to edit, relative to the workspace root (or an
                allowed writable absolute path)
            edits: the edits, in order
        """
        return toolkit.edit_file_batch(path=path, edits=edits)

    def delete_file(path: str) -> dict[str, object]:
        """Send one file to the Recycle Bin, from the workspace or a folder the
        user set to "Read, write and delete"; a read-and-write folder refuses
        it. Directories are rejected -- this is not "rm -rf".

        Args:
            path: file to delete, relative to the workspace root (or an
                allowed writable absolute path)
        """
        return toolkit.delete_file(path=path)

    def move_file(source: str, destination: str, overwrite: bool = False) -> dict[str, object]:
        """Move or rename a file or directory, also across directories. The
        source must be in the workspace or a folder set to "Read, write and
        delete"; the destination in any writable folder. `destination` must not already exist unless
        `overwrite=True` -- and even then, an existing *directory* at
        `destination` is always rejected (moving into vs. replacing it is
        ambiguous either way overwrite is set). Give the full, new destination path.

        Args:
            source: file or directory to move, relative to the workspace
                root (or an allowed writable absolute path)
            destination: where to move it to, same path rules as source
            overwrite: replace an existing file at destination (never an
                existing directory -- see above)
        """
        return toolkit.move_file(source=source, destination=destination, overwrite=overwrite)

    def copy_file(source: str, destination: str, overwrite: bool = False) -> dict[str, object]:
        """Copy one file under the workspace (or a configured extra-writable
        directory), byte-for-byte -- unlike Write/Read's UTF-8-
        text-only shape, this works for binary files too (images, pdfs, any
        format). Directories are rejected -- reach for RunPython
        (shutil.copytree) for a whole directory.

        Args:
            source: file to copy, relative to the workspace root (or an
                allowed readable/writable absolute path)
            destination: where to copy it to, same path rules as source
            overwrite: replace an existing file at destination
        """
        return toolkit.copy_file(source=source, destination=destination, overwrite=overwrite)

    read, office = fold_office_readers(read_file, office_tools, toolkit.reading)
    edit, edit_batch = fold_office_editors(edit_file, edit_file_batch, office, toolkit.changed_by)
    reads: _Named = [(list_files, "Glob"), (read, "Read")]
    reads += [(get_file_info, "FileInfo"), (search_files, "Grep")]
    writes: _Named = [(write_file, "Write"), (edit, "Edit"), (edit_batch, "MultiEdit")]
    writes += [(delete_file, "DeleteFile"), (move_file, "MoveFile"), (copy_file, "CopyFile")]
    tools = [
        *(tool_metadata(f, name=n, risk_category="READ", category="filesystem") for f, n in reads),
        *(
            tool_metadata(f, name=n, risk_category="WRITE_LOCAL", category="filesystem")
            for f, n in writes
        ),
        *build_send_user_file_tools(root, extra_readable=extra_readable),
        *(toolkit.previews.bind(tool) for tool in office),
    ]
    get_tool_metadata(read).observed_revision = lambda path: observations(revisions).get(path)
    return tools
