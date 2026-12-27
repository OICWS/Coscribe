"""Classify actual differences separately from any writer's planned-value checks."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import groupby
from typing import Any

from .fields import Fields, W, compare_fields
from .text_map import SYMBOLS


@dataclass
class Comparison:
    requested: list[str]
    allowed: list[str]
    collateral: list[str]
    unchanged: list[str]
    unverified: list[str]


def differences(
    before: Fields, after: Fields, selected: set[str], generated: set[str]
) -> Comparison:
    """Compare fields using an already bound scope and independently planned IDs."""
    absent = object()
    changed = {
        k for k in before.keys() | after.keys() if before.get(k, absent) != after.get(k, absent)
    }
    return Comparison(
        requested=sorted(changed & selected),
        allowed=sorted(changed & generated),
        collateral=sorted(changed - selected - generated),
        unchanged=sorted(selected - changed),
        unverified=[],
    )


@dataclass(frozen=True)
class Target:
    """An original paragraph ID or the exact original paragraph text."""

    paragraph_id: str | None = None
    anchor: str | None = None
    field: str = "text"

    def __post_init__(self) -> None:
        if self.field != "text":
            raise ValueError("Unsupported Word paragraph field")
        if (self.paragraph_id is None) == (self.anchor is None):
            raise ValueError("Specify exactly one paragraph ID or anchor")
        value = self.paragraph_id if self.paragraph_id is not None else self.anchor
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Expected a non-empty paragraph ID or anchor")


def _separate_text(node: Any, words: list[str]) -> Any:
    # Preserve run properties, field instructions, revision markup and run boundaries.
    tag, attrs, value, children = node
    if tag == W + "t":
        words.append(value or "")
        value = None
    return tag, attrs, value, tuple(_separate_text(child, words) for child in children)


def anchor_parts(node: Any, inside: str = "") -> Iterator[str]:
    """The same anchor from a live XML paragraph or its verification field."""
    if isinstance(node, tuple):
        tag, _, value, children = node
    else:
        tag, value, children = node.tag, node.text, node
        # The field map has already separated inner text boxes and properties.
        if inside and tag in (W + "p", W + "pPr", W + "sectPr"):
            return
    if tag == W + "t":
        yield value or ""
    elif inside == W + "r" and tag in SYMBOLS:
        # A soft hyphen shows only where a line happens to end.
        yield SYMBOLS[tag].strip("\u00ad")
    else:
        for child in children:
            yield from anchor_parts(child, tag)


_WRAPPERS = {
    W + name for name in ("hyperlink", "fldSimple", "sdt", "sdtContent", "smartTag", "ins", "del")
}
_Span = tuple[Any, ...]


def _span_keys(markup: Any) -> list[_Span | None]:
    """Keep the ancestry of each w:t in the same order as _separate_text."""
    keys: list[_Span | None] = []
    boundary = 0

    def visit(node: Any, context: _Span | None, position: int, inside: str) -> None:
        nonlocal boundary
        tag, attrs, _, children = node
        if tag == W + "t":
            keys.append(None if context is None else (boundary, context))
            return
        if inside == W + "r" and tag not in (W + "rPr", W + "lastRenderedPageBreak"):
            # Text cannot pass a tab, a break, a picture or a field's marker unnoticed.
            boundary += 1
        if context is not None:
            if tag == W + "r":
                properties = next((child for child in children if child[0] == W + "rPr"), None)
                context += (properties,)
            elif tag in _WRAPPERS:
                # Attributes include r:id and w:anchor. Position distinguishes sibling
                # controls whose identities live in child properties such as w:sdtPr.
                context += ((tag, attrs, position),)
            elif tag != W + "p":
                context = None
        for i, child in enumerate(children):
            visit(child, context, i, tag)

    visit(markup, (), 0, "")
    return keys


def _retained(old: str, new: str) -> int:
    """Length of a longest common subsequence, using one row of the table."""
    if old in new or new in old:
        return min(len(old), len(new))
    row = [0] * (len(new) + 1)
    for char in old:
        diagonal = 0
        for i, other in enumerate(new, 1):
            previous = row[i]
            row[i] = diagonal + 1 if char == other else max(row[i - 1], previous)
            diagonal = previous
    return row[-1]


def _restyled(keys: list[_Span | None], old: list[str], new: list[str]) -> bool | None:
    """Return whether retaining the text requires crossing a formatting boundary."""
    spans = []
    nodes = zip(keys, old, new, strict=True)
    for _, group in groupby(nodes, key=lambda node: node[0]):
        _, left, right = zip(*group, strict=True)
        spans.append(("".join(left), "".join(right)))
    if sum(a != b for a, b in spans) < 2:
        return False
    before, after = "".join(old), "".join(new)
    # Bound quadratic work on long paragraphs. An uncertain split cannot pass as clean.
    if len(before) * len(after) > 1_000_000:
        return None
    # A single alignment can spuriously move repeated characters between runs.
    return _retained(before, after) > sum(_retained(a, b) for a, b in spans)


def _identities(fields: Fields) -> dict[str, str | None]:
    prefix = "paragraph ID "
    return {
        key.removeprefix(prefix): value for key, value in fields.items() if key.startswith(prefix)
    }


def compare(original: bytes, candidate: bytes, targets: Iterable[Target] = ()) -> Comparison:
    """Bind text targets to the original. Never grant scope to a replacement paragraph."""
    before, after = compare_fields(original, candidate)
    selected: set[str] = set()
    gaps = []
    ids = _identities(before)
    saved = _identities(after)
    # Hexadecimal IDs differing only in case still identify the same paragraph.
    old_counts = Counter(v.upper() for v in ids.values() if v is not None)
    counts = Counter(v.upper() for v in saved.values() if v is not None)
    by_id: dict[str, list[str]] = defaultdict(list)
    by_text: dict[str, list[str]] = defaultdict(list)
    targets = tuple(targets)
    need_text = any(target.anchor is not None for target in targets)
    for i, identity in ids.items():
        if identity is not None:
            by_id[identity].append(i)
        if need_text:
            by_text["".join(anchor_parts(before[f"paragraph {i}"]))].append(i)

    bound: set[str] = set()
    for number, target in enumerate(targets, 1):
        matches = (
            by_text[target.anchor]
            if target.anchor is not None
            else by_id[target.paragraph_id or ""]
        )
        if len(matches) != 1:
            gaps.append(f"Missing or ambiguous paragraph at target {number}")
            continue
        index = matches[0]
        identity = ids[index]
        if (
            index not in saved
            or saved[index] != identity
            or (
                identity is not None
                and (old_counts[identity.upper()] != 1 or counts[identity.upper()] != 1)
            )
            or (identity is None and before["body structure"] != after["body structure"])
        ):
            gaps.append(f"Unverified paragraph identity at target {number}")
            continue
        bound.add(index)

    for index in bound:
        key = f"paragraph {index}"
        old_words: list[str] = []
        new_words: list[str] = []
        old_markup = _separate_text(before[key], old_words)
        new_markup = _separate_text(after[key], new_words)
        before[key + " text"] = "".join(old_words)
        after[key + " text"] = "".join(new_words)
        keys = _span_keys(old_markup)
        uncertain = None in keys
        if old_markup != new_markup:
            uncertain |= None in _span_keys(new_markup)
        elif before[key + " text"] != after[key + " text"]:
            moved = _restyled(keys, old_words, new_words)
            uncertain |= moved is None
            if not moved:
                before[key], after[key] = old_markup, new_markup
        if uncertain:
            gaps.append(f"Unverified run formatting in {key}")
        selected.add(key + " text")
    report = differences(before, after, selected, set())
    report.unverified = sorted(gaps)
    return report
