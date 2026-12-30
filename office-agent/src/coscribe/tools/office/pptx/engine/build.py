"""Build a deck from its folder of page sources, check it, and remember what was built.

A deck's sources are a folder of SVG pages and sections, one file per slide, in file-name order.
Building compiles them all (it takes well under a second a page), checks the result and writes
`build.json` next to the pages: a hash of the package, each page and each slide.
If the .pptx changed since it was built (edited in PowerPoint, or by
an object tool), rebuilding from the sources would silently throw that work away, so it is refused
unless the caller says to replace it.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path, PureWindowsPath
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx import convert_page
from coscribe_pptx.build import (
    BuildReport,
    build_manifest,
    compile_sources,
    page_files,
)
from coscribe_pptx.build import (
    sources as page_sources,
)
from coscribe_pptx.compiler import compile_pages
from coscribe_pptx.manifest import (
    archive_digest as _archive_digest,
)
from coscribe_pptx.manifest import (
    output_digest as _output_digest,
)
from coscribe_pptx.manifest import (
    source_hash as _source_hash,
)
from coscribe_pptx.section_format import SectionError, TemplateEdit, UnsafeRebuild
from coscribe_pptx.sections import compile_sections
from coscribe_pptx.theme import set_deck_fonts

from .....state_files import StateUnreadable
from ...._file_locks import file_lock, replace_with_retry
from ...._presentation_record import MANIFEST as MANIFEST
from ...._presentation_record import (
    package_digest,
    pages_folder,
    read_manifest,
    write_manifest,
)
from ...._presentation_record import slide_hashes as slide_hashes
from . import retained_png
from .design_check import library_system, off_system, unplaced_logo
from .history import assign_slide_ids, record_state
from .picture_inputs import check_pictures, picture_inputs
from .picture_sizes import smaller_than_picture
from .source_text import source_text

__all__ = [
    "MANIFEST",
    "BuildReport",
    "DeckChangedError",
    "_source_hash",
    "build_deck",
    "built_from_pages",
    "built_pages",
    "built_slide_svg",
    "convert_slide",
    "matches_build",
    "page_files",
    "slide_hashes",
]


class DeckChangedError(Exception):
    """The .pptx is not the one these pages last built."""


class _UnverifiedBuild(SectionError):
    user_message = (
        "Change not saved. This presentation has an older build record. Check the file in "
        "PowerPoint before asking Coscribe to rebuild it from the slide pages."
    )


# Each repair is a model call over every page it touches; past two the cost grows faster than
# the deck improves.
_REPAIR_ROUNDS = 2


def convert_slide(page: Path) -> tuple[Path, list[str]]:
    """Turn the SVG page `page` into a section next to it, with its content unchanged
    (decision 0016), and remove the page. Returns the section and what stayed a drawing.
    Raises `SectionError` for a page that has no section form (one on a template)."""
    section, kept = convert_page(page.read_text(encoding="utf-8"), svg_dir=page.parent)
    target = page.with_suffix(".html")
    if target.exists():
        raise ValueError(f"{target.name} exists already")
    target.write_text(section, encoding="utf-8")
    page.unlink()
    return target, kept


def _check_panel_inputs(
    folder: Path,
    previous: dict[str, Any],
    pictures: dict[str, str],
    *,
    restoring: bool,
) -> None:
    if pictures and "pictures" not in previous and not restoring:
        if _can_add_first_picture(folder, previous):
            return
    check_pictures(previous, pictures, restoring=restoring)


def _can_add_first_picture(folder: Path, previous: dict[str, Any]) -> bool:
    # Old builds have no input digests. A first paste is still safe if the
    # original pages are intact and none had a picture to substitute.
    pages = page_files(folder, (".svg", ".html"))
    entries = previous["pages"]
    if [p.name for p in pages] != [entry["page"] for entry in entries]:
        return False
    for page, entry in zip(pages, entries, strict=True):
        text = page.read_text(encoding="utf-8")
        if _source_hash(text) != entry["source"]:
            return False
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            return False
        if any(node.tag.rsplit("}", 1)[-1] in ("img", "image") for node in root.iter()):
            return False
    return True


def build_deck(
    pages_dir: Path,
    out: Path,
    *,
    sources: Sequence[Path] = (),
    resource_root: Path | None = None,
    replace_changes: bool = False,
    template: Path | None = None,
    recorded_as: str | None = "coscribe",
    panel_assets: Path | None = None,
    before_save: Callable[[Any], None] | None = None,
) -> BuildReport:
    """Compile every page in `pages_dir` into `out`, check it and record the build.

    `sources` are the files the deck's content comes from (for the number check); without any,
    that check is skipped. Raises `DeckChangedError` when `out` exists and is not exactly what
    these pages last built, unless `replace_changes`. The pages are recorded for undo as made
    by `recorded_as` ("coscribe", "you"); None records nothing (an undo itself).
    A panel candidate reads assets from `panel_assets`, its live folder. Such a build
    must pass compiler and schema checks before it can be published."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(out), tempfile.TemporaryDirectory(dir=out.parent, prefix=".pptx-build-") as work:
        return _build_and_publish(
            pages_dir,
            out,
            Path(work) / "build.pptx",
            sources=sources,
            resource_root=resource_root,
            replace_changes=replace_changes,
            template=template,
            recorded_as=recorded_as,
            panel_assets=panel_assets,
            before_save=before_save,
        )


def _template_copy(
    template: Path, folder: Path, candidate: Path
) -> tuple[Path, dict[str, str] | bool]:
    # Hash exactly what the compiler reads. Keep no private copy of a user's
    # example slides after this build, and never store an absolute location.
    data = template.read_bytes()
    copy = candidate.with_name("template.pptx")
    copy.write_bytes(data)
    try:
        relative = os.path.relpath(template.resolve(), folder.resolve())
    except ValueError:  # Another drive. The panel cannot rebuild it.
        return copy, True
    return copy, {"source": Path(relative).as_posix(), "sha256": hashlib.sha256(data).hexdigest()}


def _panel_template(record: Any, folder: Path, root: Path | None, candidate: Path) -> Path:
    source = record.get("source") if isinstance(record, dict) else None
    if not isinstance(source, str) or not source or PureWindowsPath(source).anchor or root is None:
        raise TemplateEdit("no verified template")
    try:
        path = (folder / source).resolve()
        if not path.is_relative_to(root.resolve()) or path.suffix.lower() not in {".pptx", ".potx"}:
            raise TemplateEdit("template outside workspace")
        copy, observed = _template_copy(path, folder, candidate)
    except (OSError, ValueError) as error:
        raise TemplateEdit("template unavailable") from error
    if observed != record:
        raise TemplateEdit("template changed")
    return copy


def _build_template(
    folder: Path,
    candidate: Path,
    template: Path | None,
    panel_assets: Path | None,
    root: Path | None,
    previous: dict[str, Any],
    sections: bool,
) -> tuple[Path | None, Any]:
    record = previous.get("template")
    if record and (panel_assets is not None or sections):
        assets = panel_assets or folder
        if template is not None and (
            not isinstance(record, dict)
            or not isinstance(record.get("source"), str)
            or (assets / record["source"]).resolve() != template.resolve()
        ):
            raise TemplateEdit("cannot switch templates on a converted deck")
        return _panel_template(record, assets, root, candidate), record
    if template is not None:
        return _template_copy(template, folder, candidate)
    return None, None


def _check_panel_pages(report: BuildReport) -> None:
    for number, page in enumerate(report.pages, 1):
        if page.unsafe_to_publish:
            raise UnsafeRebuild(
                "unsafe rebuild",
                slide=number,
                canvas=page.canvas_mismatch,
                picture=page.picture_error,
            )


def _build_and_publish(
    pages_dir: Path,
    out: Path,
    candidate: Path,
    *,
    sources: Sequence[Path],
    resource_root: Path | None,
    replace_changes: bool,
    template: Path | None,
    recorded_as: str | None,
    panel_assets: Path | None,
    before_save: Callable[[Any], None] | None,
) -> BuildReport:
    expected = _output_digest(out)
    manifest_path = pages_dir / MANIFEST
    if expected is not None:
        pages_folder(out)  # recover an interrupted panel publish before reading the record
    previous = read_manifest(manifest_path)
    if expected is not None and not replace_changes:
        try:
            _refuse_if_changed(out, previous, pages_dir)
        except _UnverifiedBuild as error:
            raise DeckChangedError(
                f"Cannot verify all parts of the older build of {out.name}"
            ) from error

    # Only a previously verified template can accompany card-generated sections.
    record = previous.get("template")
    files, sections = page_sources(pages_dir, None if record else template)
    template, template_record = _build_template(
        pages_dir, candidate, template, panel_assets, resource_root, previous, sections
    )
    texts = [(p.name, p.read_text(encoding="utf-8")) for p in files]
    source_texts, warnings = _source_texts(sources)
    assets, resource_root, recovering = retained_png.build_inputs(
        out,
        previous,
        files,
        pages_dir,
        resource_root,
        candidate.parent,
        panel_assets,
        existing=expected is not None,
        replace=replace_changes,
        template=template,
    )
    compiled = compile_sources(
        texts,
        candidate,
        sections=sections,
        assets=assets,
        resource_root=resource_root,
        template=template,
        source_texts=source_texts if sources else None,
        svg_compiler=compile_pages,
        before_save=before_save,
        fonts=previous.get("fonts", {}) if panel_assets is not None or recovering else None,
    )
    report = BuildReport(out, compiled.pages, warnings=warnings)
    pictures = picture_inputs(compiled.pages)
    if panel_assets is not None:
        _check_panel_pages(report)
        _check_panel_inputs(panel_assets, previous, pictures, restoring=recorded_as is None)
    if not sections:
        small = smaller_than_picture(sources, texts)
        for page in report.pages:
            page.warnings.extend(small.get(page.name, []))
    if (system := library_system(pages_dir)) is not None:
        strays = off_system(system, texts)
        for page in report.pages:
            page.warnings.extend(strays.get(page.name, []))
        if (logo := unplaced_logo(system, pages_dir, texts)) is not None:
            report.warnings.append(logo)

    manifest = build_manifest(
        report, candidate, texts, previous, pictures, template, compiled.fonts
    )
    retained_png.verify_rebuild(previous, manifest, recovering=recovering)
    assign_slide_ids(manifest, previous, files, restoring=recorded_as is None)
    if template_record:
        manifest["template"] = template_record
    failing = manifest["failing_builds"]
    if failing > _REPAIR_ROUNDS:
        report.warnings.append(
            f"build {failing} in a row with errors: stop repairing. The deck is written; tell the "
            "user which pages still have the problems above, so they can decide"
        )
    # A generation replacing a file-owned state needs exact redo across that boundary.
    replacement = candidate.read_bytes() if recorded_as and previous.get("file") else None
    if _output_digest(out) != expected:
        raise DeckChangedError(f"{out.name} changed during the build")
    replace_with_retry(candidate, out)
    write_manifest(pages_dir, manifest)
    if recorded_as is not None:
        try:
            record_state(pages_dir, files, recorded_as, replacement=replacement)
        except StateUnreadable as error:
            report.warnings.append(f"The deck is saved, but this build can't be undone: {error}")
    return report


def _matches_package(deck: Path, manifest: dict[str, Any]) -> bool:
    package = manifest["package"]
    if not isinstance(package, str) or not re.fullmatch("[0-9a-f]{64}", package):
        return False
    # Only a different archive needs a second pass through every member.
    return (
        manifest.get("archive") == _archive_digest(deck, package) or package_digest(deck) == package
    )


def matches_build(deck: Path, folder: Path, *, displayed: dict[str, Any] | None = None) -> bool:
    """Check the package and the complete manifest selected for this preview."""
    manifest = read_manifest(folder / MANIFEST)
    if manifest.get("deck") != str(deck.resolve()) and pages_folder(deck) != folder:
        return False
    # Another writer can publish while the preview loads. Do not pair a new
    # build's proof with the old page order, even when both packages are valid.
    if displayed is not None and displayed != manifest:
        return False
    if "package" in manifest and not _matches_package(deck, manifest):
        return False
    return slide_hashes(deck) == [page["slide"] for page in manifest["pages"]]


def built_from_pages(deck: Path) -> Path | None:
    """The pages folder next to `deck` whose last build wrote it, while every slide is still as
    that build wrote it (an edit since then was not checked by the build)."""
    folder = pages_folder(deck)
    if folder is None:
        return None
    return folder if matches_build(deck, folder) else None


def built_pages(deck: Path) -> list[Path] | None:
    """The SVG pages `deck` was built from, in slide order, while both the deck and the pages are
    as that build left them; None otherwise, and when a slide is a section."""
    folder = built_from_pages(deck)
    if folder is None:
        return None
    recorded = read_manifest(folder / MANIFEST)["pages"]
    pages = [folder / entry["page"] for entry in recorded]
    if any(page.suffix.lower() != ".svg" for page in pages):
        return None
    for page, entry in zip(pages, recorded, strict=True):
        if not page.is_file() or _source_hash(page.read_text(encoding="utf-8")) != entry["source"]:
            return None
    return pages


def built_slide_svg(deck: Path, index: int) -> str:
    """Slide `index` (from 0) of `deck` as the Slides panel draws it, its native charts and tables
    drawn from what the build wrote: a placeholder box reads to whoever checks a preview as a
    missing object. Its pictures keep the hrefs the page gives them."""
    from .view import slide_svg

    return slide_svg(deck, index, None)


def _reproduces_legacy_build(folder: Path, previous: dict[str, Any], package: str) -> bool:
    # Old receipts never tracked the theme, slide size or embedded workbooks.
    # Prove an exact match once, without trusting the current output as the baseline.
    if previous.get("template") or any(entry.get("template_shapes") for entry in previous["pages"]):
        return False
    files = page_files(folder, (".svg", ".html"))
    entries = previous["pages"]
    if (
        not files
        or any(p.is_symlink() for p in files)
        or [p.name for p in files] != [entry["page"] for entry in entries]
    ):
        return False
    texts = [(page.name, page.read_text(encoding="utf-8")) for page in files]
    if [_source_hash(text) for _, text in texts] != [entry["source"] for entry in entries]:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "original.pptx"

        def keep_fonts(prs: Any) -> None:
            set_deck_fonts(prs, previous.get("fonts", {}))

        if any(page.suffix.lower() == ".html" for page in files):
            report = compile_sections(
                texts, probe, resource_root=folder, sections_dir=folder, before_save=keep_fonts
            )
        else:
            report = compile_pages(
                texts, probe, resource_root=folder, svg_dir=folder, before_save=keep_fonts
            )
        if not report.ok or package_digest(probe) != package:
            return False
        # Only an exact reproduction can supply the missing legacy picture record.
        if "pictures" not in previous:
            previous["pictures"] = picture_inputs(report.pages)
        return True


def _refuse_if_changed(out: Path, previous: dict[str, Any], folder: Path) -> None:
    if previous.get("deck") != str(out.resolve()) and (not previous or pages_folder(out) != folder):
        raise DeckChangedError(
            f"{out.name} exists and was not built from these pages; building would replace it"
        )
    recorded = [entry["slide"] for entry in previous["pages"]]
    current = slide_hashes(out)
    if current != recorded:
        changed = [
            str(i)
            for i, (now, then) in enumerate(zip(current, recorded, strict=False), start=1)
            if now != then
        ]
        what = f"slides {', '.join(changed)} differ" if changed else "the slide count differs"
        raise DeckChangedError(
            f"{out.name} changed after it was built ({what}); building from the pages would "
            "throw those changes away"
        )
    if "package" in previous:
        if _matches_package(out, previous):
            return
    else:
        package = package_digest(out)
        if not _reproduces_legacy_build(folder, previous, package):
            raise _UnverifiedBuild("unverified package")
        # A panel save compares the same approved package again just before publication.
        previous["package"] = package
        return
    raise DeckChangedError(
        f"{out.name} changed after it was built. Rebuilding would discard other package changes"
    )


def _source_texts(sources: Sequence[Path]) -> tuple[list[str], list[str]]:
    texts, problems = [], []
    for path in sources:
        try:
            texts.append(source_text(path))
        except Exception as e:  # one unreadable source must not stop the build
            problems.append(
                f"source {path.name} could not be read ({e}); its numbers are not known"
            )
    return texts, problems
