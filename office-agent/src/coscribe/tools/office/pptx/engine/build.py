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
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx.checker import check_deck
from coscribe_pptx.compiler import PageReport, compile_pages
from coscribe_pptx.section_format import SectionError, TemplateEdit, UnsafeRebuild
from coscribe_pptx.sections import check_sections, compile_sections

from ...._file_locks import replace_with_retry
from ...._presentation_record import MANIFEST as MANIFEST
from ...._presentation_record import (
    package_digest,
    pages_folder,
    read_manifest,
    write_manifest,
)
from ...._presentation_record import slide_hashes as slide_hashes
from .design_check import PICTURE, library_system, off_system, unplaced_logo
from .history import record_state
from .picture_inputs import check_pictures, picture_inputs
from .picture_sizes import smaller_than_picture
from .source_text import source_text
from .svg_to_section import convert_page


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


@dataclass
class BuildReport:
    path: Path
    pages: list[PageReport]
    # Pages whose source differs from the last build (all of them on a first build).
    changed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(not page.errors for page in self.pages)

    def warning_count(self) -> int:
        return len(self.warnings) + sum(len(page.warnings) for page in self.pages)

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "ok": self.ok,
            "slides": len(self.pages),
            "changed_pages": self.changed,
            "pages": [
                {
                    "page": page.name,
                    "shapes": page.shapes,
                    **({"errors": page.errors} if page.errors else {}),
                    **({"warnings": page.warnings} if page.warnings else {}),
                }
                for page in self.pages
            ],
            **({"warnings": self.warnings} if self.warnings else {}),
        }


def page_files(pages_dir: Path, suffix: str | tuple[str, ...] = ".svg") -> list[Path]:
    """The folder's pages in order: by file name, numbers compared as numbers, so `2.svg`
    comes before `10.svg`. `suffix` is ".html" for slide sections, or a tuple of suffixes."""

    def key(path: Path) -> list[Any]:
        return [
            int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", path.name)
        ]

    suffixes = (suffix,) if isinstance(suffix, str) else suffix
    found = [p for p in pages_dir.iterdir() if p.is_file() and p.suffix.lower() in suffixes]
    pictures = _placed_pictures(found)
    return sorted((p for p in found if p.name.lower() not in pictures), key=key)


def _placed_pictures(files: Sequence[Path]) -> set[str]:
    """The names of files beside the pages that a page places as a picture (a logo copied in
    as `logo.svg`): a picture, not a slide, though it has a page's suffix."""
    named: set[str] = set()
    for file in files:
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for ref in PICTURE.findall(text):
            ref = ref.removeprefix("./")
            if "/" not in ref and "\\" not in ref:
                named.add(ref.lower())
    return named


def _sources(pages_dir: Path, *, on_template: bool) -> tuple[list[Path], bool]:
    """The folder's slide files in order and whether any is a section. SVG pages and sections
    share a deck (decision 0016), each slide one file, so a name held by both is refused."""
    found = page_files(pages_dir, (".svg", ".html"))
    if not found:
        raise ValueError(f"no .svg pages or .html sections in {pages_dir}")
    stems = [p.stem.lower() for p in found]
    twice = sorted({p.stem for p in found if stems.count(p.stem.lower()) > 1})
    if twice:
        raise ValueError(
            f"{', '.join(twice)}: a slide is one file, either the .svg page or the .html section"
        )
    sections = any(p.suffix.lower() == ".html" for p in found)
    if sections and on_template:
        raise ValueError("a deck with sections is not built on a template")
    return found, sections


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
) -> BuildReport:
    """Compile every page in `pages_dir` into `out`, check it and record the build.

    `sources` are the files the deck's content comes from (for the number check); without any,
    that check is skipped. Raises `DeckChangedError` when `out` exists and is not exactly what
    these pages last built, unless `replace_changes`. The pages are recorded for undo as made
    by `recorded_as` ("coscribe", "you"); None records nothing (an undo itself).
    A panel candidate reads assets from `panel_assets`, its live folder. Such a build
    must pass compiler and schema checks before it can be published."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".pptx-build-") as work:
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
    return copy, {"source": Path(relative).as_posix(), "sha256": _sha(data)}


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
) -> tuple[Path | None, Any]:
    if panel_assets is not None and (record := previous.get("template")):
        return _panel_template(record, panel_assets, root, candidate), record
    if template is not None:
        return _template_copy(template, folder, candidate)
    return None, None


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
) -> BuildReport:
    expected = _output_digest(out)
    manifest_path = pages_dir / MANIFEST
    if expected is not None:
        pages_folder(out)  # a deck renamed outside coscribe gets its record back first
    previous = read_manifest(manifest_path)
    # Reject incompatible sources before opening a template that may be absent.
    files, sections = _sources(
        pages_dir,
        on_template=template is not None or bool(panel_assets and previous.get("template")),
    )
    template, template_record = _build_template(
        pages_dir, candidate, template, panel_assets, resource_root, previous
    )
    if expected is not None and not replace_changes:
        try:
            _refuse_if_changed(out, previous, pages_dir)
        except _UnverifiedBuild as error:
            raise DeckChangedError(
                f"Cannot verify all parts of the older build of {out.name}"
            ) from error

    texts = [(p.name, p.read_text(encoding="utf-8")) for p in files]
    assets = panel_assets or pages_dir
    if sections:
        compiled = compile_sections(
            texts, candidate, resource_root=resource_root, sections_dir=assets
        )
    else:
        compiled = compile_pages(
            texts, candidate, resource_root=resource_root, svg_dir=assets, template=template
        )
    report = BuildReport(out, compiled.pages)
    source_texts, report.warnings = _source_texts(sources)
    (check_sections if sections else check_deck)(compiled, source_texts if sources else None)
    pictures = picture_inputs(compiled.pages)
    if panel_assets is not None:
        if any(page.unsafe_to_publish for page in compiled.pages):
            raise UnsafeRebuild("unsafe rebuild")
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

    before = {entry["page"]: entry["source"] for entry in previous.get("pages", [])}
    hashes = [_source_hash(text) for _name, text in texts]
    report.changed = [
        name for (name, _), h in zip(texts, hashes, strict=True) if before.get(name) != h
    ]
    failing = previous.get("failing_builds", 0) + 1 if not report.ok else 0
    if failing > _REPAIR_ROUNDS:
        report.warnings.append(
            f"build {failing} in a row with errors: stop repairing. The deck is written; tell the "
            "user which pages still have the problems above, so they can decide"
        )
    # Record only what we wrote. Another program can change the live file
    # during compilation, or as soon as the replacement becomes visible.
    slides = slide_hashes(candidate)
    package = package_digest(candidate)
    manifest = {
        "deck": str(out.resolve()),
        "failing_builds": failing,
        "pictures": pictures,
        **({"template": template_record} if template_record else {}),
        "pages": [
            {"page": name, "source": source, "slide": slide}
            | ({"template_shapes": page.template_shapes} if page.template_shapes else {})
            for (name, _), source, slide, page in zip(
                texts, hashes, slides, compiled.pages, strict=True
            )
        ],
        "package": package,
        "archive": _archive_digest(candidate, package),
    }
    if _output_digest(out) != expected:
        raise DeckChangedError(f"{out.name} changed during the build")
    replace_with_retry(candidate, out)
    write_manifest(pages_dir, manifest)
    if recorded_as is not None:
        record_state(pages_dir, files, recorded_as)
    return report


def _archive_digest(deck: Path, package: str) -> str:
    # Bind the fast check to the recorded content digest. An intact ZIP must
    # not make a damaged package record look valid.
    with deck.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256")
    digest.update(package.encode("ascii"))
    return digest.hexdigest()


def _output_digest(out: Path) -> str | None:
    """Even a confirmed replacement is for the bytes at the start of this build."""
    try:
        return _archive_digest(out, "")
    except FileNotFoundError:
        return None


def _matches_package(deck: Path, manifest: dict[str, Any]) -> bool:
    package = manifest["package"]
    if not isinstance(package, str) or not re.fullmatch("[0-9a-f]{64}", package):
        return False
    # Only a different archive needs a second pass through every member.
    return (
        manifest.get("archive") == _archive_digest(deck, package) or package_digest(deck) == package
    )


def matches_build(
    deck: Path, folder: Path, *, displayed: list[dict[str, Any]] | None = None
) -> bool:
    """Check the saved package and the page list, if the caller already selected one."""
    manifest = read_manifest(folder / MANIFEST)
    if manifest.get("deck") != str(deck.resolve()):
        return False
    # Another writer can publish while the preview loads. Do not pair a new
    # build's proof with the old page order, even when both packages are valid.
    if displayed is not None and displayed != manifest["pages"]:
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
        if any(page.suffix.lower() == ".html" for page in files):
            report = compile_sections(texts, probe, resource_root=folder, sections_dir=folder)
        else:
            report = compile_pages(texts, probe, resource_root=folder, svg_dir=folder)
        if not report.ok or package_digest(probe) != package:
            return False
        # Only an exact reproduction can supply the missing legacy picture record.
        if "pictures" not in previous:
            previous["pictures"] = picture_inputs(report.pages)
        return True


def _refuse_if_changed(out: Path, previous: dict[str, Any], folder: Path) -> None:
    if previous.get("deck") != str(out.resolve()):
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


def _source_hash(text: str) -> str:
    """Of the text as the build reads it: Python's newline translation makes a page saved with
    CRLF (Windows) the same text as one saved with LF, so the raw bytes must not be hashed."""
    return _sha(text.encode("utf-8"))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
