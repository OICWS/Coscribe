"""Changing a PDF the person gave: pages put in, taken out or moved, its document properties, and
CJK text that reads back as the characters on the page."""

from __future__ import annotations

import re
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any

from coscribe_pdf import readable

from .layers import carry_layers
from .navigation import keep_navigation, pin_inserted_links
from .page_resources import drawn_objects, value
from .running_text import apply_running_text, page_label, running_header
from .tags import prune_tags, verify_tags
from .xmp_properties import check_xmp_properties

_PROPERTIES = {
    "title": "/Title",
    "author": "/Author",
    "subject": "/Subject",
    "keywords": "/Keywords",
}
_HEX = rb"<([0-9A-Fa-f]*)>"
_ENTRY = re.compile(r"\D\s*(\d{1,4})\s*$")


def page_numbers(spec: Any, count: int) -> list[int]:
    """ "2", "3-5", "1,4-6" or "" (every page), 1-based, as 0-based indexes in the order given."""
    text = str(spec).strip()
    if not text:
        return list(range(count))
    found: list[int] = []
    for part in text.split(","):
        first, dash, last = part.strip().partition("-")
        try:
            low, high = int(first), int(last if dash else first)
        except ValueError:
            raise ValueError(f"pages {spec!r}: write numbers and ranges like 2 or 3-5") from None
        if not 1 <= low <= high <= count:
            raise ValueError(f"pages {spec!r}: the file has pages 1 to {count}")
        found.extend(range(low - 1, high))
    return found


def _reads_as(value: bytes) -> str:
    try:
        return bytes.fromhex(value.decode()).decode("utf-16-be")
    except (UnicodeDecodeError, ValueError):
        return ""


def _drawn_apart(maps: list[bytes]) -> frozenset[str]:
    """The radicals a typeface draws with a glyph of their own. A PDF maker that shares one glyph
    between ⽬ and 目 leaves only one of them in the map; when both are there, each code reads as
    what it draws."""
    texts: set[str] = set()
    for data in maps:
        for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
            for target in re.findall(rb"<[0-9A-Fa-f]+>\s*" + _HEX, block):
                texts.update(_reads_as(target))
        for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
            for low, high, target in re.findall(
                _HEX + rb"\s*" + _HEX + rb"\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])", block
            ):
                if target.startswith(b"["):
                    for item in re.findall(_HEX, target):
                        texts.update(_reads_as(item))
                    continue
                first = _reads_as(target[1:-1])
                span = min(int(high, 16) - int(low, 16), 0xFFFF)
                if len(first) == 1:
                    top = min(ord(first) + span, 0x10FFFF)
                    texts.update(map(chr, range(ord(first), top + 1)))
    return frozenset(c for c in texts if readable(c) != c and readable(c) in texts)


def _fixed_hex(value: bytes, apart: frozenset[str]) -> bytes:
    if len(value) % 4:
        return value
    try:
        text = bytes.fromhex(value.decode()).decode("utf-16-be")
    except (UnicodeDecodeError, ValueError):
        return value
    fixed = "".join(_ideograph(c, apart) for c in text)
    return value if fixed == text else fixed.encode("utf-16-be").hex().upper().encode()


def _ideograph(char: str, apart: frozenset[str]) -> str:
    return char if char in apart else readable(char)


def _fixed_ranges(block: bytes, apart: frozenset[str]) -> bytes:
    def one(match: re.Match[bytes]) -> bytes:
        low, high, target = match.group(1), match.group(2), match.group(3)
        if target.startswith(b"["):
            return (
                low
                + b" "
                + high
                + b" "
                + re.sub(_HEX, lambda m: b"<" + _fixed_hex(m.group(1), apart) + b">", target)
            )
        start = int(low[1:-1], 16)
        end = int(high[1:-1], 16)
        first = target[1:-1]
        try:
            base = bytes.fromhex(first.decode()).decode("utf-16-be")
        except (UnicodeDecodeError, ValueError):
            return match.group(0)
        if len(base) != 1 or end - start > 0xFF:
            return match.group(0)
        mapped = [chr(ord(base) + i) for i in range(end - start + 1)]
        fixed = [_ideograph(c, apart) for c in mapped]
        if fixed == mapped:
            return match.group(0)
        # A run of radicals is no longer a run once each becomes its ideograph: spelled out.
        items = b" ".join(b"<" + c.encode("utf-16-be").hex().upper().encode() + b">" for c in fixed)
        return low + b" " + high + b" [" + items + b"]"

    return re.sub(rb"(<[0-9A-Fa-f]+>)\s*(<[0-9A-Fa-f]+>)\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])", one, block)


def repaired_cmap(data: bytes, apart: frozenset[str] = frozenset()) -> bytes:
    """A ToUnicode CMap whose targets are the ideographs, not the radicals; the codes the page
    uses (the source side) stay as they are, and so do the radicals in `apart`."""

    def chars(block: re.Match[bytes]) -> bytes:
        body = re.sub(
            rb"(<[0-9A-Fa-f]+>)\s*" + _HEX,
            lambda m: m.group(1) + b" <" + _fixed_hex(m.group(2), apart) + b">",
            block.group(2),
        )
        return block.group(1) + body + block.group(3)

    data = re.sub(rb"(beginbfchar)(.*?)(endbfchar)", chars, data, flags=re.S)
    return re.sub(
        rb"(beginbfrange)(.*?)(endbfrange)",
        lambda b: b.group(1) + _fixed_ranges(b.group(2), apart) + b.group(3),
        data,
        flags=re.S,
    )


def _text_maps(writer: Any) -> Iterator[tuple[str, Any]]:
    """Each font's ToUnicode stream once, with the typeface it belongs to: the fonts of the pages
    and of the forms they draw."""
    seen: set[int] = set()
    for page in writer.pages:
        for holder in drawn_objects(page):
            resources = value(holder, "/Resources", {})
            for ref in value(resources, "/Font", {}).values():
                font = ref.get_object()
                for item in [font, *[d.get_object() for d in value(font, "/DescendantFonts", [])]]:
                    if "/ToUnicode" not in item:
                        continue
                    stream = item["/ToUnicode"]
                    if id(stream) not in seen and hasattr(stream, "get_data"):
                        seen.add(id(stream))
                        yield str(value(font, "/BaseFont", "")).split("+")[-1], stream


def repair_text(writer: Any) -> int:
    """Rewrites each font's ToUnicode map that sends CJK text to radicals; how many it changed."""
    found = [(face, stream, stream.get_data()) for face, stream in _text_maps(writer)]
    # One typeface can be cut into several fonts, each with a part of its characters.
    faces: dict[str, list[bytes]] = {}
    for face, _, data in found:
        faces.setdefault(face, []).append(data)
    apart = {face: _drawn_apart(maps) for face, maps in faces.items()}
    changed = 0
    for face, stream, data in found:
        fixed = repaired_cmap(data, apart[face])
        if fixed != data:
            stream.set_data(fixed)
            changed += 1
    return changed


def _reordered(order: list[Any], op: dict[str, Any], resolve: Any) -> list[Any]:
    """The pages after one insert, delete or move."""
    from pypdf import PdfReader

    kind = op["op"]
    if kind == "insert":
        other = PdfReader(resolve(str(op["from"])))
        chosen = [other.pages[i] for i in page_numbers(op.get("pages", ""), len(other.pages))]
        at = int(op.get("at", len(order) + 1))
        if not 1 <= at <= len(order) + 1:
            raise ValueError(f"at {at}: use 1 to {len(order) + 1}")
        return order[: at - 1] + chosen + order[at - 1 :]
    if kind == "keep":
        selected = page_numbers(op["pages"], len(order))
        if len(set(selected)) != len(selected):
            raise ValueError("list each page only once")
        return [order[i] for i in selected]
    if kind == "delete":
        gone = set(page_numbers(op["pages"], len(order)))
        if len(gone) == len(order):
            raise ValueError("that would delete every page")
        return [p for i, p in enumerate(order) if i not in gone]
    picked = page_numbers(op["pages"], len(order))
    if len(set(picked)) != len(picked):
        raise ValueError("list each page only once")
    moving = [order[i] for i in picked]
    rest = [p for i, p in enumerate(order) if i not in set(picked)]
    to = int(op["to"])
    if not 1 <= to <= len(rest) + 1:
        raise ValueError(f"to {to}: use 1 to {len(rest) + 1}")
    return rest[: to - 1] + moving + rest[to - 1 :]


def _widget_changes(writer: Any, order: list[Any]) -> tuple[set[int], set[int]]:
    """Compare widget identities in the cloned document before rebuilding its page tree."""
    from pypdf.generic import DictionaryObject

    retained = {id(page) for page in order}
    removed: set[int] = set()
    live: set[int] = set()
    for page in writer.pages:
        annotations = page.annotations
        if not annotations:
            continue
        target = live if id(page) in retained else removed
        for ref in annotations:
            annotation = ref.get_object()
            if isinstance(annotation, DictionaryObject) and annotation.get("/Subtype") == "/Widget":
                target.add(id(annotation))
    return removed - live, live


def _reindex_widget(widget: Any, old: str, new: str) -> None:
    """Rename only the state keys. Appearance dictionaries can share their streams."""
    from pypdf.generic import DictionaryObject, NameObject

    unsupported = "Cannot delete pages with unsupported indexed button appearances"
    if "/AP" not in widget or "/N" not in widget["/AP"]:
        raise ValueError(unsupported)
    appearances = DictionaryObject(widget["/AP"])
    for mode in ("/N", "/R", "/D"):
        if mode not in appearances:
            continue
        states = appearances[mode]
        if not isinstance(states, DictionaryObject) or set(states) != {old, "/Off"}:
            raise ValueError(unsupported)
        renamed = DictionaryObject(states)
        renamed[NameObject(new)] = renamed.pop(old)
        appearances[NameObject(mode)] = renamed
    widget[NameObject("/AP")] = appearances
    if widget.get("/AS") == old:
        widget[NameObject("/AS")] = NameObject(new)
    elif widget.get("/AS") != "/Off":
        raise ValueError(unsupported)


def _sync_named_buttons(field: Any, original: list[Any], removed: set[int]) -> None:
    """A named on-state can be shared by more than one radio widget."""
    from pypdf.generic import DictionaryObject, NameObject

    lost: set[str] = set()
    live: set[str] = set()
    for ref in original:
        widget = ref.get_object()
        if not isinstance(widget, DictionaryObject) or widget.get("/Subtype") != "/Widget":
            return
        appearances = widget["/AP"] if "/AP" in widget else None
        if not isinstance(appearances, DictionaryObject) or "/N" not in appearances:
            return
        states = appearances["/N"]
        if not isinstance(states, DictionaryObject) or "/Off" not in states:
            return
        target = lost if id(widget) in removed else live
        target.update(states)
    for key in ("/V", "/DV"):
        if key in field and field[key] in lost - live:
            field[NameObject(key)] = NameObject("/Off")


def _sync_button_options(field: Any, original: list[Any], removed: set[int]) -> None:
    """Button /Opt exports follow /Kids order, unlike the choices of a list box."""
    from pypdf.generic import ArrayObject, NameObject

    if "/Opt" not in field:
        if field.get_inherited("/FT") == "/Btn":
            _sync_named_buttons(field, original, removed)
        return
    if field.get_inherited("/FT") == "/Ch":
        return
    options = field["/Opt"]
    if not isinstance(options, ArrayObject) or len(options) != len(original):
        raise ValueError("Cannot delete pages with mismatched button options")
    kept = [i for i, ref in enumerate(original) if id(ref.get_object()) not in removed]
    # A removed choice must become Off even if another button now uses its old index.
    states = {f"/{i}": "/Off" for i in range(len(original))}
    states["/Off"] = "/Off"
    for new, old in enumerate(kept):
        states[f"/{old}"] = f"/{new}"
        _reindex_widget(original[old].get_object(), f"/{old}", f"/{new}")
    field[NameObject("/Opt")] = ArrayObject(options[i] for i in kept)
    for key in ("/V", "/DV"):
        if key in field:
            value = field[key]
            if value not in states:
                raise ValueError("Cannot delete pages with unsupported button values")
            field[NameObject(key)] = NameObject(states[value])


def _prune_deleted_widgets(writer: Any, order: list[Any]) -> None:
    """Drop only registrations lost with a page. A field may have no widget at all."""
    from pypdf.generic import ArrayObject, DictionaryObject

    form = writer.root_object.get("/AcroForm")
    if not form or not isinstance(form.get_object(), DictionaryObject):
        return
    form = form.get_object()
    if "/XFA" in form:
        raise ValueError("Cannot safely split an XFA form: field synchronization is unsupported")
    removed, live = _widget_changes(writer, order)
    if not removed:
        return

    # Keep the original references and inherited field data. Only collapse a
    # parent if pruning its children actually emptied it.
    visited: set[int] = set()

    def prune(fields: Any) -> None:
        if not isinstance(fields, ArrayObject) or id(fields) in visited:
            return
        visited.add(id(fields))
        for index in reversed(range(len(fields))):
            field = fields[index].get_object()
            if isinstance(field, DictionaryObject) and "/Kids" in field:
                kids = field["/Kids"]
                if isinstance(kids, ArrayObject) and kids:
                    original = list(kids)
                    prune(kids)
                    if kids and len(kids) != len(original):
                        _sync_button_options(field, original, removed)
                    if not kids and id(field) not in live:
                        removed.add(id(field))
            if id(field) in removed:
                del fields[index]

    if "/Fields" in form:
        prune(form["/Fields"])
    if "/CO" in form:
        # The calculation order can also reference a discarded field.
        prune(form["/CO"])


def _stale_contents(writer: Any, order: list[Any], before: set[int]) -> str:
    """A note when a page that went in lists entries at its own number or earlier: a contents
    page whose numbers were taken from the pages before it was put in."""
    from pypdf.errors import PyPdfError

    put_in = [i + 1 for i, page in enumerate(order) if id(page) not in before]
    for at in put_in:
        try:
            text = writer.pages[at - 1].extract_text() or ""
        except (PyPdfError, ValueError, KeyError, TypeError):
            continue
        numbers = [int(m.group(1)) for m in map(_ENTRY.search, text.splitlines()) if m]
        if len(numbers) >= 3 and min(numbers) <= at:
            later = sum(1 for i in put_in if i <= at)
            return (
                f"Page {at}, which went in, lists entries at page {min(numbers)}, which is that "
                "page or one before it: its numbers look like the ones from before it went in. "
                f"Every page after it is now {later} later. Build it again with the numbers the "
                "pages show now and put it in place of this one."
            )
    return ""


def _page_order_note(writer: Any, order: list[Any], before: list[int], notes: list[str]) -> str:
    if list(map(id, order)) == before[: len(order)]:
        return ""
    return " ".join(filter(None, [_stale_contents(writer, order, set(before)), *notes]))


def arrange(
    writer: Any, order: list[Any], ops: list[dict[str, Any]]
) -> tuple[list[Any] | None, list[str]]:
    """Gives `writer` the pages in `order`, with what belongs to each page: its label, links and
    bookmarks, form fields and layers. The tags to verify, and what changed with the pages."""
    page_ops = [op["op"] for op in ops if op["op"] in ("insert", "delete", "keep", "move")]
    extract = "keep" in page_ops
    before = [page.indirect_reference for page in writer.pages]
    moved = [page.indirect_reference for page in order] != before
    effects = []
    pin_inserted_links(writer, order)
    if extract or "delete" in page_ops:
        _prune_deleted_widgets(writer, order)
    if (moved or extract) and keep_navigation(writer, order, extract=extract):
        effects.append("opening page, which was removed")
    tags = prune_tags(writer, order)
    kept = {id(page) for page in order} if extract else set()
    for i in range(len(writer.pages) - 1, -1, -1):
        # Also break less common references to an omitted page.
        writer.remove_page(i, clean=extract and id(writer.pages[i]) not in kept)
    for page in order:
        writer.add_page(page)
    if moved and carry_layers(writer, order):
        effects.append("layers of the inserted pages")
    return tags, effects


def apply_edits(
    source: Path | BytesIO, target: Path, ops: list[dict[str, Any]], resolve: Any
) -> dict[str, Any]:
    """`ops` in order on `source`, saved to `target` with the source's own document properties."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NullObject

    writer = PdfWriter(clone_from=PdfReader(source))
    order: list[Any] = list(writer.pages)
    before = [id(page) for page in order]
    page_ops = [op for op in ops if op.get("op") in ("insert", "delete", "keep", "move")]
    moves = bool(page_ops) and all(
        op.get("renumber", op["op"] != "keep") is not False for op in page_ops
    )
    renumbered = any(
        "{n}" in str(op.get("text", "")) for op in ops if op.get("op") == "running_text"
    )
    numbering_notes: list[str] = []
    label = page_label(writer, notes=numbering_notes) if moves and not renumbered else None
    wants_header = any(op.get("op") == "copy_header" for op in ops)
    header = running_header(writer) if wants_header else None
    # Running text is found on the pages as they end up, so it waits for the page changes.
    running: list[tuple[int, dict[str, Any]]] = []
    for index, op in enumerate(ops):
        kind = op.get("op")
        try:
            if kind in ("insert", "delete", "keep", "move"):
                order = _reordered(order, op, resolve)
            elif kind == "properties":
                unknown = set(op) - {"op", *_PROPERTIES}
                if unknown:
                    raise ValueError(f"unknown fields {sorted(unknown)}; use {sorted(_PROPERTIES)}")
                writer.add_metadata({_PROPERTIES[k]: str(v) for k, v in op.items() if k != "op"})
            elif kind == "copy_header":
                if set(op) != {"op"}:
                    raise ValueError("copy_header takes no arguments")
            elif kind == "running_text":
                if not str(op["text"]).strip():
                    raise ValueError("text is empty")
                running.append((index, op))
            else:
                raise ValueError(
                    "op must be keep, copy_header, insert, delete, move, properties or running_text"
                )
        except KeyError as exc:
            raise ValueError(f"ops[{index}] ({kind}): missing {exc}") from None
        except ValueError as exc:
            raise ValueError(f"ops[{index}] ({kind}): {exc}") from None
    check_xmp_properties(writer, ops)
    tags, _ = arrange(writer, order, ops)
    # Read before a label is copied onto a page that went in, which would read as an entry.
    note = _page_order_note(writer, order, before, numbering_notes) if page_ops else ""
    texts = _running_edits(writer, running, order, before, label, header)
    repaired = repair_text(writer)
    if any(op["op"] == "keep" for op in page_ops):
        # Removing a field from the tree still leaves its object in the writer. Clone only
        # objects reachable from the extracted document so orphan widgets don't travel with it.
        extracted = BytesIO()
        writer.write(extracted)
        writer = PdfWriter(clone_from=PdfReader(extracted))
    with target.open("wb") as handle:
        writer.write(handle)
    verify_tags(target, tags)
    info: dict[str, Any] = dict(writer.metadata or {})
    return {
        "pages": len(order),
        "properties": {
            k: str(info[v])
            for k, v in _PROPERTIES.items()
            if info.get(v) and not isinstance(info[v], NullObject)
        },
        "fonts_whose_text_was_repaired": repaired,
        **({"running_text": texts} if texts else {}),
        **({"note": note} if note else {}),
    }


def _running_edits(
    writer: Any,
    running: list[tuple[int, dict[str, Any]]],
    order: list[Any],
    before: list[int],
    label: str | None,
    header: str | None,
) -> list[dict[str, Any]]:
    texts = []
    for index, op in running:
        try:
            pages = page_numbers(op.get("pages", ""), len(order))
            texts.append(
                apply_running_text(writer, pages, str(op["text"]), int(op.get("first", 1)))
            )
        except ValueError as exc:
            raise ValueError(f"ops[{index}] (running_text): {exc}") from None
    originals = set(before)
    put_in = {i for i, page in enumerate(order) if id(page) not in originals}
    if header and put_in:
        texts.append(
            apply_running_text(writer, sorted(put_in), header, 1, put_in, header_only=True)
        )
    if label and [id(page) for page in order] != before[: len(order)]:
        # A page of the file without the label (a cover) keeps going without it.
        texts.insert(0, apply_running_text(writer, list(range(len(order))), label, 1, put_in))
    return texts
