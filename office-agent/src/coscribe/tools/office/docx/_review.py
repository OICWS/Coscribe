"""A Word file's review: its tracked changes and comment threads, read and
acted on one by one (decision 0014). Works on the package's XML parts
directly, because python-docx knows neither comment threads
(`commentsExtended.xml`) nor single tracked changes."""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from coscribe_docx import SYMBOLS, read_paragraph
from coscribe_docx.package import (
    COMMENTS,
    COMMENTS_EX,
    MC_NS,
    W14,
    W14_NS,
    W15,
    W15_NS,
    W_NS,
    Package,
    W,
)
from lxml import etree

from ..._known_fields import refuse_unknown_fields
from ..._native_docx_tracks._constants import unused_ids
from ..._native_docx_tracks.spans import line_breaks, own_runs, paragraph_items
from ..._native_docx_tracks.tracks import _norm, _span
from ._tracked import MARK, TEXT, Revision, other_changes, place, revisions, settle

_COMMENT_MARKS = {f"{W}commentRangeStart", f"{W}commentRangeEnd"}
_TEXT_CAP = 400


def _text(element: Any) -> str:
    return "".join(t.text or "" for t in element.iter(f"{W}t"))


def _cap(text: str) -> str:
    return text if len(text) <= _TEXT_CAP else text[: _TEXT_CAP - 1] + "…"


def _is_heading(paragraph: Any) -> bool:
    style = paragraph.find(f"{W}pPr/{W}pStyle")
    if style is not None and re.match(r"(heading|title)", style.get(f"{W}val", ""), re.I):
        return True
    return paragraph.find(f"{W}pPr/{W}outlineLvl") is not None


def _threads(pkg: Package) -> tuple[list[Any], dict[str, dict[str, Any]]]:
    """The comments, and for the id of each comment's last paragraph what
    `commentsExtended` says of it: the first comment of its thread (`root`, its own id for a
    first comment) and whether it is `done`."""
    comments = pkg.existing(COMMENTS)
    extended = pkg.existing(COMMENTS_EX)
    found = list(comments.iter(f"{W}comment")) if comments is not None else []
    known = {_last_para_id(comment) for comment in found} - {""}
    entries = {
        ex.get(f"{W15}paraId", ""): ex
        for ex in (extended if extended is not None else ())
        if ex.tag == f"{W15}commentEx"
    }
    threads = {}
    for para_id, entry in entries.items():
        # A reply can be stored before the comment it answers, or answer another reply.
        root, seen = para_id, {para_id}
        while (above := entries.get(root)) is not None:
            parent = above.get(f"{W15}paraIdParent", "")
            if parent not in known or parent in seen:
                break
            seen.add(parent)
            root = parent
        threads[para_id] = {
            "root": root,
            "done": entry.get(f"{W15}done", "0").strip().lower() in ("1", "true", "on"),
        }
    return found, threads


def _last_para_id(comment: Any) -> str:
    paragraphs = comment.findall(f"{W}p")
    return paragraphs[-1].get(f"{W14}paraId", "") if paragraphs else ""


def _listed(revision: Revision, under: str) -> dict[str, object]:
    return {
        "id": revision.id,
        "kind": revision.kind,
        **({"of": revision.of} if revision.of != TEXT else {}),
        **({"part": revision.part} if revision.part else {}),
        "author": revision.author,
        "date": revision.element.get(f"{W}date", ""),
        "text": _cap(revision.text),
        "under": under,
    }


def _inserted_in(change: Revision) -> tuple[Any, str] | None:
    """The paragraph and author shared by an inserted end and its text."""
    if change.kind == "insert":
        paragraph = next(change.element.iterancestors(f"{W}p"), None)
        if paragraph is not None:
            return paragraph, change.author
    return None


def read_review(data: bytes) -> dict[str, Any]:
    pkg = Package(data)
    changes: list[dict[str, object]] = []
    anchors: dict[str, list[str]] = {}
    listed = {
        revision.element: revision for revision in revisions(pkg) if revision.original is None
    }
    for _, root in pkg.stories():
        open_ranges: set[str] = set()
        heading = ""
        end: tuple[Any, str] | None = None
        for el in root.iter():
            if el.tag == f"{W}p" and _is_heading(el):
                heading = _text(el)
            elif el in listed:
                change = listed[el]
                # Word stores the end in the paragraph properties, before the text.
                # List the inserted text first so rejecting it leaves no join to make.
                if end is not None and change.of == TEXT and _inserted_in(change) == end:
                    changes.insert(-1, _listed(change, heading))
                else:
                    changes.append(_listed(change, heading))
                    end = _inserted_in(change) if change.of == MARK else None
            elif el.tag == f"{W}commentRangeStart":
                open_ranges.add(el.get(f"{W}id", ""))
            elif el.tag == f"{W}commentRangeEnd":
                open_ranges.discard(el.get(f"{W}id", ""))
            elif el.tag == f"{W}t" or (el.tag in SYMBOLS and el.getparent().tag == f"{W}r"):
                for comment_id in open_ranges:
                    anchors.setdefault(comment_id, []).append(SYMBOLS.get(el.tag, el.text or ""))

    comments, threads = _threads(pkg)
    items: list[dict[str, Any]] = []
    by_para: dict[str, dict[str, Any]] = {}
    for comment in comments:
        comment_id = comment.get(f"{W}id", "")
        para_id = _last_para_id(comment)
        thread = threads.get(para_id, {})
        item: dict[str, Any] = {
            "id": comment_id,
            "author": comment.get(f"{W}author", ""),
            "initials": comment.get(f"{W}initials", ""),
            "date": comment.get(f"{W}date", ""),
            "text": "\n".join(_text(p) for p in comment.findall(f"{W}p")),
            "anchor": _cap("".join(anchors.get(comment_id, []))),
            "done": thread.get("done", False),
            "replies": [],
        }
        items.append(item)
        # Classic comments lack paragraph IDs. An empty key would link unrelated comments.
        if para_id and thread.get("root", para_id) == para_id:
            by_para[para_id] = item
    first = []
    for comment, item in zip(comments, items, strict=True):
        para_id = _last_para_id(comment)
        parent = by_para.get(threads.get(para_id, {}).get("root", ""), item)
        if parent is item:
            first.append(item)
        else:
            del item["anchor"], item["replies"]
            parent["replies"].append(item)
    others = other_changes(pkg)
    return {
        "changes": changes,
        "other_changes": sum(others.values()),
        **(
            {"other_kinds": [f"{n} {what}{place(part)}" for (part, what), n in others.items()]}
            if others
            else {}
        ),
        "comments": first,
    }


def _comment_ids(pkg: Package) -> Iterator[int]:
    return unused_ids(*(r for r in (pkg.document, pkg.existing(COMMENTS)) if r is not None))


def _new_para_id(pkg: Package, comments: Any) -> str:
    used = {e.get(f"{W14}paraId") for root in (pkg.document, comments) for e in root.iter(f"{W}p")}
    while True:
        # Word requires paragraph ids below 0x80000000.
        candidate = f"{secrets.randbelow(0x7FFFFFFF) + 1:08X}"
        if candidate not in used:
            return candidate


def _anchor_words(document: Any, words: str) -> tuple[Any, int, int]:
    """The paragraph that holds `words`, and which of its characters they are."""
    words = line_breaks(words)
    read = [(p, read_paragraph(p)) for p in document.iter(f"{W}p")]
    found = [
        (p, paragraph, at.start(), at.start() + len(words))
        for p, paragraph in read
        for at in re.finditer(f"(?={re.escape(words)})", paragraph.text)
    ]
    if not found and (wanted := _norm(words)[0].strip()):
        # Read shows a tab as a space, and a caller may type a straight quote for a curly one.
        for p, paragraph in read:
            text, places = _norm(paragraph.text)
            found += [
                (p, paragraph, *_span(paragraph.text, places, at.start(), at.start() + len(wanted)))
                for at in re.finditer(f"(?={re.escape(wanted)})", text)
            ]
    if len(found) != 1:
        raise ValueError(
            f"the words to comment on appear {len(found)} times in the document; "
            "give a longer passage that appears exactly once"
        )
    p, _, start, end = found[0]
    return p, start, end


def _comment_element(comment_id: int, author: str, text: str, para_id: str) -> Any:
    initials = "".join(part[0] for part in author.split()[:2]).upper() or "?"
    comment = etree.Element(f"{W}comment")
    comment.set(f"{W}id", str(comment_id))
    comment.set(f"{W}author", author)
    comment.set(f"{W}date", datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    comment.set(f"{W}initials", initials)
    for i, line in enumerate(text.split("\n")):
        p = etree.SubElement(comment, f"{W}p")
        if i == len(text.split("\n")) - 1:
            p.set(f"{W14}paraId", para_id)
        t = etree.SubElement(etree.SubElement(p, f"{W}r"), f"{W}t")
        t.text = line
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return comment


def _reference_run(comment_id: int) -> Any:
    run = etree.Element(f"{W}r")
    etree.SubElement(etree.SubElement(run, f"{W}rPr"), f"{W}rStyle").set(
        f"{W}val", "CommentReference"
    )
    etree.SubElement(run, f"{W}commentReference").set(f"{W}id", str(comment_id))
    return run


def _declaring_w14(pkg: Package, root: Any) -> Any:
    """The comments part with `w14` declared and marked ignorable, as Word
    writes it, so paragraph ids added to it are valid. lxml cannot add a
    namespace to an existing element, so the root is rebuilt."""
    if root.nsmap.get("w14") == W14_NS and "w14" in root.get(f"{{{MC_NS}}}Ignorable", "").split():
        return root
    nsmap = {**root.nsmap, "w14": W14_NS, "mc": MC_NS}
    rebuilt = etree.Element(root.tag, nsmap=nsmap, attrib=dict(root.attrib))
    rebuilt.extend(list(root))
    ignorable = root.get(f"{{{MC_NS}}}Ignorable", "").split()
    rebuilt.set(f"{{{MC_NS}}}Ignorable", " ".join([*ignorable, "w14"]))
    return pkg.replace(root, rebuilt)


def _writable_comments(pkg: Package) -> Any:
    return _declaring_w14(pkg, pkg.part(COMMENTS, f"{W}comments", {"w": W_NS}))


def unused_comment_ids(package: bytes) -> Iterator[int]:
    return _comment_ids(Package(package))


def add_comments(package: bytes, author: str, texts: dict[int, str]) -> bytes:
    """The file with the comments whose places the body already marks. Those the body still
    marks from before stay; one whose place is gone goes with it."""
    pkg = Package(package)
    comments = _writable_comments(pkg)
    placed = {
        mark.get(f"{W}id")
        for _, root in pkg.stories()
        for mark in root.iter(f"{W}commentRangeStart", f"{W}commentReference")
    }
    for comment in comments.findall(f"{W}comment"):
        if comment.get(f"{W}id") not in placed:
            comments.remove(comment)
    for comment_id, text in texts.items():
        para_id = _new_para_id(pkg, comments)
        comments.append(_comment_element(comment_id, author, text, para_id))
    return pkg.to_bytes()


_FIELDS: dict[str, tuple[str, ...]] = {
    "accept": ("change",),
    "reject": ("change",),
    "accept_all": (),
    "reject_all": (),
    "resolve": ("comment",),
    "reopen": ("comment",),
    "reply": ("comment", "text"),
    "comment": ("on", "text"),
}


class _Review:
    """One edit: every operation applied to the parsed parts, then saved once."""

    def __init__(self, data: bytes, author: str) -> None:
        self.pkg = Package(data)
        self.author = author.strip() or "Coscribe"
        self.left: list[tuple[Revision, str]] = []
        self._comments: Any = None
        self._extended: Any = None

    @property
    def comments(self) -> Any:
        if self._comments is None:
            self._comments = _writable_comments(self.pkg)
        return self._comments

    @property
    def extended(self) -> Any:
        if self._extended is None:
            self._extended = self.pkg.part(
                COMMENTS_EX,
                f"{W15}commentsEx",
                {"w15": W15_NS, "mc": MC_NS},
            )
            self._extended.set(f"{{{MC_NS}}}Ignorable", "w15")
        return self._extended

    def _change(self, change_id: str) -> list[Revision]:
        found = [revision for revision in revisions(self.pkg) if revision.id == change_id]
        if not found:
            raise ValueError(f"no tracked change with id {change_id}")
        authors = sorted({revision.author for revision in found})
        if len(authors) > 1:
            raise ValueError(
                f"{len(found)} changes by {', '.join(authors)} share the id {change_id} in this "
                "file, so it does not say which is meant: accept or reject one author's changes "
                "with AcceptTrackedChanges or RejectTrackedChanges"
            )
        return found

    def _comment(self, comment_id: str) -> Any:
        for comment in self.comments.iter(f"{W}comment"):
            if comment.get(f"{W}id") == comment_id:
                return comment
        raise ValueError(f"no comment with id {comment_id}")

    def _para_id(self, comment: Any) -> str:
        """The id of the comment's last paragraph, which threads key on."""
        paragraphs = comment.findall(f"{W}p")
        if not paragraphs:
            paragraphs = [etree.SubElement(comment, f"{W}p")]
        if not paragraphs[-1].get(f"{W14}paraId"):
            paragraphs[-1].set(f"{W14}paraId", _new_para_id(self.pkg, self.comments))
        return str(paragraphs[-1].get(f"{W14}paraId"))

    def _entry(self, para_id: str) -> Any:
        for ex in self.extended.iter(f"{W15}commentEx"):
            if ex.get(f"{W15}paraId") == para_id:
                return ex
        ex = etree.SubElement(self.extended, f"{W15}commentEx")
        ex.set(f"{W15}paraId", para_id)
        ex.set(f"{W15}done", "0")
        return ex

    def _thread(self, comment_id: str) -> list[Any]:
        """The thread's first comment and its replies."""
        comment = self._comment(comment_id)
        comments, threads = _threads(self.pkg)
        roots = {
            c: threads.get(para_id, {}).get("root", para_id)
            for c in comments
            if (para_id := _last_para_id(c))
        }
        root = roots.get(comment)
        if root is None:
            return [comment]
        first = next((c for c in comments if _last_para_id(c) == root), comment)
        return [first, *(c for c in comments if c is not first and roots.get(c) == root)]

    def _add_comment(self, text: str) -> tuple[int, str]:
        if not text.strip():
            raise ValueError("a comment needs text")
        comment_id = next(_comment_ids(self.pkg))
        para_id = _new_para_id(self.pkg, self.comments)
        self.comments.append(_comment_element(comment_id, self.author, text, para_id))
        return comment_id, para_id

    def apply(self, op: dict[str, Any]) -> str:
        kind = op.get("op")
        if str(kind) in _FIELDS:
            refuse_unknown_fields(op, {"op", *_FIELDS[str(kind)]}, str(kind))
        if kind in ("accept", "reject"):
            change_id = str(op.get("change", ""))
            _, left = settle(self.pkg, self._change(change_id), kind == "accept")
            if left:
                raise ValueError(f"change {change_id} can't be {kind}ed here: {left[0][1]}")
            return f"{kind}ed change {change_id}"
        if kind in ("accept_all", "reject_all"):
            count, self.left = settle(self.pkg, revisions(self.pkg), kind == "accept_all", whose="")
            return f"{kind.replace('_all', 'ed')} {count} changes"
        if kind in ("resolve", "reopen"):
            for comment in self._thread(str(op.get("comment", ""))):
                self._entry(self._para_id(comment)).set(
                    f"{W15}done", "1" if kind == "resolve" else "0"
                )
            return f"{'resolved' if kind == 'resolve' else 'reopened'} comment {op.get('comment')}"
        if kind == "reply":
            return self._reply(str(op.get("comment", "")), str(op.get("text", "")))
        if kind == "comment":
            return self._comment_on(str(op.get("on", "")), str(op.get("text", "")))
        raise ValueError(
            f"unknown op {kind!r}: use accept, reject, accept_all, reject_all, "
            "reply, resolve, reopen or comment"
        )

    def _reply(self, parent_id: str, text: str) -> str:
        root = self._thread(parent_id)[0]
        root_id = root.get(f"{W}id")
        root_para = self._para_id(root)
        self._entry(root_para)
        comment_id, para_id = self._add_comment(text)
        self._entry(para_id).set(f"{W15}paraIdParent", root_para)
        marks = {
            el.tag: el
            for el in self.pkg.document.iter(*_COMMENT_MARKS, f"{W}commentReference")
            if el.get(f"{W}id") == root_id
        }
        for tag in _COMMENT_MARKS:
            if tag in marks:
                mark = etree.Element(tag)
                mark.set(f"{W}id", str(comment_id))
                marks[tag].addnext(mark)
        reference = marks.get(f"{W}commentReference")
        if reference is not None and reference.getparent().tag == f"{W}r":
            reference.getparent().addnext(_reference_run(comment_id))
        return f"replied to comment {root_id} as comment {comment_id}"

    def _comment_on(self, words: str, text: str) -> str:
        if not words:
            raise ValueError('a new comment needs "on": the words it is about')
        paragraph, begin, stop = _anchor_words(self.pkg.document, words)
        content = paragraph_items(paragraph)
        runs = own_runs(read_paragraph(paragraph).characters[begin:stop])
        comment_id, para_id = self._add_comment(text)
        self._entry(para_id)
        start = etree.Element(f"{W}commentRangeStart")
        start.set(f"{W}id", str(comment_id))
        runs[0].addprevious(start)
        end = etree.Element(f"{W}commentRangeEnd")
        end.set(f"{W}id", str(comment_id))
        runs[-1].addnext(end)
        reference = _reference_run(comment_id)
        end.addnext(reference)
        marks = [start, end, reference[-1]]
        placed = {o.element: o.at for o in read_paragraph(paragraph).objects}
        if (placed[start], placed[end]) != (begin, stop) or content != paragraph_items(
            paragraph, without=marks
        ):
            raise ValueError("the comment cannot be put on exactly these words")
        return f"added comment {comment_id}"


def edit_review(
    data: bytes, operations: list[dict[str, Any]], author: str
) -> tuple[Package, list[str], list[tuple[Revision, str]]]:
    """The file with every operation applied, in order, what each did, and the changes that
    could not be settled; any failure raises, so nothing is half done."""
    if not operations:
        raise ValueError("operations is empty")
    review = _Review(data, author)
    done = []
    for i, op in enumerate(operations):
        try:
            done.append(review.apply(op))
        except ValueError as exc:
            raise ValueError(f"operation {i + 1}: {exc}") from exc
    return review.pkg, done, review.left
