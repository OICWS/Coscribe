"""Recover one absent SVG input only from its verified owning slide."""

from __future__ import annotations

import hashlib
import re
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx.compiler import SVG_NS
from coscribe_pptx.manifest import slide_digest, source_hash
from coscribe_pptx.section_format import UnsafeRebuild
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

SIMPLE = {f"{{{SVG_NS}}}{tag}" for tag in ("svg", "rect", "text", "image")}


class UnavailablePicture(UnsafeRebuild):
    def __init__(self, number: int) -> None:
        super().__init__("unverified linked picture")
        self.slide = number
        self.reason = "slide_picture"
        self.user_message = (
            f"Change not saved. Restore the original picture on slide {number} and try again."
        )


def verify_rebuild(previous: dict[str, Any], current: dict[str, Any], *, recovering: bool) -> None:
    if not recovering:
        return
    # Recovery is only a way to reproduce the saved deck. Never publish a
    # degraded preview or accept new content on the strength of old evidence.
    if current["failing_builds"] or any(
        current[key] != previous[key] for key in ("package", "pages", "pictures")
    ):
        raise UnsafeRebuild("cannot reproduce saved slides from retained picture")


def _absent(folder: Path, root: Path, href: str) -> bool:
    if not re.fullmatch(r"(?:assets/)?[a-z0-9_-][a-z0-9_.-]*\.png", href, re.I | re.ASCII):
        return False
    path = folder.resolve() / href
    if not path.is_relative_to(root.resolve()) or path.parent.resolve() != path.parent:
        return False
    try:
        path.lstat()  # A dangling link is not a missing file.
    except FileNotFoundError:
        return True
    return False


def recover(
    deck: bytes | Path,
    manifest: dict[str, Any],
    index: int,
    page: Path,
    folder: Path,
    root: Path,
    href: str,
) -> bytes | None:
    if (
        not _absent(folder, root, href)
        or manifest.get("template")
        or manifest.get("failing_builds") != 0
    ):
        return None
    entries = manifest.get("pages", [])
    key = hashlib.sha256(href.encode()).hexdigest()
    owners = [i for i, e in enumerate(entries) if e.get("picture_inputs")]
    if owners != [index]:
        return None
    entry = entries[index]
    package = manifest.get("package")
    if (
        entry["page"] != page.name
        or page.suffix != ".svg"
        or entry["source"] != source_hash(page.read_text(encoding="utf-8"))
        or entry["picture_inputs"] != manifest.get("pictures")
        or not isinstance(package, str)
        or not re.fullmatch("[a-f0-9]{64}", package)
    ):
        return None
    data = deck.read_bytes() if isinstance(deck, Path) else deck
    digest = hashlib.sha256(data)
    digest.update(package.encode("ascii"))
    if digest.hexdigest() != manifest.get("archive"):
        return None
    slides = Presentation(BytesIO(data)).slides
    if len(slides) != len(entries):
        return None
    slide = slides[index]
    if slide_digest(slide) != entry["slide"]:
        return None
    images = [rel for rel in slide.part.rels.values() if rel.reltype == RT.IMAGE]
    if len(images) != 1 or images[0].is_external:
        return None
    part = images[0].target_part
    if part.content_type != "image/png" or entry["picture_inputs"] != {
        key: hashlib.sha256(part.blob).hexdigest()
    }:
        return None
    return bytes(part.blob)


def build_inputs(
    out: Path,
    previous: dict[str, Any],
    files: list[Path],
    folder: Path,
    root: Path | None,
    work: Path,
    panel_assets: Path | None,
    *,
    existing: bool,
    replace: bool,
    template: Path | None,
) -> tuple[Path, Path | None, bool]:
    if not existing or replace or panel_assets is not None or template is not None:
        return panel_assets or folder, root, False
    source = assets(out, previous, files, folder, root or folder, work / "retained")
    if source == folder:
        return folder, root, False
    return source, source, True


def assets(
    deck: Path | bytes,
    manifest: dict[str, Any],
    files: list[Path],
    folder: Path,
    root: Path,
    scratch: Path,
) -> Path:
    """Private compiler input for a rebuild of unchanged sources or title history."""
    if not any(e.get("picture_inputs") for e in manifest.get("pages", [])):
        return folder
    refs = []
    for i, page in enumerate(files):
        if page.suffix != ".svg":
            return folder
        try:
            svg = ET.fromstring(page.read_bytes())
        except ET.ParseError:
            return folder
        for node in svg.iter():
            if node.tag not in SIMPLE:
                return folder
            if node.tag == f"{{{SVG_NS}}}image":
                refs.append((i, page, node.get("href", "")))
    if len(refs) != 1:
        return folder
    index, owner, href = refs[0]
    data = recover(deck, manifest, index, owner, folder, root, href)
    if data is None:
        return folder
    scratch.mkdir()
    target = scratch / ("assets" if href.startswith("assets/") else "") / Path(href).name
    target.parent.mkdir(exist_ok=True)
    with target.open("xb") as stream:
        stream.write(data)
    return scratch
