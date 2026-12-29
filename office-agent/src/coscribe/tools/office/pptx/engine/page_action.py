"""Commit a verified tool action alongside the generated page that describes it."""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from coscribe_pptx.build import compile_sources
from coscribe_pptx.editing import write_parts
from coscribe_pptx.manifest import (
    MANIFEST,
    archive_digest,
    package_digest,
    read_manifest,
    slide_hashes,
    source_hash,
    write_manifest,
)
from coscribe_pptx.verification import VerificationError

from ...._document_commit import reserve_files
from ..edit_commit import DeckEdit
from . import local_edit
from .build import DeckChangedError, build_deck, built_from_pages, page_files
from .history import HISTORY, read_log, record_state, remember_archive
from .panel_revision import deck_version, revision
from .picture_inputs import check_pictures, picture_inputs


def _authorised(edit: DeckEdit, folder: Path, page: Path) -> None:
    if (
        edit.resolve() != edit.files
        or edit.files.snapshot() != edit.evidence["base"]
        or edit.files.target.read_bytes() != edit.original.getvalue()
    ):
        raise DeckChangedError(edit.changed)
    for target in (page, folder / MANIFEST, folder / HISTORY):
        if edit.workspace.resolve(str(target), write=True) != target:
            raise DeckChangedError(edit.changed)


def _write_tool_output(
    edit: DeckEdit, candidate: Path, projection: Path, number: int
) -> dict[str, Any]:
    # The native writer can reserialize an unrelated chart even when the
    # fields are identical. Publish only its independently verified parts.
    original = edit.original.getvalue()
    native = candidate.with_name("tool.pptx")
    report = edit.prepare({"source": BytesIO(original)}, native)
    data = native.read_bytes()
    if not edit.valid(BytesIO(data), report):
        raise VerificationError("PowerPoint save refused, staged tool output changed.")
    part = str(edit.prs.slides[number - 1].part.partname).lstrip("/")
    with ZipFile(BytesIO(data)) as verified, ZipFile(projection) as rendered:
        planned = {name: verified.read(name) for name in (part, *edit.related)}
        # Removing an effect can leave unused extension prefixes in the tool
        # output. Check the actual page against the native writer's plan using
        # the same field checks, including transition markup compatibility.
        approved = {name: rendered.read(name) for name in planned}
    with ZipFile(BytesIO(original)) as before, ZipFile(candidate, "w", ZIP_DEFLATED) as after:
        write_parts(before, after, dict(approved))
    with ZipFile(BytesIO(original)) as before, ZipFile(candidate) as after:
        if set(after.namelist()) != set(before.namelist()) | approved.keys() or any(
            after.read(name) != (approved[name] if name in approved else before.read(name))
            for name in after.namelist()
        ):
            raise VerificationError("PowerPoint save refused, unexpected package change.")
    if edit.check_stage:
        edit.check_stage(candidate)
    return {"receipt": edit.scope.verify(original, candidate.read_bytes(), planned)}


def commit(edit: DeckEdit, slide: int, update: Callable[[ET.Element], None]) -> dict[str, Any]:
    """The normal native path for an imported file. For a generated page the
    same tool verification runs inside the panel's grouped transaction."""
    deck = edit.files.target
    folder = built_from_pages(deck)
    if folder is None:
        return edit.commit(edit.files)
    prior = read_manifest(folder / MANIFEST)
    files = page_files(folder, (".svg", ".html"))
    if [f.name for f in files] != [entry["page"] for entry in prior["pages"]]:
        raise DeckChangedError("The list of pages changed")
    page = files[slide - 1]
    if page.suffix != ".svg" or prior.get("template"):
        return edit.commit(edit.files)
    _authorised(edit, folder, page)
    source = page.read_text(encoding="utf-8")
    if source_hash(source) != prior["pages"][slide - 1]["source"]:
        raise DeckChangedError("Unbuilt page edits must be kept")
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    svg = ET.fromstring(source, parser=parser)
    before = ET.tostring(svg)
    update(svg)
    if ET.tostring(svg) == before:
        # Nothing to write. Even here the requested native fields must already
        # be present in the real file, not just in the source attributes.
        part = edit.prs.slides[slide - 1].part
        planned = {str(part.partname).lstrip("/"): part.blob, **edit.related}
        original = edit.original.getvalue()
        return {"receipt": edit.scope.verify(original, original, planned)}
    version = deck_version(deck, folder, files, read_log(folder))
    with reserve_files(deck), revision(deck, folder, version) as (work, candidate):
        sources = page_files(work, (".svg", ".html"))
        if any(
            source_hash(p.read_text(encoding="utf-8")) != entry["source"]
            for p, entry in zip(sources, prior["pages"], strict=True)
        ):
            raise DeckChangedError("Unbuilt page edits must be kept")
        target = work / page.name
        record_state(work, sources, "coscribe")
        remember_archive(work, deck)
        ET.ElementTree(svg).write(target, encoding="utf-8")
        requested = target.read_bytes()

        # Build the SVG independently. No revision metadata from the native
        # writer can stand in for this proof of page, shapes and picture inputs.
        projection = candidate.with_name("projection.pptx")
        built = build_deck(
            work,
            projection,
            panel_assets=folder,
            resource_root=edit.workspace.root,
            recorded_as="coscribe",
        )
        manifest = read_manifest(work / MANIFEST)
        check_pictures(prior, manifest["pictures"], restoring=True)
        if target.read_bytes() != requested or built.changed != [page.name]:
            raise VerificationError("PowerPoint save refused, unexpected page change.")

        result = _write_tool_output(edit, candidate, projection, slide)
        if slide_hashes(candidate) != [entry["slide"] for entry in manifest["pages"]]:
            raise VerificationError("PowerPoint save refused, page and tool disagree.")

        # The native file retains the original workbooks. The compiler may have
        # timestamped their private copies anew. Bind the actual file published.
        package = package_digest(candidate)
        manifest.update(
            deck=str(candidate), package=package, archive=archive_digest(candidate, package)
        )
        write_manifest(work, manifest)
        local_edit.verify_revision(work, candidate, manifest, sources, author="coscribe")
        if prior.get("pictures"):
            inputs = local_edit.live_inputs(
                sources, folder, edit.workspace.root, edit.original.getvalue(), prior, slide - 1
            )
            if inputs is None:
                # The local writer cannot read every picture a full build
                # accepts, including an img inside a neighbouring section.
                # Read the actual sources again, never paths from the record.
                checked = compile_sources(
                    [(p.name, p.read_text(encoding="utf-8")) for p in sources],
                    candidate.with_name("pictures.pptx"),
                    sections=any(p.suffix == ".html" for p in sources),
                    assets=folder,
                    resource_root=edit.workspace.root,
                    fonts=prior.get("fonts", {}),
                )
                inputs = picture_inputs(checked.pages)
                if any(p.picture_error or p.unsafe_to_publish for p in checked.pages):
                    raise VerificationError("PowerPoint save refused, unverified picture.")
            check_pictures(prior, inputs, restoring=True)
        _authorised(edit, folder, page)
    return result


def transition(edit: DeckEdit, slide: int, name: str, duration: float) -> dict[str, Any]:
    def update(root: ET.Element) -> None:
        for key in ("data-transition", "data-transition-ms"):
            root.attrib.pop(key, None)
        if name != "none":
            root.set("data-transition", name)
            root.set("data-transition-ms", str(round(duration * 1000)))

    return commit(edit, slide, update)
