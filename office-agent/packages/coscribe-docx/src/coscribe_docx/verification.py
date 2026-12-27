"""Check a Word writer's plan against the bytes it actually saved (0084, 0090)."""

from __future__ import annotations

from collections.abc import Mapping, Set
from copy import deepcopy
from io import BytesIO
from typing import TYPE_CHECKING, Any
from zipfile import ZipFile

from .comparison import differences
from .fields import Fields
from .package import W14, W, _parse
from .remainder import unlinked

if TYPE_CHECKING:
    from coscribe_docx_tracks.spans import Plan


def checked_receipt(
    before: Fields,
    after: Fields,
    requested: set[str],
    generated: set[str],
    planned: Fields | None,
    *,
    definitions: Set[str] = frozenset(),
    report_unlinked: bool = False,
) -> dict[str, list[str]]:
    """The app names leftover parts dropped by python-docx. A package edit must retain them."""
    report = differences(before, after, requested, generated)
    leftover = [key for key in report.collateral if report_unlinked and unlinked(key)]
    collateral = set(report.collateral) - set(leftover)
    # A serializer can alter a selected field or omit it. Word's own gallery
    # designs have a bound scope but no in-memory plan for the generated XML.
    if planned is not None:
        missing = object()
        collateral.update(
            k
            for k in requested | generated
            if k not in definitions and planned.get(k, missing) != after.get(k, missing)
        )
    if collateral:
        raise ValueError(
            "Word save refused, collateral changes to " + ", ".join(sorted(collateral)[:12])
        )
    receipt = {
        "requested": report.requested,
        "allowed_consequences": report.allowed,
        "collateral": [],
    }
    if leftover:
        receipt["not_kept"] = leftover
    return receipt


def paragraph_scope(
    document: Any, plans: Mapping[Any, Plan], before: Fields, planned: Fields
) -> tuple[set[str], set[str]]:
    """Bind the edited elements to the same one-based numbers the comparison uses."""
    selected = {f"paragraph {i}" for i, p in enumerate(document.iter(W + "p"), 1) if p in plans}
    generated = {
        key
        for key, value in planned.items()
        if key.startswith("paragraph ID ") and before.get(key) is None and value
    }
    return selected, generated


def _paragraphs(data: bytes, main: str) -> list[Any]:
    with ZipFile(BytesIO(data)) as package:
        return list(_parse(package.read(main)).iter(W + "p"))


def check_paragraphs(
    original: bytes,
    candidate: bytes,
    main: str,
    document: Any,
    plans: Mapping[Any, Plan],
    *,
    generated_ids: bool = False,
) -> None:
    """A selected paragraph can change only as its text plan and run history predict."""
    before = _paragraphs(original, main)
    saved = _paragraphs(candidate, main)
    if len(before) != len(saved):
        raise ValueError("Word save refused, the number of paragraphs changed.")
    if generated_ids:
        # The app has already checked the generated IDs against its plan.
        for old, new in zip(before, saved, strict=True):
            if old.get(W14 + "paraId") is None:
                new.attrib.pop(W14 + "paraId", None)
    # Verify a nested text box first, then restore it for the check of its outer paragraph.
    for i, element in reversed([*enumerate(document.iter(W + "p"))]):
        if plan := plans.get(element):
            if wrong := plan.check(before[i], saved[i]):
                raise ValueError(f"Word save refused in paragraph {i + 1}: {wrong}")
            saved[i][:] = [deepcopy(child) for child in before[i]]
