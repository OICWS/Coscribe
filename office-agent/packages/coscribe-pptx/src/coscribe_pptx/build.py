"""Build a folder of page sources and record exactly what was compiled."""

from __future__ import annotations

import re
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from pptx import Presentation

from ._output import write_atomically
from .chart_checks import check_charts
from .checker import check_deck
from .compiler import CompileReport, PageReport, compile_pages
from .manifest import (
    MANIFEST,
    archive_digest,
    claim_pages,
    output_digest,
    package_digest,
    picture_inputs,
    read_manifest,
    slide_digest,
    source_hash,
    write_manifest,
)
from .sections import check_sections, compile_sections
from .slide_assets import asset_digest
from .slide_drawing import drawing_digest, shape_keys
from .theme import set_deck_fonts

# A picture a page places: an SVG page's <image href>, a section's <img src>.
PICTURE = re.compile(r"""(?:href|src)\s*=\s*["']([^"'#?]+)["']""")


@dataclass
class BuildReport:
    path: Path
    pages: list[PageReport]
    # Pages whose source differs from the last build (all of them on a first build).
    changed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    charts: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(not page.errors for page in self.pages) and all(
            chart["schema"] == "valid" and chart["data"] == "consistent" for chart in self.charts
        )

    def warning_count(self) -> int:
        return len(self.warnings) + sum(len(page.warnings) for page in self.pages)

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "ok": self.ok,
            "slides": len(self.pages),
            **({"charts": self.charts} if self.charts else {}),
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


def picture_references(text: str) -> list[str]:
    """The files a page's own `<image>` and `<img>` elements draw. The same words in its text,
    notes, links or comments are only words."""
    try:
        elements = ET.fromstring(text).iter()
    except ET.ParseError:  # the build reports the page; what it places is still a picture
        return PICTURE.findall(text)
    return [
        value
        for element in elements
        if str(element.tag).rsplit("}", 1)[-1] in ("image", "img")
        for name, value in element.attrib.items()
        if name.rsplit("}", 1)[-1] in ("href", "src") and not value.startswith(("#", "data:"))
    ]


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
        for ref in picture_references(text):
            ref = ref.removeprefix("./")
            if "/" not in ref and "\\" not in ref:
                named.add(ref.lower())
    return named


def sources(pages_dir: Path, template: Path | None) -> tuple[list[Path], bool]:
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
    if sections and template is not None:
        raise ValueError("a deck with sections is not built on a template")
    return found, sections


def compile_sources(
    texts: list[tuple[str, str]],
    candidate: Path,
    *,
    sections: bool,
    assets: Path,
    resource_root: Path | None,
    template: Path | None = None,
    source_texts: Sequence[str] | None = None,
    svg_compiler: Callable[..., CompileReport] = compile_pages,
    before_save: Callable[[Any], None] | None = None,
    fonts: dict[str, str] | None = None,
) -> CompileReport:
    """`fonts` are the theme fonts an edit of one slide keeps (`set_deck_fonts`)."""
    set_fonts: dict[str, str] = {}

    def finish(prs: Any) -> None:
        if template is None:
            set_fonts.update(set_deck_fonts(prs, fonts))
        if before_save is not None:
            before_save(prs)

    if sections:
        compiled = compile_sections(
            texts,
            candidate,
            resource_root=resource_root,
            sections_dir=assets,
            template=template,
            before_save=finish,
        )
    else:
        compiled = svg_compiler(
            texts,
            candidate,
            resource_root=resource_root,
            svg_dir=assets,
            template=template,
            before_save=finish,
        )
    compiled.fonts = set_fonts
    (check_sections if sections else check_deck)(compiled, source_texts)
    return compiled


def build_manifest(
    report: BuildReport,
    candidate: Path,
    texts: list[tuple[str, str]],
    previous: dict[str, Any],
    pictures: dict[str, str],
    template: Path | None = None,
    fonts: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Record the staged file, since another program might edit it just after publication."""
    before = {entry["page"]: entry["source"] for entry in previous.get("pages", [])}
    hashes = [source_hash(text) for _name, text in texts]
    report.changed = [
        name for (name, _), h in zip(texts, hashes, strict=True) if before.get(name) != h
    ]
    failing = previous.get("failing_builds", 0) + 1 if not report.ok else 0
    slides = Presentation(str(candidate)).slides
    package = package_digest(candidate)
    return {
        "deck": str(report.path.resolve()),
        "failing_builds": failing,
        "pictures": pictures,
        **({"template": True} if template is not None else {}),
        **({"fonts": fonts} if fonts else {}),
        "pages": [
            {
                "page": name,
                "source": source,
                "slide": slide_digest(slide),
                "assets": asset_digest(slide),
                "drawing": drawing_digest(slide),
                "powerpoint_id": slide.slide_id,
                "slide_part": str(slide.part.partname),
                "shape_keys": shape_keys(slide),
            }
            | ({"picture_inputs": picture_inputs([page])} if page.image_inputs else {})
            | ({"template_shapes": page.template_shapes} if page.template_shapes else {})
            for (name, _), source, slide, page in zip(
                texts, hashes, slides, report.pages, strict=True
            )
        ],
        "package": package,
        "archive": archive_digest(candidate, package),
    }


def build_deck(pages_dir: Path, out: Path) -> BuildReport:
    """Compile the folder, refusing to replace an unknown or externally edited deck."""
    if out.suffix.lower() != ".pptx":
        raise ValueError("The output must be a .pptx file")
    with claim_pages(pages_dir):
        return _build_claimed(pages_dir, out)


def _build_claimed(pages_dir: Path, out: Path) -> BuildReport:
    files, sections = sources(pages_dir, None)
    previous = read_manifest(pages_dir / MANIFEST)
    expected = output_digest(out)
    if expected is not None and (
        previous.get("deck") != str(out.resolve()) or previous.get("package") != package_digest(out)
    ):
        raise ValueError(f"{out.name} was edited or built elsewhere. Choose another output.")
    texts = [(path.name, path.read_text(encoding="utf-8")) for path in files]
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".pptx-build-") as work:
        candidate = Path(work) / "build.pptx"
        compiled = compile_sources(
            texts, candidate, sections=sections, assets=pages_dir, resource_root=pages_dir
        )
        report = BuildReport(out, compiled.pages)
        record = build_manifest(
            report,
            candidate,
            texts,
            previous,
            picture_inputs(report.pages),
            fonts=compiled.fonts,
        )
        write_manifest(Path(work), record, destination=pages_dir)
        if output_digest(out) != expected:
            raise ValueError(f"{out.name} changed during the build")
        candidate.replace(out)
        data = (Path(work) / MANIFEST).read_bytes()
        write_atomically(pages_dir / MANIFEST, lambda tmp: tmp.write_bytes(data))
    return report


def check_file(path: Path, expected_charts: str = "") -> BuildReport:
    """Check a saved presentation without its source folder or a rebuild."""
    slides = Presentation(str(path)).slides
    pages = [PageReport(f"Slide {n}", shapes=len(s.shapes)) for n, s in enumerate(slides, 1)]
    check_deck(CompileReport(path, pages), measured_lines=False)
    return BuildReport(path, pages, charts=check_charts(slides, pages, expected_charts))
