"""Take the layers of inserted pages along, each as visible as it was in its own document.

A page only names its layers. Whether one shows by default is in the catalog of its document, and
a layer the new document's catalog does not list is drawn."""

from __future__ import annotations

from typing import Any

from .page_resources import value

_REFUSED = (
    "PDF save refused: an inserted page has layers whose visibility this document can't keep. "
    "Insert a copy with its layers flattened instead."
)
# These lead from a page or an annotation to other pages, never to what is drawn. Anywhere else
# the same words can be names a PDF maker chose, such as a layer called /A.
_ELSEWHERE = {"/Parent", "/Annots", "/P", "/Popup", "/IRT", "/Dest", "/A", "/AA", "/B"}


def _key(ref: Any) -> tuple[int, int]:
    return ref.idnum, ref.generation


def _named(page: Any) -> set[tuple[int, int]]:
    """Every indirect object the page can draw with: a layer is one of them."""
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

    found: set[tuple[int, int]] = set()
    drawn = [page, *(ref.get_object() for ref in list.__iter__(value(page, "/Annots", [])))]
    pending: list[Any] = [
        holder.raw_get(k) for holder in drawn for k in holder if k not in _ELSEWHERE
    ]
    while pending:
        item = pending.pop()
        if isinstance(item, IndirectObject):
            if _key(item) in found:
                continue
            found.add(_key(item))
            item = item.get_object()
        if isinstance(item, DictionaryObject):
            pending.extend(item.raw_get(k) for k in item)
        elif isinstance(item, ArrayObject):
            pending.extend(list.__iter__(item))
    return found


def _refs(holder: Any, key: str) -> list[Any]:
    from pypdf.generic import IndirectObject

    listed = holder[key] if key in holder else []
    return [ref for ref in list.__iter__(listed) if isinstance(ref, IndirectObject)]


def _in_order(order: Any) -> list[Any]:
    """The layers a panel lists, without the headings and nesting around them."""
    from pypdf.generic import ArrayObject, IndirectObject

    found: list[Any] = []
    for item in list.__iter__(order):
        if isinstance(item, IndirectObject) and not isinstance(item.get_object(), ArrayObject):
            found.append(item)
        elif isinstance(item.get_object(), ArrayObject):
            found.extend(_in_order(item.get_object()))
    return found


def _append(holder: Any, key: str, items: list[Any]) -> None:
    from pypdf.generic import ArrayObject, NameObject

    if items:
        present = list.__iter__(holder[key]) if key in holder else ()
        holder[NameObject(key)] = ArrayObject([*present, *items])


def carry_layers(writer: Any, order: list[Any]) -> bool:
    """Register the layers of inserted pages (already added to `writer`) in its catalog."""
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject

    sources: dict[int, list[Any]] = {}
    for page in order:
        if page.pdf is not writer:
            sources.setdefault(id(page.pdf), []).append(page)
    carried = False
    for pages in sources.values():
        root = pages[0].pdf.trailer["/Root"]
        if "/OCProperties" not in root:
            continue
        theirs = root["/OCProperties"]
        drawn = set().union(*map(_named, pages))
        groups = [ref for ref in _refs(theirs, "/OCGs") if _key(ref) in drawn]
        if not groups:
            continue
        keys = {_key(ref) for ref in groups}
        source = theirs["/D"] if "/D" in theirs else DictionaryObject()
        catalog = writer.root_object
        if "/OCProperties" not in catalog:
            catalog[NameObject("/OCProperties")] = DictionaryObject()
        ours = catalog["/OCProperties"]
        if "/D" not in ours:
            ours[NameObject("/D")] = DictionaryObject()
        target = ours["/D"]
        # An intent other than viewing makes a reader ignore the states of other layers.
        if any(value(d, "/Intent", "/View") != "/View" for d in (source, target)):
            raise ValueError(_REFUSED)

        def ours_of(
            refs: list[Any], keys: set[tuple[int, int]] = keys, writer: Any = writer
        ) -> list[Any]:
            return [ref.clone(writer) for ref in refs if _key(ref) in keys]

        base_off = value(source, "/BaseState") == "/OFF"
        listed = {_key(ref) for ref in _refs(source, "/ON" if base_off else "/OFF")}
        hidden = [ref for ref in groups if (_key(ref) in listed) != base_off]
        shown = [ref for ref in groups if ref not in hidden]
        _append(ours, "/OCGs", ours_of(groups))
        _append(target, "/OFF", ours_of(hidden))
        _append(target, "/ON", ours_of(shown))
        _append(target, "/Locked", ours_of(_refs(source, "/Locked")))
        if "/Order" in source:
            _append(target, "/Order", ours_of(_in_order(source["/Order"])))
        alternatives = [
            ArrayObject(ours_of(_in_order(group.get_object())))
            for group in list.__iter__(value(source, "/RBGroups", []))
        ]
        _append(target, "/RBGroups", [group for group in alternatives if group])
        for ref in list.__iter__(value(source, "/AS", [])):
            # Switches a layer by itself when the page is viewed or printed.
            usage = ref.get_object()
            affected = ours_of(_refs(usage, "/OCGs"))
            if affected:
                rule = DictionaryObject(
                    {NameObject(k): usage[k] for k in ("/Event", "/Category") if k in usage}
                )
                rule[NameObject("/OCGs")] = ArrayObject(affected)
                _append(target, "/AS", [rule])
        carried = True
    return carried
