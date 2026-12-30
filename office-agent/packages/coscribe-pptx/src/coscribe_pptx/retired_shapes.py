"""Keep existing drawing IDs stable when an object is removed from a page."""

from __future__ import annotations

import re

RETIRED = "data-retired-shape-ids"


def retired_ids(value: str) -> frozenset[int]:
    """An SVG stores only unused numbers, never deleted names or content."""
    ids = set()
    for token in value.split():
        if not re.fullmatch("[1-9][0-9]{0,9}", token) or not 2 <= int(token) <= 4294967295:
            raise ValueError("invalid retired shape ID")
        ids.add(int(token))
    return frozenset(ids)
