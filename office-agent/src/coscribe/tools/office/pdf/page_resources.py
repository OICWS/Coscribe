"""Everything a page draws through: its own resources and those of the forms nested in them."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any


def value(holder: Any, key: str, default: Any = None) -> Any:
    """The entry itself: `get` on a pypdf dictionary gives the reference when it is indirect."""
    return holder[key] if key in holder else default


def drawn_objects(page: Any) -> Iterator[Any]:
    """The page, then each image and form it can draw, once, however deep forms nest."""
    pending, seen = [page], {id(page)}
    while pending:
        holder = pending.pop()
        yield holder
        resources = value(holder, "/Resources", {})
        nested = value(resources, "/XObject", {})
        for ref in nested.values():
            item = ref.get_object()
            if hasattr(item, "get") and id(item) not in seen:
                seen.add(id(item))
                pending.append(item)
