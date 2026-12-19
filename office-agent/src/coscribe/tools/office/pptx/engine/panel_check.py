"""Bind a panel operation to the compiler's intended parts before it writes the ZIP."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from coscribe_pptx._page_scale import scale_charts
from coscribe_pptx.section_format import TEXT_TAGS, Section, local, text_element
from coscribe_pptx.sections import planned_shape_properties
from coscribe_pptx.verification import EditScope, VerificationError
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.serialized import _ContentTypesItem

from .history import slide_id

Receipt = dict[str, list[str]]


def _images(part: Any) -> dict[str, bytes]:
    # The media filenames are numbered by first use, so compare resolved content.
    return {
        rel.rId: rel.target_part.blob
        for rel in part.rels.values()
        if rel.reltype == RT.IMAGE and not rel.is_external
    }


def _workbook(blob: bytes) -> dict[str, bytes]:
    """Ignore ZIP metadata and the chart writer's own two timestamps only."""
    result = {}
    try:
        with ZipFile(BytesIO(blob)) as book:
            for member in book.infolist():
                name = member.filename
                if name in result:
                    raise VerificationError("Ambiguous embedded workbook")
                data = book.read(member)
                if name == "docProps/core.xml":
                    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False))
                    for key in ("created", "modified"):
                        stamp = root.find(f"{{http://purl.org/dc/terms/}}{key}")
                        if stamp is not None:
                            stamp.text = None
                    data = etree.tostring(root)
                result[name] = sha256(data).digest()
    except (BadZipFile, etree.XMLSyntaxError) as exc:
        raise VerificationError("Invalid embedded workbook") from exc
    return result


def _dependencies(part: Any, scale: float) -> dict[tuple[str, str], Any]:
    # A move reassigns part filenames. Follow each relationship on this slide
    # instead, including the workbook behind each chart, before accepting a plan.
    found = {}
    for rel in part.rels.values():
        if rel.reltype != RT.NOTES_SLIDE and not rel.reltype.endswith(("/chart", "/chartEx")):
            continue
        if rel.is_external:
            raise VerificationError("External chart or notes relationship")
        target = rel.target_part
        data = target.blob
        if scale != 1 and rel.reltype != RT.NOTES_SLIDE:
            name = str(target.partname).lstrip("/")
            charts = {name: data}
            scale_charts(charts, scale)
            data = charts[name]
        root = etree.fromstring(
            data, etree.XMLParser(resolve_entities=False, remove_blank_text=True)
        )
        children = {}
        for child in target.rels.values():
            if child.reltype == RT.SLIDE and child.target_part is part:
                continue  # Notes point back to this slide, including after a move.
            if child.is_external:
                value = child.target_ref
            else:
                value = child.target_part.blob
                if child.reltype == RT.PACKAGE:
                    value = _workbook(value)
            children[child.rId, child.reltype] = value
        found[rel.rId, rel.reltype] = (etree.tostring(root, method="c14n"), children)
    return found


def _same_slide(old: bytes, new: bytes, scale: float) -> bool:
    if old == new:
        return True
    # python-pptx removes indentation on read. Preserve all run text and only
    # normalize lengths when a legacy full-HD SVG switches to section coordinates.
    parser = etree.XMLParser(resolve_entities=False, remove_blank_text=True)
    before, after = (etree.fromstring(data, parser) for data in (old, new))
    if scale != 1:
        for a, b in zip(before.iter(), after.iter(), strict=False):
            for attr in ("x", "y", "cx", "cy", "sz", "w", "h", "blurRad", "dist", "rad"):
                x, y = a.get(attr), b.get(attr)
                if x and y and x != y and abs(int(x) * scale - int(y)) <= 1:
                    b.set(attr, x)
    return bool(etree.tostring(before, method="c14n") == etree.tostring(after, method="c14n"))


def _artwork(shapes: list[Any]) -> list[str]:
    # template.renumber allocates IDs above the last page object. Compare by
    # position within the copied artwork, keeping each connector's actual target.
    copies = [deepcopy(shape.element) for shape in shapes]
    ids: dict[str, str] = {}
    for element in copies:
        for node in element.xpath(".//p:cNvPr"):
            old = node.get("id")
            if not old or old in ids:
                raise VerificationError("Ambiguous template artwork ID")
            ids[old] = f"art-{len(ids)}"
            node.set("id", ids[old])
    for element in copies:
        for link in element.xpath(".//a:stCxn | .//a:endCxn"):
            target = link.get("id")
            if target in ids:
                link.set("id", ids[target])
    return [element.xml for element in copies]


class PanelCheck:
    """Retained positions refer to the old slide, even if its part number changes."""

    def __init__(self, deck: Path, retained: list[int | None], requested: list[str]) -> None:
        self.original = deck.read_bytes()
        self.prs = Presentation(BytesIO(self.original))
        self.scope = EditScope(self.prs)
        self.retained = retained
        self.requested = requested
        self.planned: dict[str, bytes | None] = {}
        self.unverified: list[str] = []
        self.collateral: list[str] = []
        self.restored_pictures: set[str] = set()
        self.text: dict[str, str] = {}
        self.template_shapes = 0
        self.shapes: list[tuple[str | None, bytes]] = []

    @classmethod
    def page(cls, deck: Path, count: int, index: int, fields: list[str]) -> PanelCheck:
        return cls(deck, [i if i != index else None for i in range(count)], fields)

    def bind_section(self, section: Section, template_shapes: int) -> None:
        # The page may be reflowed or converted from SVG, so geometry can change
        # together. Named text still has to match its own submitted object.
        self.template_shapes = template_shapes
        self.shapes = planned_shape_properties(section)
        for element, style in section.elements:
            key = element.get("id")
            if key and local(element) in TEXT_TAGS:
                paragraphs = text_element(element, style, section).paragraphs
                self.text[key] = "\n".join("".join(r.text for r in p.runs) for p in paragraphs)

    def _check_objects(self, prior: Any, slide: Any, number: int) -> None:
        shapes = list(slide.shapes)
        if self.template_shapes:
            old = list(prior.shapes)[: self.template_shapes]
            copied = shapes[: self.template_shapes]
            if _artwork(old) != _artwork(copied):
                self.collateral.append(f"template artwork slide {number}")
        if self.shapes:
            # Only a shape's own submitted properties authorize its rendering.
            # Older sections may still have anonymous shapes. Match each once.
            names = {key for key, _ in self.shapes if key}
            actual_shapes = Counter(
                (
                    shape.name if shape.name in names else None,
                    etree.tostring(props, method="c14n", exclusive=True),
                )
                for shape in shapes[self.template_shapes :]
                for props in shape.element.xpath("./p:spPr")
            )
            for key, _ in Counter(self.shapes) - actual_shapes:
                self.collateral.append(f"shape slide {number} object {key or '(anonymous)'}")
        if self.text:
            # Reading shape.text can create a text body in a drawing. Inspect
            # existing text nodes without changing the presentation being checked.
            actual = {
                shape.name: "\n".join(
                    "".join(
                        "\n" if node.tag.endswith("}br") else node.text or ""
                        for node in paragraph.xpath("./a:r/a:t | ./a:br")
                    )
                    for paragraph in shape.element.xpath("./p:txBody/a:p")
                )
                for shape in shapes[self.template_shapes :]
                if shape.name in self.text
            }
            for key, expected in self.text.items():
                if actual.get(key) != expected:
                    self.collateral.append(f"text slide {number} object {key}")

    @classmethod
    def history(
        cls, deck: Path, manifest: dict[str, Any], restored: list[Path], state: dict[str, Any]
    ) -> PanelCheck:
        from coscribe_pptx.manifest import source_hash

        # Only the checked history snapshot can name changed pages. Never infer
        # permission from differences in the candidate returned by the writer.
        old = {slide_id(manifest, Path(p["page"]).stem): i for i, p in enumerate(manifest["pages"])}
        ids = [slide_id(state, page.stem) for page in restored]
        requested = ["slide order"] if list(old) != ids else []
        retained = []
        for number, (key, page) in enumerate(zip(ids, restored, strict=True), 1):
            index = old.get(key)
            if index is None or (
                manifest["pages"][index]["source"] != source_hash(page.read_text(encoding="utf-8"))
            ):
                requested.append(f"restore slide {number}")
                index = None
            retained.append(index)
        check = cls(deck, retained, requested)
        old_images = manifest.get("pictures", {})
        check.restored_pictures = {
            digest
            for key, digest in state.get("pictures", {}).items()
            if old_images.get(key) != digest
        }
        return check

    def capture(self, prs: Any) -> None:
        """Bind exact pre-serialization bytes for affected slides and their dependencies."""
        slides = list(prs.slides)
        if len(slides) != len(self.retained):
            raise VerificationError("PowerPoint save refused, collateral slide count")
        originals = list(self.prs.slides)
        size = self.prs.slide_width, self.prs.slide_height
        new_size = prs.slide_width, prs.slide_height
        scale = 1.0
        if size != new_size:
            if {size, new_size} != {(18288000, 10287000), (12192000, 6858000)}:
                raise VerificationError("PowerPoint save refused, collateral canvas change")
            scale = prs.slide_width / self.prs.slide_width
            self.unverified.append("Visual fidelity after full-HD conversion")
        for number, (prior, slide) in enumerate(zip(self.retained, slides, strict=True), 1):
            if prior != number - 1:
                self.scope.requested.add(str(slide.part.partname).lstrip("/"))
            if prior is None:
                if self.text or self.shapes or self.template_shapes:
                    self._check_objects(originals[number - 1], slide, number)
                continue
            old = originals[prior].part
            if not _same_slide(old.blob, slide.part.blob, scale):
                self.collateral.append(f"slide {number}")
            if _dependencies(old, scale) != _dependencies(slide.part, 1):
                self.collateral.append(f"chart or notes slide {number}")
            images, saved = _images(old), _images(slide.part)
            if images != saved:
                if images.keys() == saved.keys() and all(
                    images[key] == data or sha256(data).hexdigest() in self.restored_pictures
                    for key, data in saved.items()
                ):
                    self.requested.append(f"restore picture slide {number}")
                else:
                    self.collateral.append(f"picture slide {number}")

        notes_changed = any(s.has_notes_slide for s in originals) != any(
            s.has_notes_slide for s in slides
        )
        self._bind_parts(prs, len(slides) != len(originals) or scale != 1, notes_changed)

    def _bind_parts(self, prs: Any, reordered: bool, notes_changed: bool) -> None:
        # The compiler can renumber resources, notes, and relationships when
        # slides move. Themes, masters, layouts and other parts remain protected.
        parts = list(prs.part.package.iter_parts())
        plan = self.planned
        prefixes = (
            "ppt/slides/",
            "ppt/notesSlides/",
            "ppt/media/",
            "ppt/charts/",
            "ppt/embeddings/",
        )
        # A first or last speaker note adds or retires its master and theme.
        with ZipFile(BytesIO(self.original)) as package:
            names = set(package.namelist())
        emitted = {str(p.partname).lstrip("/") for p in parts}
        note_parts = {
            name
            for name in names ^ emitted
            if notes_changed and name.startswith(("ppt/notesMasters/", "ppt/theme/"))
        }
        for name in names:
            if name.startswith(prefixes) or name in note_parts:
                plan[name] = None
        for part in parts:
            name = str(part.partname).lstrip("/")
            if (
                name.startswith(prefixes)
                or name in note_parts
                or (part is prs.part and (reordered or notes_changed))
            ):
                plan[name] = part.blob
                if part.rels:
                    plan[str(part.partname.rels_uri).lstrip("/")] = part.rels.xml
        plan["[Content_Types].xml"] = etree.tostring(_ContentTypesItem.xml_for(parts))
        self.scope.consequences.update(plan)

    def verify(self, candidate: Path) -> Receipt:
        # Let build checks report a stale asset or invalid source first.
        if self.collateral:
            raise VerificationError(
                "PowerPoint save refused, collateral changes: " + ", ".join(self.collateral)
            )
        if not self.planned:
            raise VerificationError("Missing panel build plan")
        receipt = self.scope.verify(self.original, candidate.read_bytes(), self.planned)
        # A no-op must not claim that a named object changed. Translate the
        # verified part locations back to the caller's stable source identifiers.
        if receipt["requested"] or receipt["allowed_consequences"]:
            receipt["requested"] = self.requested
        receipt["unverified"] = self.unverified
        return receipt
