"""One text-only change to a compiler-owned SVG title, inside panel_revision."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from coscribe_pptx._native_svg.svg_to_pptx.drawingml.elements import load_project_image_source
from coscribe_pptx.build import BuildReport, build_manifest, compile_sources, page_files
from coscribe_pptx.compiler import SVG_NS, PageReport
from coscribe_pptx.editing import write_parts
from coscribe_pptx.manifest import (
    MANIFEST,
    archive_digest,
    picture_inputs,
    read_manifest,
    source_hash,
    write_manifest,
)
from coscribe_pptx.section_format import UnsafeRebuild
from coscribe_pptx.verification import VerificationError
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from . import retained_png
from .history import COMMENTS, HISTORY, read_log, record_state, state_digest
from .panel_check import PanelCheck, Receipt
from .picture_inputs import check_pictures
from .svg_text import simple_title


@dataclass(frozen=True)
class Title:
    svg: str
    text: str


def _inputs(
    files: list[Path],
    folder: Path,
    root: Path,
    original: bytes,
    manifest: dict[str, Any],
    target: int,
) -> dict[str, str] | None:
    # Re-read only references in the actual SVGs, never paths from the manifest.
    pages = []
    recovered = False
    for i, path in enumerate(files):
        page = PageReport(path.name)
        pages.append(page)
        svg = ET.fromstring(path.read_bytes())
        for node in svg.iter():
            if node.tag not in retained_png.SIMPLE:
                return None
            if node.tag == f"{{{SVG_NS}}}image":
                href = node.get("href")
                if not href or href.startswith("data:"):
                    return None
                try:
                    data = load_project_image_source(node, folder, root).img_data
                except ValueError:
                    retained = retained_png.recover(original, manifest, i, path, folder, root, href)
                    if i == target or retained is None:
                        raise UnsafeRebuild(
                            "unverified linked picture", slide=i + 1, picture=True
                        ) from None
                    recovered = True
                    data = retained
                page.image_inputs.append((href, hashlib.sha256(data).hexdigest()))
    if recovered and sum(len(p.image_inputs) for p in pages) != 1:
        return None
    return picture_inputs(pages)


def plan(
    page: Path,
    index: int,
    manifest: dict[str, Any],
    check: PanelCheck,
    original: str,
    source: str,
    root: Path,
) -> Title | None:
    if (
        page.suffix != ".svg"
        or manifest.get("failing_builds") != 0
        or "package" not in manifest
        or not manifest.get("slide_ids", {}).get(page.stem)
        or "pictures" not in manifest
    ):
        return None
    change = simple_title(page, original, source)
    if change is None:
        return None
    svg, old, text = change
    slide = check.prs.slides[index]
    title = slide.shapes.title
    if (
        title is None
        or title.text != old
        or len(title._element.xpath("./p:txBody/a:p/a:r/a:t")) != 1
        or any(rel.reltype != RT.SLIDE_LAYOUT for rel in slide.part.rels.values())
    ):
        return None
    files = page_files(page.parent, (".svg", ".html"))
    for file, entry in zip(files, manifest["pages"], strict=True):
        if (
            file.suffix != ".svg"
            or source_hash(file.read_text(encoding="utf-8")) != entry["source"]
        ):
            return None
    inputs = _inputs(files, page.parent, root, check.original, manifest, index)
    if inputs is None:
        return None
    check_pictures(manifest, inputs, restoring=True)
    check.scope.request(index + 1, title.shape_id, "text")
    check.scope.consequences.add(f"width slide {index + 1} shape {title.shape_id}")
    return Title(svg, text)


def stage(
    check: PanelCheck,
    index: int,
    edit: Title,
    target: Path,
    candidate: Path,
    manifest: dict[str, Any],
    folder: Path,
    root: Path,
) -> tuple[BuildReport, Receipt]:
    work = target.parent
    files = page_files(work, ".svg")
    texts = [(path.name, path.read_text(encoding="utf-8")) for path in files]
    if texts[index] != (target.name, edit.svg):
        raise VerificationError("PowerPoint save refused, unexpected title source.")
    slide = check.prs.slides[index]
    part = str(slide.part.partname).lstrip("/")
    if check.scope.slides.get(part) != index + 1:
        raise VerificationError("PowerPoint save refused, unexpected slide identity.")

    def project(rebuilt: Any) -> None:
        _verify_projection(check.prs, slide, rebuilt, edit.text)

    compiled = compile_sources(
        [texts[index]],
        candidate,
        sections=False,
        assets=folder,
        resource_root=root,
        before_save=project,
    )
    page = compiled.pages[0]
    if page.unsafe_to_publish:
        raise UnsafeRebuild(
            "unsafe title",
            slide=index + 1,
            canvas=page.canvas_mismatch,
            picture=page.picture_error,
        )
    approved = slide.part.blob
    check.planned[part] = approved
    with (
        ZipFile(BytesIO(check.original)) as package,
        ZipFile(candidate, "w", ZIP_DEFLATED) as result,
    ):
        write_parts(package, result, {part: approved})
    with ZipFile(BytesIO(check.original)) as before, ZipFile(candidate) as after:
        if before.namelist() != after.namelist() or any(
            after.read(name) != (approved if name == part else before.read(name))
            for name in before.namelist()
        ):
            raise VerificationError("PowerPoint save refused, unexpected package change.")
    pages = [PageReport(name) for name, _ in texts]
    pages[index] = page
    report = BuildReport(candidate, pages)
    # The plan already proved these inputs. Check the live files a second time
    # only after the package, receipt and history have all been prepared.
    record = build_manifest(report, candidate, texts, manifest, manifest["pictures"])
    if report.changed != [target.name]:
        raise VerificationError("PowerPoint save refused, unexpected source change.")
    for old, new in zip(manifest["pages"], record["pages"], strict=True):
        if (
            old.get("picture_inputs")
            and new["source"] == old["source"]
            and new["slide"] == old["slide"]
        ):
            new["picture_inputs"] = old["picture_inputs"]
    record["slide_ids"] = manifest["slide_ids"]
    write_manifest(work, record)
    record_state(work, files, "you")
    receipt = check.verify(candidate)
    _verify_revision(work, candidate, record, files)
    pictures = _inputs(files, folder, root, check.original, manifest, index)
    if pictures is None:
        raise UnsafeRebuild("unavailable picture")
    check_pictures(manifest, pictures, restoring=True)
    return report, receipt


def _verify_revision(
    work: Path, candidate: Path, record: dict[str, Any], files: list[Path]
) -> None:
    """Bind the final staging directory to the exact package and authorized SVG sources."""
    if (
        read_manifest(work / MANIFEST) != record
        or archive_digest(candidate, record["package"]) != record["archive"]
        or page_files(work, (".svg", ".html")) != files
        or any(
            source_hash(path.read_text(encoding="utf-8")) != entry["source"]
            for path, entry in zip(files, record["pages"], strict=True)
        )
    ):
        raise VerificationError("PowerPoint save refused, staged revision changed.")
    log = read_log(work)
    if log["at"] < 0 or log["at"] != len(log["states"]) - 1:
        raise VerificationError("PowerPoint save refused, missing undo state.")
    state = log["states"][log["at"]]
    snapshot = work / HISTORY / state["dir"]
    members = [*files, work / COMMENTS] if (work / COMMENTS).is_file() else files
    if (
        state.get("by") != "you"
        or any(state.get(key) != record.get(key) for key in ("slide_ids", "pictures", "template"))
        or state.get("digest") != state_digest(work, files)
        or not snapshot.is_dir()
        or {p.name for p in snapshot.iterdir()} != {p.name for p in members}
        or any((snapshot / path.name).read_bytes() != path.read_bytes() for path in members)
    ):
        raise VerificationError("PowerPoint save refused, inconsistent undo state.")


def _verify_projection(prs: Any, slide: Any, rebuilt: Any, text: str) -> None:
    title = slide.shapes.title
    projected = rebuilt.slides[0]
    # The SVG compiler measures the new line. Everything except the run text
    # and its measured width must match the original XML, including siblings.
    if projected.shapes.title is None or projected.shapes.title.width is None:
        raise VerificationError("PowerPoint save refused, missing title.")
    title._element.xpath("./p:txBody/a:p/a:r/a:t")[0].text = text
    title.width = projected.shapes.title.width
    if slide.part.blob != projected.part.blob or (prs.slide_width, prs.slide_height) != (
        rebuilt.slide_width,
        rebuilt.slide_height,
    ):
        raise VerificationError("PowerPoint save refused, unexpected title changes.")
