"""Take the tags of inserted pages along: headings, reading order, tables, picture descriptions.

A page's content only numbers its marked parts. What each part is lives in the structure tree of
its document, so the branches that belong to the page are copied into this document's tree."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from .page_resources import drawn_objects, value

_REFUSED = (
    "PDF save refused: the tags of these pages (reading order, headings, picture "
    "descriptions) can't be kept with them: "
)
_COPIED = ("/T", "/Lang", "/Alt", "/E", "/ActualText", "/R")
# Roles that only group what is in them, so another page's branch can stand among it.
_GROUPS = {"/Document", "/DocumentFragment", "/Part", "/Art", "/Sect", "/Div", "/NonStruct"}
_KNOWN = {*_COPIED, "/Type", "/S", "/P", "/Pg", "/K", "/A", "/C", "/ID", "/Ref"}


def _pairs(tree: Any, leaf: str) -> Iterator[tuple[Any, Any]]:
    """The entries of a number tree (`/Nums`) or name tree (`/Names`), whatever its levels."""
    pending, seen = [tree], set()
    while pending:
        node = pending.pop().get_object()
        if id(node) in seen:
            raise ValueError("an index of the tags leads back to itself")
        seen.add(id(node))
        pending.extend(node["/Kids"] if "/Kids" in node else [])
        items = iter(list.__iter__(node[leaf]) if leaf in node else ())
        yield from zip(items, items, strict=True)


def _kids(node: Any) -> list[Any]:
    from pypdf.generic import ArrayObject

    if "/K" not in node:
        return []
    kids = node["/K"]
    return list(list.__iter__(kids)) if isinstance(kids, ArrayObject) else [node.raw_get("/K")]


def _is_element(kid: Any) -> bool:
    from pypdf.generic import DictionaryObject

    return isinstance(kid, DictionaryObject) and "/S" in kid


def _page_ref(node: Any, inherited: Any) -> Any:
    return node.raw_get("/Pg") if "/Pg" in node else inherited


def _direct(item: Any) -> Any:
    """Attributes copied whole: they hold values, not references to anything on a page."""
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, StreamObject

    item = item.get_object()
    if isinstance(item, StreamObject):
        raise ValueError("they hold data in a form this can't copy")
    if isinstance(item, ArrayObject):
        return ArrayObject(_direct(each) for each in list.__iter__(item))
    if isinstance(item, DictionaryObject):
        return DictionaryObject({NameObject(k): _direct(item.raw_get(k)) for k in item})
    return item


class _Tree:
    """This document's structure tree, made when it has none."""

    def __init__(self, writer: Any) -> None:
        from pypdf.generic import DictionaryObject, IndirectObject, NameObject

        self.writer = writer
        root = writer.root_object
        self.made = "/StructTreeRoot" not in root
        if self.made:
            tree = DictionaryObject({NameObject("/Type"): NameObject("/StructTreeRoot")})
            self.ref = writer._add_object(tree)
        else:
            self.ref = root.raw_get("/StructTreeRoot")
            if not isinstance(self.ref, IndirectObject):
                self.ref = root[NameObject("/StructTreeRoot")] = writer._add_object(self.ref)
        self.tree = self.ref.get_object()
        self.parents = dict(_pairs(value(self.tree, "/ParentTree", DictionaryObject()), "/Nums"))
        self.ids = dict(_pairs(value(self.tree, "/IDTree", DictionaryObject()), "/Names"))
        self.next_key = max(
            [int(value(self.tree, "/ParentTreeNextKey", 0)), *(int(k) + 1 for k in self.parents)]
        )
        if "/RoleMap" not in self.tree:
            self.tree[NameObject("/RoleMap")] = DictionaryObject()
        self.roles = self.tree["/RoleMap"]

    def own(self, holder: Any, name: str, entry: Any) -> None:
        from pypdf.generic import NameObject, NumberObject

        holder[NameObject(name)] = NumberObject(self.next_key)
        self.parents[NumberObject(self.next_key)] = entry
        self.next_key += 1

    def role(self, name: Any, theirs: Any) -> Any:
        """The name to use here for a role of the other document, meaning what it meant there."""
        from pypdf.generic import NameObject

        chain, step = [], name
        while step in theirs and step not in chain:
            chain.append(step)
            step = theirs[step]
        meaning = NameObject(step)
        if not chain and name not in self.roles:
            return name
        new, count = name, 1
        while new in self.roles and self.roles[new] != meaning:
            new, count = NameObject(f"{name}_{count}"), count + 1
        self.roles[NameObject(new)] = meaning
        return NameObject(new)

    def save(self) -> None:
        from pypdf.generic import (
            ArrayObject,
            BooleanObject,
            DictionaryObject,
            NameObject,
            NumberObject,
        )

        if self.made:
            root = self.writer.root_object
            root[NameObject("/StructTreeRoot")] = self.ref
            root[NameObject("/MarkInfo")] = DictionaryObject(
                {NameObject("/Marked"): BooleanObject(True)}
            )
        nums = ArrayObject(v for key in sorted(self.parents) for v in (key, self.parents[key]))
        self.tree[NameObject("/ParentTree")] = self.writer._add_object(
            DictionaryObject({NameObject("/Nums"): nums})
        )
        self.tree[NameObject("/ParentTreeNextKey")] = NumberObject(self.next_key)
        if self.ids:
            names = ArrayObject(v for key in sorted(self.ids) for v in (key, self.ids[key]))
            self.tree[NameObject("/IDTree")] = self.writer._add_object(
                DictionaryObject({NameObject("/Names"): names})
            )


class _Branches:
    """The branches of one document's tree that belong to its inserted pages, copied."""

    def __init__(self, here: _Tree, pages: dict[Any, Any], source: Any, owned: set[int]) -> None:
        self.here = here
        self.pages = pages  # the source page's reference -> the inserted page
        self.owned = owned
        self.source = source.trailer["/Root"]
        self.tree = self.source["/StructTreeRoot"]
        self.their_roles = self.tree["/RoleMap"] if "/RoleMap" in self.tree else {}
        self.classes = self.tree["/ClassMap"] if "/ClassMap" in self.tree else {}
        # What holds marked parts, an inserted page or a form it draws, and the owner of each.
        self.parts: dict[int, tuple[Any, dict[int, Any]]] = {}
        self.copies: dict[int, Any] = {}
        self.ids: dict[Any, Any] = {}
        self.their_ids: set[Any] = set()
        self.attributes: list[Any] = []
        self.references: list[tuple[Any, list[Any]]] = []
        self.active: set[int] = set()

    def copy(self) -> list[Any]:
        from pypdf.generic import ArrayObject, NameObject, NullObject

        tops = [top for kid in _kids(self.tree) if (top := self._element(kid, None)) is not None]
        for top in tops:
            element = top.get_object()
            element[NameObject("/P")] = self.here.ref
            language = value(self.source, "/Lang")
            if language and "/Lang" not in element:
                element[NameObject("/Lang")] = language
        for attribute in self.attributes:
            if "/Headers" in attribute:
                # A name that meant nothing there must not start to mean something here.
                names = [name for name in attribute["/Headers"] if name in self.their_ids]
                if not self.ids.keys() >= set(names):
                    raise ValueError("a table cell's header is on a page that does not go with it")
                attribute[NameObject("/Headers")] = ArrayObject(self.ids[name] for name in names)
        for element, targets in self.references:
            theirs = [id(target.get_object()) for target in targets]
            if not self.copies.keys() >= set(theirs):
                raise ValueError("a part refers to one on a page that does not go with it")
            element[NameObject("/Ref")] = ArrayObject(self.copies[target] for target in theirs)
        for holder, parts in self.parts.values():
            entries = ArrayObject(parts.get(i, NullObject()) for i in range(max(parts) + 1))
            self._own_object(holder, self.here.writer._add_object(entries), "/StructParents")
        return tops

    def _element(self, ref: Any, page: Any) -> Any:
        """A copy of the element with only what is on the inserted pages, None when that is
        nothing."""
        from pypdf.generic import ArrayObject, NameObject

        node = ref.get_object()
        if not _is_element(node) or id(node) in self.active:
            raise ValueError("the structure tree is damaged")
        self.active.add(id(node))
        if "/ID" in node:
            self.their_ids.add(node["/ID"])
        page = _page_ref(node, page)
        kids, owners = ArrayObject(), []
        for kid in _kids(node):
            if _is_element(kid.get_object()):
                copied = self._element(kid, page)
                if copied is not None:
                    kids.append(copied)
            elif (part := self._part(kid.get_object(), page)) is not None:
                kids.append(part[0])
                owners.append(part[1])
        here = "/Pg" in node and page in self.pages
        if not kids and (_kids(node) or not here):
            return None
        element = self._entries(node, kids)
        if here:
            element[NameObject("/Pg")] = self.pages[page].indirect_reference
        self._attributes(node, element)
        copy = self.here.writer._add_object(element)
        self.copies[id(node)] = copy
        for kid in kids:
            if _is_element(kid.get_object()):
                kid.get_object()[NameObject("/P")] = copy
        for own in owners:
            own(copy)
        self._identify(node, element, copy)
        return copy

    def _entries(self, node: Any, kids: Any) -> Any:
        """A new element that says what `node` says of itself."""
        from pypdf.generic import DictionaryObject, NameObject

        if unknown := set(node) - _KNOWN:
            raise ValueError(f"they use {', '.join(sorted(unknown))}")
        element = DictionaryObject({NameObject("/Type"): NameObject("/StructElem")})
        element[NameObject("/S")] = self.here.role(node["/S"], self.their_roles)
        for key in _COPIED:
            if key in node:
                element[NameObject(key)] = node[key]
        if kids:
            element[NameObject("/K")] = kids
        return element

    def _part(self, kid: Any, page: Any) -> tuple[Any, Any] | None:
        """What an element holds itself, a marked part of the page or an object on it, and how to
        record its owner."""
        from pypdf.generic import DictionaryObject, NameObject, NumberObject

        number: Any = kid
        if isinstance(kid, NumberObject):
            pass
        elif isinstance(kid, DictionaryObject) and ("/MCID" in kid or "/Obj" in kid):
            page = _page_ref(kid, page)
            number = value(kid, "/MCID")
        else:
            raise ValueError("the structure tree is damaged")
        if page not in self.pages:
            return None
        inserted = self.pages[page]
        if number is None:
            target = self._object(kid.raw_get("/Obj"), page.get_object(), inserted)
            part = DictionaryObject({NameObject("/Type"): NameObject("/OBJR")})
            part[NameObject("/Obj")] = target
            part[NameObject("/Pg")] = inserted.indirect_reference
            return part, lambda owner: self._own_object(target.get_object(), owner)
        stream = None
        if number is not kid and "/Stm" in kid:
            stream = self._object(kid.raw_get("/Stm"), page.get_object(), inserted)
        holder = inserted if stream is None else stream.get_object()
        parts = self.parts.setdefault(id(holder), (holder, {}))[1]
        if number in parts or number < 0:
            raise ValueError("two tags claim one part of the page")
        parts[number] = None

        def own(owner: Any) -> None:
            parts[number] = owner

        if number is kid:
            return number, own
        part = DictionaryObject({NameObject("/Type"): NameObject("/MCR")})
        part[NameObject("/Pg")] = inserted.indirect_reference
        if stream is not None:
            part[NameObject("/Stm")] = stream
        part[NameObject("/MCID")] = number
        return part, own

    def _object(self, ref: Any, source: Any, inserted: Any) -> Any:
        """Where the object of the source page is on the inserted one."""
        theirs = [item.get_object() for item in list.__iter__(value(source, "/Annots", []))]
        for index, item in enumerate(theirs):
            if item is ref.get_object():
                return list.__getitem__(inserted["/Annots"], index)
        if any(item is ref.get_object() for item in drawn_objects(source)):
            return ref.clone(self.here.writer)
        raise ValueError("they describe an object that is not on the page")

    def _own_object(self, target: Any, owner: Any, key: str = "/StructParent") -> None:
        if id(target) in self.owned:
            raise ValueError("two tags claim one object on the page")
        self.owned.add(id(target))
        self.here.own(target, key, owner)

    def _attributes(self, node: Any, element: Any) -> None:
        """An element's own attributes after those of its classes, which they override."""
        from pypdf.generic import ArrayObject, DictionaryObject, NameObject

        found: list[Any] = []

        def add(entry: Any) -> None:
            for item in entry if isinstance(entry, ArrayObject) else [entry]:
                if isinstance(item := item.get_object(), DictionaryObject):
                    found.append(_direct(item))

        if "/C" in node:
            names = node["/C"] if isinstance(node["/C"], ArrayObject) else [node["/C"]]
            for name in names:
                if name in self.classes:
                    add(self.classes[name])
        if "/A" in node:
            add(node["/A"])
        if found:
            self.attributes.extend(found)
            element[NameObject("/A")] = ArrayObject(found)

    def _identify(self, node: Any, element: Any, copy: Any) -> None:
        from pypdf.generic import ArrayObject, NameObject, TextStringObject

        if "/ID" in node:
            old = node["/ID"]
            new, count = old, 1
            while new in self.here.ids:
                name = old.decode("latin-1") if isinstance(old, bytes) else old
                new, count = TextStringObject(f"{name}-{count}"), count + 1
            self.here.ids[new] = copy
            self.ids[old] = new
            element[NameObject("/ID")] = new
        if "/Ref" in node:
            targets = node["/Ref"]
            many = isinstance(targets, ArrayObject)
            self.references.append((element, list(targets) if many else [targets]))


class _ReadingOrder:
    """Puts the tree in the order of its pages, and new branches where their pages are."""

    def __init__(self, before: dict[Any, int], after: dict[Any, int]) -> None:
        self.before, self.after = before, after
        self.active: set[int] = set()
        # The first and last page each element is on after the change.
        self.spans: dict[int, tuple[int, int]] = {}

    def settle(self, node: Any, page: Any = None) -> tuple[int | None, int | None]:
        """The first page of the node before and after the change, once its kids are in order."""
        from pypdf.generic import ArrayObject, DictionaryObject, NameObject

        if id(node) in self.active:
            raise ValueError("the structure tree is damaged")
        self.active.add(id(node))
        page = _page_ref(node, page)
        places: list[tuple[int | None, int | None]] = []
        spans: list[tuple[int, int]] = []
        kids = _kids(node)
        for ref in kids:
            kid = ref.get_object()
            if _is_element(kid):
                places.append(self.settle(kid, page))
                spans.extend(self._span(kid))
            else:
                on = _page_ref(kid, page) if isinstance(kid, DictionaryObject) else page
                places.append((self.before.get(on), self.after.get(on)))
        if not kids:
            places.append((self.before.get(page), self.after.get(page)))
        old = [b for b, _ in places if b is not None]
        now = [a for _, a in places if a is not None]
        spans.extend((a, a) for a in now)
        if spans:
            self.spans[id(node)] = min(a for a, _ in spans), max(b for _, b in spans)
        # A tree that did not follow the pages had its own reason; its order is left alone.
        if len(kids) > 1 and old == sorted(old):
            last, keyed = -1, []
            for kid, (_, now_on) in zip(kids, places, strict=True):
                # What is on no page stays with what it follows.
                last = last if now_on is None else now_on
                keyed.append((last, kid))
            ordered = [kid for _, kid in sorted(keyed, key=lambda item: item[0])]
            if ordered != kids:
                node[NameObject("/K")] = ArrayObject(ordered)
        return min(old, default=None), min(now, default=None)

    def _span(self, node: Any) -> list[tuple[int, int]]:
        return [self.spans[id(node)]] if id(node) in self.spans else []

    def place(self, node: Any, branches: list[Any], roles: Any) -> None:
        """Puts the new branches of one document under `node`, each where its pages are."""
        old = [b for ref in branches if (b := self.settle(ref.get_object())[0]) is not None]
        # As in `settle`: branches that did not follow their pages stay together, as they were.
        for group in [[ref] for ref in branches] if old == sorted(old) else [branches]:
            self._insert(node, group, roles)

    def _insert(self, node: Any, branches: list[Any], roles: Any) -> None:
        """Puts the branches under `node`, or under the group in it that their pages divide."""
        from pypdf.generic import ArrayObject, NameObject

        news = [ref.get_object() for ref in branches]
        first = min((span[0] for new in news for span in self._span(new)), default=-1)
        while True:
            kids = _kids(node)
            spans = [self._span(kid.get_object()) for kid in kids]
            at = next((i for i, span in enumerate(spans) if span and span[0][0] > first), len(kids))
            around = [
                kid.get_object()
                for kid, span in zip(kids[:at], spans[:at], strict=True)
                if span and span[0][1] > first
            ]
            group = around[-1] if around else None
            if group is None or _standard_role(group, roles) not in _GROUPS:
                break
            node = group
        for new in news:
            new[NameObject("/P")] = node.indirect_reference
        node[NameObject("/K")] = ArrayObject([*kids[:at], *branches, *kids[at:]])


def _forget_owners(page: Any) -> None:
    """The keys an inserted page's objects had point into the other document's tree."""
    holders = [ref.get_object() for ref in page.annotations or []]
    for item in [*holders, *drawn_objects(page)]:
        for key in ("/StructParent", "/StructParents"):
            if key in item:
                del item[key]


def _standard_role(node: Any, roles: Any) -> Any:
    role, seen = node["/S"], set()
    while role in roles and role not in seen:
        seen.add(role)
        role = roles[role]
    return role


def _host(tree: Any, roles: Any) -> Any:
    """Where the new branches go: under the document element when the tree has just that."""
    kids = _kids(tree)
    if len(kids) == 1 and _is_element(only := kids[0].get_object()):
        if _standard_role(only, roles) == "/Document":
            return only
    return tree


def _carry(writer: Any, order: list[Any], pages: list[Any], reading: _ReadingOrder) -> bool:
    """Copies the tags of the inserted pages into the tree, whose own order is settled."""
    # Pages that other pages part are read apart, so each run of pages gets branches of its own.
    # One source page may also go in twice, and each copy needs its own tags too.
    batches: dict[tuple[int, int, int], tuple[Any, dict[Any, Any]]] = {}
    times: dict[tuple[int, int], int] = {}
    run, last = 0, None
    for page, inserted in zip(order, pages, strict=True):
        run += page.pdf is not last
        last = page.pdf
        if page.pdf is writer:
            continue
        _forget_owners(inserted)
        if "/StructTreeRoot" not in page.pdf.trailer["/Root"]:
            continue
        time = times[run, id(page)] = times.get((run, id(page)), 0) + 1
        batch = batches.setdefault((id(page.pdf), run, time), (page.pdf, {}))
        batch[1][page.indirect_reference] = inserted
        reading.before[inserted.indirect_reference] = page.page_number
    if not any("/K" in s.trailer["/Root"]["/StructTreeRoot"] for s, _ in batches.values()):
        return False
    owned: set[int] = set()
    here = _Tree(writer)
    new = [_Branches(here, chosen, source, owned).copy() for source, chosen in batches.values()]
    if not any(new):
        return False
    host = _host(here.tree, here.roles)
    for branches in new:
        reading.place(host, branches, here.roles)
    here.save()
    return True


def carry_tags(writer: Any, order: list[Any], before: list[Any]) -> bool:
    """Copy the tags of inserted pages (already added to `writer`), and keep the reading order
    of the whole tree in step with the pages. `before` holds the pages' old references."""
    from pypdf.errors import PyPdfError

    pages = list(writer.pages)
    reading = _ReadingOrder(
        {ref: i for i, ref in enumerate(before)},
        {page.indirect_reference: i for i, page in enumerate(pages)},
    )
    try:
        if "/StructTreeRoot" in writer.root_object:
            reading.settle(writer.root_object["/StructTreeRoot"])
        return _carry(writer, order, pages, reading)
    except (AttributeError, LookupError, TypeError, ValueError, RecursionError, PyPdfError) as exc:
        reason = str(exc) if type(exc) is ValueError else "the structure tree is damaged"
        raise ValueError(f"{_REFUSED}{reason}") from exc
