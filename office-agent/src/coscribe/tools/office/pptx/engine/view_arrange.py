"""The Slides panel's changes to a deck's slides as a whole (design §7): a new slide after the
current one, a copy of one, one moved or deleted.

A deck's order is its pages' file names, so each change renames the pages to `NN-name` in their
new order (the name kept, the number new), moves their comments with them and builds the deck
again, under the same lock and refusals as a save of one slide.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx.section_format import PAGE_SIZES, Section, SectionError, parse_section
from pptx import Presentation

from ...._file_locks import file_lock
from ...._presentation_record import MANIFEST, read_manifest
from .build import _source_hash, build_deck, page_files
from .history import arrange_ids, record_state, remember_archive
from .panel_check import PanelCheck, Receipt
from .panel_revision import revision
from .svg_layout import inserted_page
from .view import NotBuiltFromPages, page_size, pages_folder
from .view_comments import move_comments

_NUMBER = re.compile(r"^\d+[-_ ]*")
_MAX_SLIDES = 200

# A new or copied slide: the name it takes (without number), its suffix and its text.
New = tuple[str, str, str]


def insert_slide(
    deck: Path,
    after: int,
    source: str,
    *,
    resource_root: Path,
    version: str | None = None,
    receipt: Receipt | None = None,
) -> int:
    """Adds the section `source` as a slide after slide `after` (-1: first). Returns its index."""
    section = parse_section(source)

    def insert(pages: list[Path | New]) -> int:
        if section.page_size is not None:
            expected = page_size(Presentation(str(deck)))
            if section.page_size != PAGE_SIZES.get(expected or ""):
                raise SectionError("an insert cannot change the deck size")
        return _put(pages, after + 1, ("slide", ".html", source))

    return _arrange(
        deck,
        resource_root,
        version,
        insert,
        lambda _: f"insert slide {after + 2}",
        receipt,
        inserted=section,
    )


def duplicate_slide(
    deck: Path,
    index: int,
    *,
    resource_root: Path,
    version: str | None = None,
    receipt: Receipt | None = None,
) -> int:
    """A copy of slide `index` right after it; returns the copy's index."""

    def copy(pages: list[Path | New]) -> int:
        page = _existing(pages, index)
        text = page.read_text(encoding="utf-8")
        return _put(pages, index + 1, (f"{_stem(page)}-copy", page.suffix.lower(), text))

    return _arrange(
        deck,
        resource_root,
        version,
        copy,
        lambda _: f"duplicate slide {index + 1}",
        receipt,
        duplicate_of=index,
    )


def move_slide(
    deck: Path,
    index: int,
    to: int,
    *,
    resource_root: Path,
    version: str | None = None,
    receipt: Receipt | None = None,
) -> int:
    def move(pages: list[Path | New]) -> int:
        page = _existing(pages, index)
        pages.remove(page)
        to_ = min(max(to, 0), len(pages))
        pages.insert(to_, page)
        return to_

    return _arrange(
        deck,
        resource_root,
        version,
        move,
        lambda at: f"move slide {index + 1} to {at + 1}",
        receipt,
    )


def delete_slide(
    deck: Path,
    index: int,
    *,
    resource_root: Path,
    version: str | None = None,
    receipt: Receipt | None = None,
) -> int:
    """Removes slide `index` and its comments; the last slide of a deck stays. Returns the index
    of the slide shown after it."""

    def delete(pages: list[Path | New]) -> int:
        if len(pages) == 1:
            raise ValueError("a deck keeps at least one slide")
        pages.remove(_existing(pages, index))
        _keep_canvas(deck, [page for page in pages if isinstance(page, Path)])
        return min(index, len(pages) - 1)

    return _arrange(
        deck,
        resource_root,
        version,
        delete,
        lambda _: f"delete slide {index + 1}",
        receipt,
        template_pages=True,
    )


def _keep_canvas(deck: Path, remaining: list[Path]) -> None:
    """When the last size source disappears, persist the inherited canvas in the candidate."""
    if any(page.suffix.lower() == ".svg" for page in remaining):
        return
    size = page_size(Presentation(str(deck)))
    if not size or any(ET.parse(page).getroot().get("data-page-size") for page in remaining):
        return
    first = remaining[0]
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    tree = ET.parse(first, parser=parser)
    tree.getroot().set("data-page-size", size)
    tree.write(first, encoding="utf-8")


def _remember_built_pages(work: Path, deck: Path, pages: list[Path]) -> None:
    # Unbuilt sources have their own undo snapshot, but the old file cannot
    # prove their archive. Never attach its checksum to that snapshot.
    entries = read_manifest(work / MANIFEST)["pages"]
    if all(
        _source_hash(page.read_text(encoding="utf-8")) == entry["source"]
        for page, entry in zip(pages, entries, strict=True)
    ):
        remember_archive(work, deck)


def _arrange(
    deck: Path,
    resource_root: Path,
    version: str | None,
    change: Any,
    describe: Callable[[int], str],
    receipt: Receipt | None,
    *,
    template_pages: bool = False,
    inserted: Section | None = None,
    duplicate_of: int | None = None,
) -> int:
    with file_lock(deck):
        folder = pages_folder(deck)
        if folder is None:
            raise NotBuiltFromPages(f"{deck.name} was not built from pages")
        with revision(deck, folder, version, template_pages=template_pages) as (work, candidate):
            before = page_files(work, (".svg", ".html"))
            record_state(work, before, "coscribe")
            pages: list[Path | New] = list(before)
            index = change(pages)
            if len(pages) > _MAX_SLIDES:
                raise ValueError(f"a deck holds {_MAX_SLIDES} slides at most")
            positions = {page: i for i, page in enumerate(before)}
            # A copy has the same baseline as its source, even after renumbering.
            retained = [positions[p] if isinstance(p, Path) else duplicate_of for p in pages]
            check = PanelCheck(deck, retained, [describe(index)])
            svg = None
            if inserted is not None:
                check.bind_section(None, inserted, 0, resource_root, folder)
                if any(p.suffix.lower() == ".svg" for p in before):
                    svg = inserted_page(
                        inserted, check.prs, check.projection, resource_root, folder
                    )
            if svg is not None:
                _remember_built_pages(work, deck, before)
                pages[index] = ("slide", ".svg", svg)
            renamed = _write(work, pages, before)
            arrange_ids(work, renamed)
            move_comments(candidate, renamed)
            build_deck(
                work,
                candidate,
                panel_assets=folder,
                resource_root=resource_root,
                recorded_as="you",
                before_save=check.capture,
            )
            report = check.verify(candidate)
            # Undo can collect the final ZIP timestamps lazily only on all-SVG decks.
            if svg is not None and any(page.suffix.lower() == ".html" for page in before):
                remember_archive(work, candidate)
    if receipt is not None:
        receipt.update(report)
    return int(index)


def _write(folder: Path, pages: list[Path | New], before: list[Path]) -> dict[str, str | None]:
    """Renames every page to its new number through a temporary name (two pages may swap
    numbers) and writes the new ones. Returns old slide name to new, None for one deleted."""
    width = max(2, len(str(len(pages))))
    targets: list[tuple[Path | New, Path]] = []
    for number, page in enumerate(pages, start=1):
        name, suffix = (page.stem, page.suffix) if isinstance(page, Path) else page[:2]
        stem = _NUMBER.sub("", name) or "slide"
        targets.append((page, folder / f"{number:0{width}d}-{stem}{suffix.lower()}"))
    renamed: dict[str, str | None] = {page.stem: None for page in before}
    moving = [(page, target) for page, target in targets if isinstance(page, Path)]
    staged = []
    for i, (page, target) in enumerate(moving):
        temporary = folder / f".arranging-{i}{page.suffix}"
        page.rename(temporary)
        staged.append((temporary, target))
        renamed[page.stem] = target.stem
    for page in before:
        if renamed[page.stem] is None:
            page.unlink()
    for temporary, target in staged:
        temporary.rename(target)
    for page, target in targets:
        if not isinstance(page, Path):
            target.write_text(page[2], encoding="utf-8")
    return renamed


def _put(pages: list[Path | New], at: int, new: New) -> int:
    at = min(max(at, 0), len(pages))
    pages.insert(at, new)
    return at


def _existing(pages: list[Path | New], index: int) -> Path:
    if not 0 <= index < len(pages):
        raise IndexError(f"no slide {index + 1}")
    page = pages[index]
    if not isinstance(page, Path):
        raise IndexError(f"slide {index + 1} is not written yet")
    return page


def _stem(page: Path) -> str:
    return _NUMBER.sub("", page.stem) or "slide"
