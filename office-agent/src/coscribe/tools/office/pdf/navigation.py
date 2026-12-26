"""Keep viewer navigation (page labels, bookmarks, links, the opening page) attached to its pages
when EditPdf moves, inserts or deletes pages."""

from __future__ import annotations

from bisect import bisect_right
from typing import Any

from .page_resources import value


def _label_rules(tree: Any) -> dict[int, Any]:
    """A page-label number tree can have several levels of /Kids above /Nums."""
    rules = {}
    pending = [tree]
    seen: set[int] = set()
    while pending:
        node = pending.pop().get_object()
        if id(node) in seen:
            raise ValueError("Cycle in PDF page labels")
        seen.add(id(node))
        if "/Kids" in node:
            pending.extend(node["/Kids"])
        if "/Nums" in node:
            pairs = iter(node["/Nums"])
            for start, rule in zip(pairs, pairs, strict=True):
                rules[int(start)] = rule.get_object()
    return rules


def _own_rules(root: Any) -> dict[int, Any]:
    """The document's label rules, none when they only count the pages from 1."""
    rules = _label_rules(root["/PageLabels"]) if "/PageLabels" in root else {}
    if list(rules) == [0]:
        rule = rules[0]
        if value(rule, "/S") == "/D" and value(rule, "/St", 1) == 1 and not value(rule, "/P"):
            return {}
    return rules


def _rule_at(rules: dict[int, Any], old: int) -> Any:
    """The rule that gives page `old` the label it has, when a run starts there."""
    from pypdf.generic import DictionaryObject, NameObject, NumberObject

    starts = sorted(rules)
    if not starts or starts[0] != 0:
        raise ValueError("Missing initial PDF page label")
    start = starts[bisect_right(starts, old) - 1]
    rule = DictionaryObject({NameObject(k): rules[start][k] for k in rules[start]})
    if "/S" in rule and old != start:
        counter = rule["/St"] if "/St" in rule else 1
        if not isinstance(counter, int):
            raise ValueError("Invalid PDF page label counter")
        rule[NameObject("/St")] = NumberObject(counter + old - start)
    return rule


def _keep_labels(
    root: Any, rules: dict[int, Any], positions: list[int | None], inserted: dict[int, Any]
) -> None:
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject

    nums = ArrayObject()
    previous = None
    for index, old in enumerate(positions):
        if index in inserted:
            rule = inserted[index]
        elif old is None or not rules:
            # A page of a document without labels is known by its place.
            rule = DictionaryObject({NameObject("/S"): NameObject("/D")})
            rule[NameObject("/St")] = NumberObject(index + 1)
        else:
            if previous is not None and old == previous + 1 and old not in rules:
                previous = old
                continue
            # Restart a split run at its original counter, retaining the prefix and style.
            rule = _rule_at(rules, old)
        nums.extend([NumberObject(index), rule])
        previous = old
    root[NameObject("/PageLabels")] = DictionaryObject({NameObject("/Nums"): nums})


def _local_target(item: Any, names: dict[str, Any]) -> Any:
    if "/Dest" in item:
        dest = item["/Dest"]
    elif "/A" in item and item["/A"].get("/S") == "/GoTo":
        dest = item["/A"]["/D"]
    else:
        return None
    if isinstance(dest, str):
        named = names.get(dest)
        return named.raw_get("/Page") if named else None
    return dest[0] if isinstance(dest, list) and dest else None


def _keep_outline(parent: Any, names: dict[str, Any], removed: set[Any], seen: set[int]) -> int:
    """Prune bottom up. A parent with a lost target can still group live descendants."""
    from pypdf.generic import NameObject, NumberObject

    ref = parent.get("/First")
    last = None
    visible = 0
    while ref is not None:
        item = ref.get_object()
        if id(item) in seen:
            raise ValueError("Cycle in PDF bookmarks")
        seen.add(id(item))
        following = item.get("/Next")
        children = _keep_outline(item, names, removed, seen) if "/First" in item else 0
        if _local_target(item, names) in removed:
            if not children:
                ref = following
                continue
            item.pop("/Dest", None)
            item.pop("/A", None)
        # Keep the actual outline objects, including presentation and destination parameters.
        if last is None:
            parent[NameObject("/First")] = ref
            item.pop("/Prev", None)
        else:
            last.get_object()[NameObject("/Next")] = ref
            item[NameObject("/Prev")] = last
        visible += 1 + max(0, children)
        last = ref
        ref = following

    if last is None:
        parent.pop("/First", None)
        parent.pop("/Last", None)
        parent.pop("/Count", None)
        return 0
    last.get_object().pop("/Next", None)
    parent[NameObject("/Last")] = last
    count = -visible if parent.get("/Count", 0) < 0 else visible
    parent[NameObject("/Count")] = NumberObject(count)
    return count


def _prune_links(order: list[Any], names: dict[str, Any], removed: set[Any]) -> None:
    for page in order:
        annotations = page.annotations
        if not annotations:
            continue
        for index in reversed(range(len(annotations))):
            item = annotations[index].get_object()
            if item.get("/Subtype") == "/Link" and _local_target(item, names) in removed:
                del annotations[index]


def _actions(item: Any) -> list[Any]:
    """The link itself and every action it runs, in order."""
    found = [item]
    pending = [item["/A"]] if "/A" in item else []
    while pending:
        action = pending.pop(0).get_object()
        # Two actions may lead to the same next one, and a damaged file can lead back.
        if any(action is known for known in found):
            continue
        found.append(action)
        following = action["/Next"] if "/Next" in action else []
        pending.extend(following if isinstance(following, list) else [following])
    return found


def pin_inserted_links(writer: Any, order: list[Any]) -> None:
    """Point the named links of inserted pages at their own document's pages.

    A name means something only in the document that defines it. Two documents can use one name
    for different pages, and the writer keeps the first.
    """
    from pypdf.generic import NameObject

    own: set[str] | None = None
    for page in order:
        source = page.pdf
        if source is writer or not page.annotations:
            continue
        kept = {p.indirect_reference for p in order if p.pdf is source}
        for ref in page.annotations:
            item = ref.get_object()
            if item.get("/Subtype") != "/Link":
                continue
            for depth, holder in enumerate(_actions(item)):
                key = "/D" if depth else "/Dest"
                if key not in holder or (depth and holder.get("/S") != "/GoTo"):
                    continue
                name = holder[key]
                if not isinstance(name, str | bytes):
                    continue
                target = source.named_destinations.get(name)
                # pypdf moves the target of a link's first action along with its page, no other.
                if target and depth < 2 and target.raw_get("/Page") in kept:
                    holder[NameObject(key)] = target.dest_array
                    continue
                own = set(writer.named_destinations) if own is None else own
                if name in own or isinstance(name, bytes):
                    raise ValueError(
                        f"PDF save refused: a link on an inserted page goes to {name!r}, which is "
                        "not among the inserted pages, and this document uses that name for "
                        "another page. Insert the page it goes to as well."
                    )


def _prune_extract_destinations(writer: Any, names: dict[str, Any], removed: set[Any]) -> None:
    # Catalog entries can also pull discarded pages and widgets into an extract.
    lost = {name for name, dest in names.items() if dest.raw_get("/Page") in removed}
    if not lost:
        return
    root = writer.root_object
    if "/Dests" in root:
        for name in lost:
            root["/Dests"].pop(name, None)
    if "/Names" in root and "/Dests" in root["/Names"]:
        pairs = writer.get_named_dest_root()
        for index in reversed(range(0, len(pairs), 2)):
            if pairs[index] in lost:
                del pairs[index : index + 2]


def _keep_opening(writer: Any, names: dict[str, Any], removed: set[Any]) -> bool:
    """The page the file opens at stays the same page, or the file opens at its start when that
    page goes; True then."""
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject

    root = writer.root_object
    if "/OpenAction" not in root:
        return False
    opening = root["/OpenAction"]
    key = "/A" if isinstance(opening, DictionaryObject) else "/Dest"
    steps = _actions(DictionaryObject({NameObject(key): opening}))
    lost = 0
    for depth, step in enumerate(steps):
        # The first step wraps the action itself or holds a plain destination.
        if depth == 0 and key == "/A":
            continue
        place = "/D" if depth else "/Dest"
        if place not in step or (depth and value(step, "/S") != "/GoTo"):
            continue
        dest = step[place]
        if isinstance(dest, ArrayObject) and dest and isinstance(dest[0], int):
            # A page given by its number would become whichever page takes that number.
            if not 0 <= dest[0] < len(writer.pages):
                continue
            dest[0] = writer.pages[dest[0]].indirect_reference
        target: Any = None
        if isinstance(dest, ArrayObject) and dest:
            target = list.__getitem__(dest, 0)
        elif isinstance(dest, str) and dest in names:
            target = names[dest].raw_get("/Page")
        lost += target in removed
    if lost and len(steps) > 1 + (key == "/A"):
        raise ValueError(
            "PDF save refused: opening this file goes to a page being removed and then runs other "
            "steps, which can't be kept without it. Keep that page."
        )
    if lost:
        root.pop("/OpenAction")
    return bool(lost)


def keep_navigation(writer: Any, order: list[Any], *, extract: bool = False) -> bool:
    """Use the cloned page objects before the writer detaches and reattaches them. True when the
    page the file opened at is gone."""
    root = writer.root_object
    original = {id(page): index for index, page in enumerate(writer.pages)}
    positions = [original.get(id(page)) for page in order]
    kept = set(positions)
    removed = {p.indirect_reference for i, p in enumerate(writer.pages) if i not in kept}
    own = _own_rules(root)
    if (extract or removed) and "/PageLabels" in root:
        own = _label_rules(root["/PageLabels"])
    inserted: dict[int, Any] = {}
    for index, page in enumerate(order):
        if page.pdf is not writer and (theirs := _own_rules(page.pdf.trailer["/Root"])):
            inserted[index] = _rule_at(theirs, page.pdf.get_page_number(page))
    if own or inserted:
        _keep_labels(root, own, positions, inserted)
    names = (
        writer.named_destinations if extract or "/Outlines" in root or "/OpenAction" in root else {}
    )
    opening_gone = _keep_opening(writer, names, removed)
    if not removed:
        return opening_gone
    if "/Outlines" in root:
        _keep_outline(root["/Outlines"], names, removed, set())
    # Ordinary deletion handles explicit page targets only. Extraction also resolves
    # named links before removing their catalog destinations.
    _prune_links(order, names if extract else {}, removed)
    if extract:
        _prune_extract_destinations(writer, names, removed)
    return opening_gone
