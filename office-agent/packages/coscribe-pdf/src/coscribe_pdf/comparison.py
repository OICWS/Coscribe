"""Compare the caller's declared targets with observed PDF differences."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import zip_longest

from .snapshot import PageState, Snapshot, snapshot


@dataclass(frozen=True)
class Scope:
    """One-based physical page and outline numbers. A page edit selects its paint only."""

    pages: frozenset[int] = frozenset()
    annotations: frozenset[int] = frozenset()
    fields: frozenset[str] = frozenset()
    outlines: frozenset[int] = frozenset()
    properties: frozenset[str] = frozenset()


@dataclass
class Comparison:
    requested: list[str] = field(default_factory=list)
    allowed: list[str] = field(default_factory=list)
    collateral: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)


def differences(before: Snapshot, after: Snapshot, scope: Scope) -> Comparison:
    report = Comparison(unverified=sorted(set(before.unverified + after.unverified)))
    targets = (
        {f"page {n}" for n in scope.pages}
        | {f"annotations on page {n}" for n in scope.annotations}
        | {f"outline {n}" for n in scope.outlines}
        | {f"field {name}" for name in scope.fields}
        | {f"property {name}" for name in scope.properties}
    )
    observed: set[str] = set()
    changed: set[str] = set()

    def check(name: str, old: object, new: object, target: str = "") -> None:
        selected = target or name
        if selected in targets and (old is not None or new is not None):
            observed.add(selected)
        if old == new:
            return
        if selected in targets:
            changed.add(selected)
            report.requested.append(name)
        else:
            report.collateral.append(name)

    check("catalog metadata", before.catalog_metadata, after.catalog_metadata)
    check("form settings", before.form_settings, after.form_settings)
    check("optional content", before.optional_content, after.optional_content)
    if len(before.pages) != len(after.pages):
        report.collateral.append("page count")
    elif before.pages != after.pages:
        # Cancel matching positions first. Identical pages left in place are
        # not evidence of movement, even if another copy was edited.
        removed: Counter[PageState] = Counter()
        added: Counter[PageState] = Counter()
        bodies = []
        for old_page, new_page in zip(before.pages, after.pages, strict=True):
            if old_page.paint != new_page.paint:
                bodies.append((old_page.body, new_page.body))
            if old_page != new_page:
                removed[old_page] += 1
                added[new_page] += 1
        if removed == added:
            report.collateral.append("page order")
        elif removed.keys() & added.keys():
            # A page reappeared at a different position. The rest changed,
            # so we cannot distinguish a move plus an edit from a copy.
            report.unverified.append("page order")
        elif len(bodies) > 1:
            # Rewriting every moved page can erase all exact matches. Only
            # accept distinct body anchors that stayed at the same positions.
            anchors = {old for old, new in bodies if old is not None and old == new}
            if len(anchors) != len(bodies):
                report.unverified.append("page order")
    for i, (a, b) in enumerate(zip(before.pages, after.pages, strict=False), 1):
        check(f"page {i}", a.paint, b.paint)
        check(f"actions on page {i}", a.actions, b.actions)
        check(f"tab order on page {i}", a.tabs, b.tabs)
        check(f"geometry on page {i}", a.geometry, b.geometry)
        check(f"label on page {i}", a.label, b.label)
        check(f"other settings of page {i}", a.other, b.other)
        check(f"annotations on page {i}", a.annotations, b.annotations)
        check(f"links on page {i}", a.links, b.links, f"annotations on page {i}")
        # Bucket checks report additions and removals, but miss interleaving.
        if a.annotation_order != b.annotation_order and Counter(a.annotation_order) == Counter(
            b.annotation_order
        ):
            report.collateral.append(f"annotation order on page {i}")
        # Per-field checks below cover additions, removals and within-field order.
        old_order = [w.name for w in a.widgets]
        new_order = [w.name for w in b.widgets]
        if old_order != new_order and Counter(old_order) == Counter(new_order):
            report.collateral.append(f"widget order on page {i}")
        for name in sorted({w.name for w in a.widgets + b.widgets}):
            old_widgets = [w for w in a.widgets if w.name == name]
            new_widgets = [w for w in b.widgets if w.name == name]
            if old_widgets != new_widgets:
                description = f"widget {name} on page {i}"
                if (
                    name in scope.fields
                    and [w.structure for w in old_widgets] == [w.structure for w in new_widgets]
                    and name in before.values
                    and name in after.values
                    and before.values[name] != after.values[name]
                ):
                    report.allowed.append(description)
                else:
                    report.collateral.append(description)
    for i, (old, new) in enumerate(zip_longest(before.outlines, after.outlines), 1):
        check(f"outline {i}", old, new)
    for kind, left, right in (
        ("field", before.fields, after.fields),
        ("destination", before.destinations, after.destinations),
        ("property", before.properties, after.properties),
        ("document", before.catalog, after.catalog),
    ):
        for key in sorted(left.keys() | right.keys()):
            check(f"{kind} {key}", left.get(key), right.get(key))
    report.unchanged = sorted(observed - changed)
    report.unverified.extend(f"missing {t}" for t in sorted(targets - observed))
    report.collateral.sort()
    return report


def compare(before: bytes, after: bytes, scope: Scope) -> Comparison:
    return differences(snapshot(before), snapshot(after), scope)
