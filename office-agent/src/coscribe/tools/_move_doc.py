"""Rebind a staged Doc's pictures, comment anchors and content-addressed history."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

from ._doc_marker import (
    doc_blocks,
    doc_front_matter,
    doc_lines,
    doc_tokens,
    own_picture,
    version_of,
)

_ASSET = re.compile(r"/assets/[\w%-][\w.%-]*")


def _spelled(text: str) -> str:
    """An address as Markdown reads it: backslash escapes and character references resolved."""
    from markdown_it.common.utils import unescapeAll

    return unescapeAll(text)


def _pictures(text: str, old: str, new: str) -> str:
    if "/assets/" not in text:
        return text
    # Mark each occurrence separately so a picture, example in code and plain text can
    # name the same file. Parse the marked copy, then edit only image URLs in the original.
    prefix = uuid4().hex

    def marked(match: re.Match[str]) -> str:
        return f"{match.group()}{prefix}-{match.start()}"

    def walk(tokens: list[Any]) -> Iterator[Any]:
        for token in tokens:
            yield token
            yield from walk(token.children or [])

    ends = {
        int(src.rpartition("-")[2])
        for token in walk(doc_tokens(_ASSET.sub(marked, text), old))
        if token.type == "image"
        and prefix in (src := str(token.attrGet("src")))
        and own_picture(src, old)
    }
    out, done = [], 0
    for end in sorted(ends):
        start = _folder_start(text, end, old)
        if start is None:
            raise ValueError("A picture's address could not be found in the text")
        asset = _ASSET.match(text, end)
        assert asset is not None
        path = new + asset.group()
        if text[:start].endswith("./"):
            start, path = start - 2, "./" + path
        special = r"[<>\\]|&(?=#?\w+;)"
        if text[start - 1] == "<" or re.search(rf"[\s()]|{special}", new):
            path = re.sub(special, r"\\\g<0>", path)
            path = path if text[start - 1] == "<" else f"<{path}>"
        out += [text[done:start], path]
        done = asset.end()
    return "".join([*out, text[done:]])


def _folder_start(text: str, end: int, old: str) -> int | None:
    """Where the folder's name begins, in whichever spelling, when it ends at `end`."""
    # An encoded or escaped character takes more room than the character.
    for start in range(end - 1, max(-1, end - 12 * len(old) - 1), -1):
        if own_picture(f"{_spelled(text[start:end])}/assets/x", old):
            # A name that ends like another is whole only from where the address starts.
            if start == 0 or text[start - 1] in "(<: \t\n/":
                return start
    return None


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


def _rebind_comments(path: Path, original: bytes, updated: bytes) -> None:
    def blocks(data: bytes) -> list[str]:
        # Match the universal newlines of read_doc_comments without changing the saved bytes.
        text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        lines = doc_lines(text)
        return [block for _, _, _, block in doc_blocks(lines, doc_front_matter(lines)[1])]

    copies: dict[str, list[tuple[str, int]]] = {}
    counts: dict[str, int] = {}
    for before, after in zip(blocks(original), blocks(updated), strict=True):
        nth = counts.get(after, 0)
        copies.setdefault(before, []).append((after, nth))
        counts[after] = nth + 1

    record = json.loads(path.read_bytes())
    moved = False
    for comment in record["comments"]:
        anchor = comment.get("anchor") if isinstance(comment, dict) else None
        if not isinstance(anchor, dict) or not isinstance(anchor.get("text"), str):
            continue
        matches = copies.get(anchor["text"])
        if not matches:
            continue
        nth = anchor.get("nth", 0)
        text, index = matches[min(nth if isinstance(nth, int) else 0, len(matches) - 1)]
        if (text, index) != (anchor["text"], nth):
            anchor.update(text=text, nth=index)
            moved = True
    if moved:
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")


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
            _rebind_comments(comments, data, updated)
    except (ValueError, KeyError, TypeError) as exc:
        raise OSError(
            "Cannot rebind the Doc's pictures without losing history or comments"
        ) from exc
