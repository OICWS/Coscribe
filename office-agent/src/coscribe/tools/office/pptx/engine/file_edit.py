"""Prove an edit on the pages, then apply just those fields to the live drawing."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import coscribe_ooxml
from coscribe_pptx.build import compile_sources, page_files
from coscribe_pptx.editing import write_parts
from coscribe_pptx.manifest import (
    MANIFEST,
    picture_inputs,
    read_manifest,
    slide_digest,
    slide_hashes,
    write_manifest,
)
from coscribe_pptx.slide_assets import asset_digest, assets_match
from coscribe_pptx.slide_drawing import drawing_digest, source_drawing
from coscribe_pptx.verification import VerificationError
from lxml import etree
from pptx import Presentation

from . import file_order, local_edit, object_ids
from .build import DeckChangedError
from .file_revision import CurrentFile
from .panel_check import PanelCheck, Receipt, pictures_of
from .panel_revision import revision
from .picture_inputs import check_pictures


def _reproduce(folder: Path, out: Path, root: Path, record: dict[str, Any]) -> None:
    pages = page_files(folder, (".svg", ".html"))
    report = compile_sources(
        [(p.name, p.read_text(encoding="utf-8")) for p in pages],
        out,
        sections=any(p.suffix == ".html" for p in pages),
        assets=folder,
        resource_root=root,
        fonts=record.get("fonts"),
    )
    check_pictures(record, picture_inputs(report.pages), restoring=True)
    if any(p.unsafe_to_publish for p in report.pages) or slide_hashes(out) != [
        entry["slide"] for entry in record["pages"]
    ]:
        raise DeckChangedError("The page sources no longer reproduce the recorded build")


def matches(entry: dict[str, Any], slide: Any) -> bool:
    """The preview and both write routes must agree on a single owner."""
    if not assets_match(entry, slide):
        return False
    if "drawing" in entry:
        if entry["drawing"] != source_drawing(slide, entry):
            return False
        if entry["page"].endswith(".svg"):
            return True
    return bool(entry["slide"] == slide_digest(slide))


def _write(
    current: CurrentFile,
    check: PanelCheck,
    index: int,
    target: int,
    edit: local_edit.Edit,
    projection: Path,
    candidate: Path,
) -> Receipt:
    live = Presentation(BytesIO(current.data))
    saved = file_order.slide_at(live, target)
    scope = check.scope.on_current_slide(live, index, target)
    part = str(saved.part.partname).lstrip("/")
    rebuilt = Presentation(str(projection)).slides[index]
    # Apply the same measured changes on the actual drawing. Keep PowerPoint's
    # own table metadata, relationship IDs, and every untouched XML node.
    local_edit._project(saved, rebuilt, edit)
    entry = current.original["pages"][index]
    if source_drawing(saved, entry) != drawing_digest(rebuilt):
        raise VerificationError("The requested edit does not reproduce the current drawing")
    parts = {part: saved.part.blob}
    with ZipFile(BytesIO(current.data)) as actual, ZipFile(BytesIO(check.original)) as base:
        # The shadow build used the generated slide. Validate the projection
        # against the actual PowerPoint XML, including any existing extensions.
        coscribe_ooxml.assert_ooxml_valid(
            saved._element, "PowerPoint slide", before=lambda: etree.fromstring(actual.read(part))
        )
        for name, data in check.planned.items():
            if name == str(rebuilt.part.partname).lstrip("/"):
                continue
            if data is None or actual.read(name) != base.read(name):
                raise VerificationError("The chart or workbook was modified")
            parts[name] = data
        with ZipFile(candidate, "w", ZIP_DEFLATED) as out:
            write_parts(actual, out, dict(parts))
    with ZipFile(BytesIO(current.data)) as actual, ZipFile(candidate) as result:
        if actual.namelist() != result.namelist() or any(
            result.read(k) != (parts[k] if k in parts else actual.read(k))
            for k in actual.namelist()
        ):
            raise VerificationError("Unexpected package change")
    # Run the field-level check a second time on the exact bytes to publish.
    receipt = scope.verify(current.data, candidate.read_bytes(), parts)
    return {**receipt, "requested": check.requested, "unverified": []}


def save(
    deck: Path,
    page: Path,
    base: str,
    index: int,
    original: str,
    source: str,
    root: Path,
    removed_ids: list[str],
) -> tuple[Receipt, list[str]]:
    folder = page.parent
    current = CurrentFile.open(deck, folder, root, source_edit=True)
    previous = current.original
    with revision(deck, folder, base, current=current) as (work, candidate):
        before = candidate.with_name("prior.pptx")
        _reproduce(folder, before, root, previous)
        live = Presentation(BytesIO(current.data))
        target = index
        index = file_order.source_index(live, previous, target)
        entry = previous["pages"][index]
        check = PanelCheck.page(
            before, len(previous["pages"]), index, object_ids.changes(original, source, target + 1)
        )
        slide = file_order.slide_at(live, target)
        generated = check.prs.slides[index]
        if (
            (live.slide_width, live.slide_height) != (check.prs.slide_width, check.prs.slide_height)
            or entry["page"] != page.name
            or slide.slide_id != generated.slide_id
            or entry.get("slide_part", str(generated.part.partname)) != str(generated.part.partname)
            or source_drawing(slide, entry) != drawing_digest(generated)
            or pictures_of(slide.part) != pictures_of(generated.part)
            or not matches(previous["pages"][index], slide)
            or asset_digest(generated) != previous["pages"][index].get("assets")
        ):
            raise DeckChangedError("The file owns this slide")
        if removed_ids:
            raise DeckChangedError("Cannot prove this removal in the current presentation")
        edit = local_edit.plan(page, index, previous, check, original, source, root)
        if edit is None:
            raise DeckChangedError("The edit needs more than one verified slide")
        model = candidate.parent / "generated"
        model.mkdir()
        for f in page_files(work, (".svg", ".html")):
            (model / f.name).write_bytes(f.read_bytes())
        staged_page = model / page.name
        staged_page.write_text(edit.svg, encoding="utf-8")
        projection = candidate.with_name("projection.pptx")
        write_manifest(model, {**previous, "deck": str(projection)})
        report, staged = local_edit.stage(
            check, index, edit, staged_page, projection, previous, folder, root
        )
        if staged["unverified"] or staged["collateral"]:
            raise VerificationError("The recorded page edit was not fully verified")
        receipt = _write(current, check, index, target, edit, projection, candidate)
        current.save(work, current.data, previous, by="powerpoint")
        (work / page.name).write_bytes(staged_page.read_bytes())
        record = read_manifest(model / MANIFEST)
        current.save(work, candidate.read_bytes(), {**record, "deck": str(candidate)}, by="you")
    return receipt, report.pages[index].errors
