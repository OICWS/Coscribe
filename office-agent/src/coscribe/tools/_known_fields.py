"""Refusing a field that a tool does not read, wherever a call nests an object. A dropped field
is a part of the edit that silently does not happen, or happens somewhere else."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any


def refuse_unknown_fields(given: Mapping[str, Any], known: Collection[str], where: str) -> None:
    if unknown := [str(field) for field in given if field not in known]:
        raise ValueError(
            f"{where}: nothing was written, because there is no field "
            f"{', '.join(map(repr, unknown))} here. The fields are {', '.join(sorted(known))}."
        )
