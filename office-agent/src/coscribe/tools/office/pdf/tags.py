"""Subset page-based PDF tags without inferring reading order from paint order."""

from __future__ import annotations

from pathlib import Path
from typing import Any

_UNSAFE = "Cannot safely map this tagged PDF to the selected pages."


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError(_UNSAFE)


def _marked_ids(page: Any) -> set[int]:
    from pypdf.generic import NameObject, NumberObject

    result: set[int] = set()
    stream = page.get_contents()
    if stream is None:
        return result
    for operands, operator in stream.operations:
        if operator not in (b"BDC", b"DP"):
            continue
        props = operands[1].get_object()
        if isinstance(props, NameObject):
            props = page["/Resources"]["/Properties"][props]
        if "/MCID" in props:
            index = props["/MCID"]
            _require(isinstance(index, NumberObject) and index >= 0 and index not in result)
            result.add(index)
    return result


def _parents(tree: Any, pages: list[Any]) -> dict[int, Any]:
    from pypdf.generic import ArrayObject, NullObject, NumberObject

    # Annotations and form XObjects can own keys too. Only accept a number tree
    # accounted for entirely by page content, with no secondary index to repair.
    parent = tree["/ParentTree"]
    _require("/IDTree" not in tree and "/Kids" not in parent and "/Limits" not in parent)
    nums = iter(parent["/Nums"])
    arrays: dict[int, Any] = {}
    for key, value in zip(nums, nums, strict=True):
        _require(isinstance(key, NumberObject) and key >= 0 and key not in arrays)
        entries = value.get_object()
        _require(isinstance(entries, ArrayObject))
        arrays[key] = entries
    _require(len(arrays) == len(pages))
    for page in pages:
        key = page["/StructParents"]
        _require(isinstance(key, NumberObject))
        mapped = {
            i for i, ref in enumerate(arrays[key]) if not isinstance(ref.get_object(), NullObject)
        }
        _require(mapped == _marked_ids(page))
    return arrays


def _subset(pdf: Any, order: list[Any]) -> list[Any]:
    from pypdf.generic import ArrayObject, NameObject, NullObject, NumberObject

    tree = pdf.root_object["/StructTreeRoot"]
    pages = list(pdf.pages)
    arrays = _parents(tree, pages)
    keys = {p.indirect_reference: p["/StructParents"] for p in pages}
    _require(len(set(keys.values())) == len(pages))
    retained = [keys[p.indirect_reference] for p in order]
    keep = set(retained)
    visited: set[int] = set()
    mapped: set[tuple[int, int]] = set()

    def visit(node: Any, page: Any) -> list[Any]:
        _require(id(node) not in visited and "/Ref" not in node)
        visited.add(id(node))
        page = node.get("/Pg", page)
        _require(page is None or page in keys)
        kids = node["/K"]
        children = kids if isinstance(kids, ArrayObject) else [kids]
        _require(bool(children))
        survivors = ArrayObject()
        logical: list[Any] = []
        for ref in children:
            child = ref.get_object()
            if isinstance(child, NumberObject):
                key = keys[page]
                _require(0 <= child < len(arrays[key]) and (key, child) not in mapped)
                _require(arrays[key][child].get_object() is node)
                mapped.add((key, child))
                if key in keep:
                    logical.append((key, child))
                    survivors.append(ref)
            else:
                _require(child.get("/P") == node.indirect_reference and "/S" in child)
                branch = visit(child, page)
                if branch:
                    logical.append((child["/S"], branch))
                    survivors.append(ref)
        if survivors and len(survivors) != len(children):
            node[NameObject("/K")] = survivors
        # A surviving descendant with an explicit page can outlive its parent's page.
        if survivors and "/Pg" in node and keys[page] not in keep:
            del node["/Pg"]
        return logical

    logical = visit(tree, None)
    _require(bool(logical))
    for key, entries in arrays.items():
        for i, ref in enumerate(entries):
            _require(isinstance(ref.get_object(), NullObject) or (key, i) in mapped)
    if len(keep) < len(pages):
        tree["/ParentTree"][NameObject("/Nums")] = ArrayObject(
            item for key in sorted(keep) for item in (NumberObject(key), arrays[key])
        )
    return [retained, logical]


def _page_tags(pdf: Any, order: list[Any]) -> list[Any]:
    from pypdf.errors import PyPdfError

    try:
        return _subset(pdf, order)
    except (AttributeError, LookupError, TypeError, ValueError, RecursionError, PyPdfError) as exc:
        raise ValueError(_UNSAFE) from exc


def prune_tags(writer: Any, order: list[Any]) -> list[Any] | None:
    if "/StructTreeRoot" not in writer.root_object:
        return None
    if {id(p) for p in writer.pages} <= {id(p) for p in order}:
        return None
    return _page_tags(writer, order)


def verify_tags(target: Path, expected: list[Any] | None) -> None:
    from pypdf import PdfReader

    if expected is not None:
        saved = PdfReader(target)
        if _page_tags(saved, list(saved.pages)) != expected:
            raise ValueError("The tagged PDF reading order changed during export.")
