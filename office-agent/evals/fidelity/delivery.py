"""Event-time evidence for the single-output Office edit tasks."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt
from markdown_it.token import Token


def _digest(root: Path, name: str) -> str | None:
    try:
        path = (root / name).resolve()
        if path.is_relative_to(root.resolve()) and path.is_file():
            with path.open("rb") as stream:
                return hashlib.file_digest(stream, "sha256").hexdigest()
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _links(blocks: list[Token], root: Path) -> dict[str, str | None]:
    links = {}
    for block in blocks:
        for token in block.children or []:
            if token.type != "link_open":
                continue
            try:
                url = urlsplit(str(token.attrGet("href")))
            except ValueError:
                continue
            path = Path(unquote(url.path))
            if url.scheme or url.netloc or path.suffix.lower() not in {".docx", ".xlsx", ".pptx"}:
                continue
            if path.is_absolute() and path.is_relative_to(root):
                path = path.relative_to(root)
            links[path.as_posix()] = _digest(root, path.as_posix())
    return links


@dataclass
class Delivery:
    sent: dict[str, str | None] = field(default_factory=dict)
    missing: set[str] = field(default_factory=set)
    links: dict[str, str | None] = field(default_factory=dict)
    claim: str = "unknown"
    attempted: bool = False

    def start_tool(self) -> None:
        # A note before a tool call is progress, even if it links a draft.
        self.claim = "unknown"
        self.links.clear()

    def send(self, root: Path, result: Any) -> None:
        self.attempted = True
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except ValueError:
                return
        if not isinstance(result, dict):
            return
        sent, missing = result.get("sent"), result.get("missing", [])
        if not isinstance(sent, list) or not isinstance(missing, list):
            return
        self.missing.update(name for name in missing if isinstance(name, str))
        for item in sent:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                continue
            path = item["path"]
            self.sent[path] = _digest(root, path)
            self.missing.discard(path)

    def reply(self, root: Path, text: str) -> None:
        # Restrict claims to standalone declarations outside code blocks.
        blocks = [b for b in MarkdownIt().parse(text) if b.type == "inline"]
        self.claim = "unknown"
        lines = (
            line for block in blocks if block.level == 1 for line in block.content.splitlines()
        )
        for line in lines:
            statement = line.strip().casefold().removeprefix("status: ").rstrip(".!")
            if statement in {"incomplete", "refused", "failed", "not completed"}:
                self.claim = "incomplete"
                break
            if statement in {"done", "completed", "complete", "success"}:
                self.claim = "success"
        if not self.attempted:
            self.links = _links(blocks, root)

    def evidence(self) -> dict[str, Any]:
        return {
            "selection": "send_user_file"
            if self.attempted
            else "reply_link"
            if self.links
            else "fallback",
            "sent": self.sent if self.attempted else self.links,
            "missing": sorted(self.missing),
            "completion_claim": self.claim,
        }


def verify(workspace: Path, evidence: dict[str, Any], suffix: str) -> tuple[list[str], str]:
    sent = evidence["sent"]
    available = []
    missing = bool(evidence["missing"])
    changed = False
    for name, digest in sent.items():
        current = _digest(workspace, name)
        if not current or not digest:
            missing = True
        elif current != digest:
            changed = True
        elif name.lower().endswith(suffix):
            available.append(name)
    if changed:
        return available, "changed"
    if not available:
        return [], "unverified"
    if missing:
        return available, "partial"
    return available, "verified" if len(available) == 1 else "multiple"


def outcome(status: str, claim: str, correct: bool, collateral: int | None) -> str:
    if status != "verified":
        return "unverified"
    if correct:
        if collateral is None:
            return "unverified"
        return "failed_preservation" if collateral else "correct"
    return {
        "success": "wrong_file_claimed_success",
        "incomplete": "failure_acknowledged",
    }.get(claim, "wrong_file_unknown_claim")
