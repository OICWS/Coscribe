"""Rebind a staged Doc's pictures, comment anchors and content-addressed history."""

from __future__ import annotations

import json
import re
from pathlib import Path
from uuid import uuid4

from ._doc_marker import doc_front_matter, version_of


def _pictures(text: str, old: str, new: str) -> str:
    if f"{old}/assets/" not in text:
        return text
    from markdown_it import MarkdownIt

    # Mark each occurrence separately so a picture, example in code and plain text can
    # name the same file. Parse the marked copy, then edit only image URLs in the original.
    paths = re.compile(re.escape(old) + r"/assets/[\w-][\w.-]*")
    prefix = uuid4().hex

    def marker(match: re.Match[str]) -> str:
        return f"{prefix}-{match.start()}"

    lines = paths.sub(marker, text).splitlines(keepends=True)
    body = "".join(lines[doc_front_matter(lines)[1] :])
    images = {
        child.attrGet("src")
        for token in MarkdownIt("commonmark").enable("table").parse(body)
        for child in token.children or []
        if child.type == "image"
    }

    def replace(match: re.Match[str]) -> str:
        if marker(match) not in images:
            return match.group()
        path = new + match.group()[len(old) :]
        if re.search(r"[\s()]", new) and text[match.start() - 1] != "<":
            return f"<{path}>"
        return path

    return paths.sub(replace, text)


def _history(folder: Path, old: str, new: str) -> None:
    index = folder / "index.json"
    if not index.is_file():
        return
    try:
        entries = json.loads(index.read_bytes())
    except ValueError:
        # The Doc reader treats an unreadable index as no managed history.
        return
    if not isinstance(entries, list):
        return
    renamed: dict[str, str] = {}
    for entry in entries:
        version = entry.get("version") if isinstance(entry, dict) else None
        if not isinstance(version, str) or not re.fullmatch("[0-9a-f]{32}", version):
            continue
        if version in renamed:
            entry["version"] = renamed[version]
            continue
        page = folder / f"{version}.md"
        if not page.is_file():
            continue
        data = page.read_bytes()
        updated = _pictures(data.decode("utf-8"), old, new).encode()
        if updated == data:
            continue
        if version_of(data) != page.stem:
            raise OSError("A kept Doc version has changed")
        page.write_bytes(updated)
        changed = version_of(updated)
        target = folder / f"{changed}.md"
        if target.exists() and target.read_bytes() != updated:
            raise OSError("A kept Doc version would be replaced")
        page.replace(target)
        entry["version"] = renamed[version] = changed
    if renamed:
        index.write_text(json.dumps(entries), encoding="utf-8")


def rewrite_doc(body: Path, folder: Path, old_name: str, new_name: str) -> None:
    """Only for a private copy. The receipt of an earlier block save remains historical."""
    if old_name == new_name or not (folder / "assets").is_dir():
        return
    try:
        data = body.read_bytes()
        updated = _pictures(data.decode("utf-8"), old_name, new_name).encode()
        _history(folder / "versions", old_name, new_name)
        if updated == data:
            return
        body.write_bytes(updated)
        comments = folder / "comments.json"
        if comments.is_file():
            record = json.loads(comments.read_bytes())
            moved = False
            for comment in record["comments"]:
                anchor = comment.get("anchor") if isinstance(comment, dict) else None
                if isinstance(anchor, dict) and isinstance(anchor.get("text"), str):
                    previous = anchor["text"]
                    anchor["text"] = _pictures(previous, old_name, new_name)
                    moved |= previous != anchor["text"]
            if moved:
                comments.write_text(
                    json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
                )
    except (ValueError, KeyError, TypeError) as exc:
        raise OSError(
            "Cannot rebind the Doc's pictures without losing history or comments"
        ) from exc
