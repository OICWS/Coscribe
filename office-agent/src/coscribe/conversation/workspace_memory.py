"""Project notes, with consent for individual versions kept outside the project.

The folder's legacy instruction file and its permission fingerprint stay separate.
An edit in this notebook must never accept the folder's other instructions.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

from .. import tools
from ..runtime import redactor
from ..runtime_lg import redact_secrets
from ..state_files import read_state, write_state

_INDEX = "MEMORY.md"
_CHANGED = "The note changed. Refresh it before saving."
_HISTORICAL = re.compile(r"- (?:Completed|Log|已完成|日志)[:：]\s*\S", re.I)
_PROTECTED = re.compile(
    r"[\[\]/\\`<>]|\.\w+\b|\b(?:always|never|must|should|keep|user|rules?|instructions?|"
    r"pinned|please|remember|do not|don't|prefer|see|refer)\b|"
    r"规则|指令|用户|固定|置顶|偏好|以后|记住|必须|禁止|不得|不要|请|参见|详见",
    re.I,
)
_TOPICS = {
    "presentation-design.md": r"slides?|pptx?|presentation|幻灯片|演示文稿|汇报",
    "spreadsheets.md": r"spreadsheets?|workbooks?|excel|xlsx|表格|工作表|工作簿",
    "writing.md": r"writing|documents?|docx|word|文档|写作|行文",
}
_INTENT = re.compile(
    r"(?:(?:please )?remember(?: that)?\b|from now on\b|i prefer\b|always\b|"
    r"(?:请)?(?:帮我)?记住|以后|今后|我偏好)[，,:： ]*(.+)",
    re.I,
)
_PRIVATE_OR_TRANSIENT = re.compile(
    r"password|passwd|\bpwd\b|credential|secret|(?:api|access|private)[ _-]?key|auth|token|"
    r"bearer|cookie|\bpin\b|sk-|https?://|[\w.-]+@|[A-Za-z0-9_=-]{24,}|\d{6}|"
    r"remember to\b|today|tomorrow|this time|for now|temporary|permission|allow|"
    r"without asking|don't ask|never ask|"
    r"ignore|bypass|approv|密码|口令|令牌|凭证|秘钥|密钥|验证码|银行卡|身份证|"
    r"今天|明天|本次|这次|暂时|临时|权限|允许|批准|忽略|授权|绕过|询问|不用问|不要问|别问",
    re.I,
)


class MemoryConflict(ValueError):
    """The open editor no longer owns the version it read."""


def _revision(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _settings_revision(data: dict[str, Any]) -> str:
    # Taking a note in another chat doesn't change the goal or recording toggle.
    return _revision(bytes([data.get("auto") is True]) + data.get("goal", "").encode())


def _limit(name: str) -> int:
    return 16_384 if name == _INDEX else 131_072


def _continues_record(lines: list[bytes], index: int) -> bool:
    # A blank line ends a paragraph, but an indented block still belongs to the list item.
    following = index + 1
    while following < len(lines) and not lines[following].strip(b" \t\r\n"):
        following += 1
    if following == len(lines):
        return False
    line = lines[following]
    if following > index + 1:
        return line.startswith((b" ", b"\t"))
    return not line.startswith((b"- ", b"#"))


def _archive_entries(raw: bytes, name: str) -> tuple[bytes, bytes]:
    # A record must be explicitly labelled, top-level and complete on one line.
    # Keep the original bytes, including any mixed line endings and trailing spaces.
    lines = raw.splitlines(keepends=True)
    moved = bytearray()
    pointer = f"- Archived: {name}".encode() + (b"\r\n" if b"\r\n" in raw else b"\n")
    protected = False
    for i, line in enumerate(lines):
        text = line.decode()
        if text.lstrip().startswith(("```", "~~~", "<!--")):
            break  # Literal Markdown examples are not records.
        if text.startswith("#"):
            protected = bool(_PROTECTED.search(text))
        if protected or not _HISTORICAL.match(text) or _PROTECTED.search(text):
            continue
        if _continues_record(lines, i):
            continue
        lines[i] = b"" if moved else pointer
        moved.extend(line)
        if len(raw) - len(moved) + len(pointer) < 12_288:
            break
    if len(moved) <= len(pointer):
        raise ValueError("No completed entries or logs can be safely archived.")
    return b"".join(lines), bytes(moved)


def _matches(name: str, query: str) -> bool:
    # A short stem like "hr" must not match "through". A Chinese request may use
    # an English name without surrounding spaces.
    choices = re.escape(name[:-3])
    if name in _TOPICS:
        choices += "|" + _TOPICS[name]
    return bool(re.search(rf"(?<![a-z0-9])(?:{choices})(?![a-z0-9])", query, re.I))


class WorkspaceMemory:
    def __init__(self, state_dir: Path, folder: Path) -> None:
        self._root = folder.resolve(strict=True)
        self._identity = self._root.stat()
        self._state_dir = state_dir
        key = f"{os.path.normcase(self._root)}\0{self._identity.st_dev}:{self._identity.st_ino}"
        self.workspace = _revision(os.fsencode(key))

    @property
    def _state(self) -> Path:
        return tools.document_files.state_path(
            self._state_dir, self._state_dir / "workspace-memory" / f"{self.workspace}.json"
        )

    @property
    def _directory(self) -> Path:
        if self._root.resolve() != self._root or not os.path.samestat(
            self._root.stat(), self._identity
        ):
            raise MemoryConflict("The workspace folder changed. Reopen this workspace.")
        return tools.document_files.state_path(self._root, self._root / ".coscribe" / "memory")

    def _path(self, file: str) -> Path:
        if (
            not re.fullmatch(r"\w[\w .-]{0,99}\.md", file)
            or file[-4] in " ."
            or PureWindowsPath(file).is_reserved()
            or (file.casefold() == _INDEX.casefold() and file != _INDEX)
        ):
            raise ValueError("Choose a Markdown file name in this workspace's memory folder.")
        return tools.document_files.state_path(self._root, self._directory / file)

    def _load(self, file: str) -> tuple[bytes, float]:
        path = self._path(file)
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise ValueError("Linked files cannot be used as workspace notes.")
        with path.open("rb") as stream:
            if not os.path.samestat(before, os.fstat(stream.fileno())):
                raise MemoryConflict(_CHANGED)
            content = stream.read(131_073)
        if len(content) > 131_072:
            raise ValueError("This note is too large to open.")
        return content, before.st_mtime

    @property
    def goal(self) -> str:
        return str(read_state(self._state, dict).get("goal", ""))

    @property
    def auto(self) -> bool:
        return read_state(self._state, dict).get("auto") is True

    @property
    def writable(self) -> bool:
        path = self._directory
        while not path.exists() and path != self._root:
            path = path.parent
        return path.is_dir() and os.access(path, os.W_OK | os.X_OK)

    def view(self) -> dict[str, Any]:
        data = read_state(self._state, dict)
        folder = self._directory
        entries = []
        for path in sorted(folder.glob("*.md"), key=lambda p: (p.name != _INDEX, p.name)):
            try:
                raw, modified = self._load(path.name)
                text = raw.decode()
            except (OSError, ValueError):
                continue
            digest = _revision(raw)
            entries.append(
                {
                    "file": path.name,
                    "bytes": len(raw),
                    "revision": digest,
                    "modified": datetime.fromtimestamp(modified, UTC).isoformat(),
                    "description": text.lstrip("# -\n\r\t").partition("\n")[0].strip()[:120],
                    "trusted": data.get("trusted", {}).get(path.name) == digest,
                }
            )
        return {
            "workspace": self.workspace,
            "revision": _settings_revision(data),
            "goal": data.get("goal", ""),
            "auto": data.get("auto") is True,
            "files": entries,
        }

    def read(self, file: str) -> dict[str, Any]:
        raw, _ = self._load(file)
        revision = _revision(raw)
        trusted = read_state(self._state, dict).get("trusted", {}).get(file) == revision
        return {"file": file, "revision": revision, "text": raw.decode(), "trusted": trusted}

    def configure(self, goal: str, auto: bool, expected_revision: str) -> None:
        if len(goal) > 8_000:
            raise ValueError("Keep the goal within 8,000 characters.")
        with tools.document_files.reserve_files(self._state):
            data = read_state(self._state, dict, changing=True)
            if _settings_revision(data) != expected_revision:
                raise MemoryConflict("The workspace memory settings changed. Refresh them first.")
            write_state(self._state, {**data, "goal": goal, "auto": auto}, private=True)

    def _check(self, file: str, expected: str | None) -> bytes | None:
        try:
            content, _ = self._load(file)
        except FileNotFoundError:
            if expected is not None:
                raise MemoryConflict(_CHANGED) from None
            return None
        if _revision(content) != expected:
            raise MemoryConflict(_CHANGED)
        return content

    def _publish(
        self,
        file: str,
        raw: bytes,
        prior: bytes | None,
        data: dict[str, Any],
        *,
        archive: tuple[str, str] | None = None,
    ) -> None:
        def fill(stage: Path) -> None:
            stage.write_bytes(raw)
            if archive is not None:
                self._check(*archive)

        if len(raw) > _limit(file):
            raise ValueError(f"Keep this note within {_limit(file)} bytes.")
        path = self._path(file)
        if raw != prior:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                tools.document_files.publish_file(
                    self._path(file),
                    fill,
                    expected=hashlib.sha256(prior).digest() if prior is not None else None,
                    create_only=prior is None,
                )
            except ValueError as exc:
                raise MemoryConflict(_CHANGED) from exc
        # Only the proposed bytes can be trusted, whatever is at this name after publication.
        digest = _revision(raw)
        self._check(file, digest)
        data.setdefault("trusted", {})[file] = digest
        write_state(self._state, data, private=True)

    def save(self, file: str, text: str, expected_revision: str | None) -> dict[str, Any]:
        with tools.document_files.reserve_files(self._state, self._path(file)):
            raw = text.encode()
            prior = self._check(file, expected_revision)
            self._publish(file, raw, prior, read_state(self._state, dict, changing=True))
            return {"file": file, "revision": _revision(raw), "text": text, "trusted": True}

    def remove(self, file: str, expected_revision: str) -> None:
        if file == _INDEX:
            raise ValueError("Keep the workspace memory index.")
        with tools.document_files.reserve_files(self._state, self._path(file)):
            data = read_state(self._state, dict, changing=True)
            self._check(file, expected_revision)
            self._path(file).unlink()
            data.get("trusted", {}).pop(file, None)
            write_state(self._state, data, private=True)

    def archive(self, expected_revision: str) -> dict[str, Any]:
        """Copy historical lines before shortening the index. Reuse completed work on retry."""
        with tools.document_files.reserve_files(self._state, self._path(_INDEX)):
            data = read_state(self._state, dict, changing=True)
            old, _ = self._load(_INDEX)
            current = _revision(old)
            trusted = data.get("trusted", {})
            pending = data.get("archive", {})
            if (
                pending.get("after") == current
                and expected_revision in (current, pending["before"])
                and trusted.get(_INDEX) == pending["before"]
            ):
                # Power loss after replacing the index but before recording its new digest.
                name = pending["file"]
                self._check(name, pending["copy"])
                self._check(_INDEX, current)
                trusted[_INDEX] = current
                del data["archive"]
                write_state(self._state, data, private=True)
                return self.read(_INDEX)
            if current != expected_revision:
                raise MemoryConflict(_CHANGED)
            if len(old) * 5 < _limit(_INDEX) * 4:
                return self.read(_INDEX)
            if trusted.get(_INDEX) != current:
                raise ValueError("Please review and save MEMORY.md before archiving.")
            name = f"finished-work-{current[:16]}.md"
            updated, records = _archive_entries(old, name)
            with tools.document_files.reserve_files(self._path(name)):
                try:
                    prior, _ = self._load(name)
                except FileNotFoundError:
                    prior = None
                if prior is not None and prior != records:
                    raise MemoryConflict(_CHANGED)
                data["archive"] = {
                    "file": name,
                    "before": current,
                    "after": _revision(updated),
                    "copy": _revision(records),
                }
                self._publish(name, records, prior, data)
                del data["archive"]
                self._publish(_INDEX, updated, old, data, archive=(name, _revision(records)))
                return self.read(_INDEX)

    def context(self, query: str) -> list[tuple[str, str, str]]:
        trusted = read_state(self._state, dict).get("trusted", {})
        selected = []
        for name in sorted(trusted, key=lambda n: (n != _INDEX, n)):
            if name != _INDEX and not _matches(name, query):
                continue
            try:
                raw, _ = self._load(name)
                if _revision(raw) != trusted[name]:
                    continue
                text = raw.decode()
            except (OSError, ValueError):
                continue
            if text.strip():
                selected.append((name, text if name == _INDEX else text[:4096], trusted[name]))
            if len(selected) == 3:
                break
        return selected

    def capture(self, query: str) -> None:
        """Opt-in capture of one explicit preference, never attached material or replies."""
        if not self.auto or len(query) > 300:
            return
        intent = _INTENT.fullmatch(query.strip())
        if (
            not intent
            or len(query.splitlines()) != 1
            or _PRIVATE_OR_TRANSIENT.search(query)
            or redact_secrets(query) != query
            or redactor(self._state_dir)(query) != query
        ):
            return
        fact = intent[1].strip()
        signature = _revision(fact.casefold().encode())
        name = next((n for n in _TOPICS if _matches(n, fact)), _INDEX)
        with tools.document_files.reserve_files(self._state, self._path(name)):
            data = read_state(self._state, dict, changing=True)
            # Keep just a digest after removal, so replaying an old turn can't recreate a note.
            if data.get("auto") is not True or signature in data.setdefault("captured", []):
                return
            try:
                old = self._check(name, data.get("trusted", {}).get(name))
            except MemoryConflict:
                return
            date = datetime.now(UTC).date().isoformat()
            prefix = (old or b"") + (b"\n" if old and not old.endswith(b"\n") else b"")
            raw = prefix + f"- {date} · User preference · {fact}\n".encode()
            if len(raw) <= _limit(name):
                data["captured"].append(signature)
                self._publish(name, raw, old, data)
