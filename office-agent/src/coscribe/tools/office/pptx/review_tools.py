"""Toolkit methods for reading, previewing, delivery checks and theme colours."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, cast

from coscribe_pptx.theme import (
    THEME_SCHEME_SLOTS,
    parse_theme_color_slots,
    read_scheme_color,
    set_scheme_color,
)

from ..._changed_slides import (
    changed_slides,
    deck_look,
    register_slide_picture,
    unsupported_picture,
)
from ..._file_locks import locked_by_path
from ..._presentation_record import MANIFEST, pages_folder
from ..._revisions import TurnCheck, _revision, mark_this_turn
from ..._thumbnail import LOOK, LOOK_AT_MOST, picture_of_slides
from .qa import (
    preview_deck,
)
from .reading import render_slide
from .toolkit_base import ToolkitBase

if TYPE_CHECKING:
    pass


def _preview_basis(deck: Path) -> tuple[Path | None, bytes | None, bool] | None:
    """Distinguish no build record from a record we cannot reliably compare."""
    from .engine.build import matches_build

    try:
        folder = pages_folder(deck)
        if folder is None:
            return None, None, False
        digest = _revision(folder / MANIFEST)
        if digest is not None:
            return folder, digest, matches_build(deck, folder)
    except (OSError, ValueError, KeyError):
        return None
    return None


def _said_of(shown: list[int], left: list[int]) -> str:
    said = (
        f"Below, as they look now: the slides changed since you last saw them "
        f"({', '.join(map(str, shown))}). They need no ViewImage, save for a detail too small here."
    )
    if left:
        said += f" Changed too: {', '.join(map(str, left))}; call PreviewSlides again to see them."
    return said


class ReviewToolsMixin(ToolkitBase):
    @locked_by_path
    def read_pptx_theme_colors(self, path: str) -> dict[str, object]:
        from lxml import etree
        from pptx import Presentation
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        from pptx.oxml.ns import qn

        file_path = self._check_readable(path)
        prs = Presentation(str(file_path))
        master = prs.slide_masters[0]
        theme_part = master.part.part_related_by(RT.THEME)
        root = etree.fromstring(theme_part.blob)
        clr_scheme = root.find(f".//{qn('a:clrScheme')}")
        colors: dict[str, object] = dict.fromkeys(THEME_SCHEME_SLOTS)
        if clr_scheme is not None:
            for slot in THEME_SCHEME_SLOTS:
                colors[slot] = read_scheme_color(clr_scheme, slot)
        return {"path": self._scope.relative(file_path), "colors": colors}

    def read_pptx_design(self, path: str) -> dict[str, object]:
        from lxml import etree
        from pptx import Presentation
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        from pptx.oxml.ns import qn

        file_path = self._check_readable(path)
        prs = Presentation(str(file_path))
        master = prs.slide_masters[0]
        root = etree.fromstring(master.part.part_related_by(RT.THEME).blob)
        clr_scheme = root.find(f".//{qn('a:clrScheme')}")
        colors: dict[str, object] = dict.fromkeys(THEME_SCHEME_SLOTS)
        if clr_scheme is not None:
            for slot in THEME_SCHEME_SLOTS:
                colors[slot] = read_scheme_color(clr_scheme, slot)
        fonts: dict[str, object] = {}
        for role, tag in (("heading", "majorFont"), ("body", "minorFont")):
            face = root.find(f".//{qn('a:fontScheme')}/{qn('a:' + tag)}")
            if face is None:
                continue
            fonts[role] = {
                script: typeface
                for script in ("latin", "ea", "cs")
                if (element := face.find(qn(f"a:{script}"))) is not None
                and (typeface := element.get("typeface"))
            }
        # 1920 px is the design systems' slide width; a point is that many pixels on this deck.
        width_pt = (prs.slide_width or 12192000) / 12700
        scale = 1920 / width_pt
        sizes: dict[str, object] = {}
        for role, tag in (("title", "titleStyle"), ("body", "bodyStyle"), ("other", "otherStyle")):
            level = master.element.find(f".//{qn('p:txStyles')}/{qn('p:' + tag)}/{qn('a:lvl1pPr')}")
            run = None if level is None else level.find(qn("a:defRPr"))
            if run is None or run.get("sz") is None:
                continue
            points = int(run.get("sz", "0")) / 100
            sizes[role] = {
                "points": points,
                "px_on_1920": round(points * scale),
                "bold": run.get("b") in ("1", "true"),
            }
        return {
            "path": self._scope.relative(file_path),
            "slide_size_inches": [
                round((prs.slide_width or 0) / 914400, 2),
                round((prs.slide_height or 0) / 914400, 2),
            ],
            "colors": colors,
            "fonts": fonts,
            "text_sizes": sizes,
            "layouts": [layout.name for layout in master.slide_layouts],
            "pictures": _master_pictures(self._scope.relative(file_path), master, scale),
        }

    @locked_by_path
    def edit_pptx_theme_colors(self, path: str, colors: str) -> dict[str, object]:
        from lxml import etree
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        from pptx.oxml.ns import qn

        from .edit_commit import DeckEdit

        tokens = parse_theme_color_slots(colors)
        file_path = self._check_readable(path)
        edit = DeckEdit(self._scope, path)
        for master in edit.prs.slide_masters:
            theme_part = master.part.part_related_by(RT.THEME)
            root = etree.fromstring(theme_part.blob)
            clr_scheme = root.find(f".//{qn('a:clrScheme')}")
            if clr_scheme is None:
                continue
            for slot, hex_value in tokens.items():
                set_scheme_color(clr_scheme, slot, hex_value)
            edit.check_schema(theme_part, "EditThemeColors", root)
            theme_part._blob = etree.tostring(  # noqa: SLF001
                root, xml_declaration=True, encoding="UTF-8", standalone=True
            )
            edit.target_part(theme_part)
        return {
            **edit.commit(edit.files),
            "path": self._scope.relative(file_path),
            "colors": tokens,
        }

    @locked_by_path
    def read_pptx(self, path: str, slide: Optional[int] = None) -> str:  # noqa: UP045
        from pptx import Presentation

        file_path = self._check_readable(path)
        prs = Presentation(str(file_path))
        slide_count = len(prs.slides)
        if slide is not None:
            if not 1 <= slide <= slide_count:
                raise ValueError(f"Slide {slide} out of range: deck has {slide_count} slides")
            return render_slide(prs.slides[slide - 1])
        return "\n\n---\n\n".join(render_slide(s, with_heading=True) for s in prs.slides)

    @locked_by_path
    def render_pptx_preview(self, path: str, max_slides: int = 8) -> dict[str, object]:
        file_path = self._check_readable(path)
        deck = file_path.resolve()
        look = deck_look(deck)
        changed = changed_slides(deck, look) if look is not None else []
        unsupported = unsupported_picture(deck, look, changed) if look and changed else None
        shown = changed[:LOOK_AT_MOST] if not unsupported else []
        through = max(shown, default=0)
        basis = _preview_basis(file_path) if shown else None
        result = self._preview(file_path, max_slides, through)
        drawn = cast("list[str]", result.pop("drawn"))
        if unsupported:
            result["picture"] = unsupported
        elif look is not None and shown:
            expected = min(len(look.slides), max(max_slides, through))
            # Office PDF export may skip hidden slides. A truncated set containing hidden slides
            # cannot prove where the remaining page numbers belong.
            if len(drawn) != expected or (look.hidden and len(drawn) != len(look.slides)):
                result["picture"] = (
                    "Changed slides were not visually verified: "
                    "the preview pages could not be matched to their slide numbers."
                )
            elif self._state_dir is not None:
                slides = [(number, drawn[number - 1]) for number in shown]
                picture = picture_of_slides(slides, Path(self._state_dir))
                stable = basis is not None and basis == _preview_basis(file_path)
                receipt = (
                    register_slide_picture(deck, look, shown, changed)
                    if picture is not None and stable else None
                )
                if receipt is not None:
                    result[LOOK] = picture, receipt
                    result["picture"] = _said_of(shown, changed[LOOK_AT_MOST:])
                else:
                    result["picture"] = (
                        "Changed slides were not visually verified: "
                        "the deck or its drawing changed or was unavailable."
                    )
        # A look counts only when there was something to look at.
        looked = result.get("built_from_pages") and result.get("preview_paths")
        if looked and mark_this_turn("looked at deck", deck):
            from .engine.tool import AFTER_THE_LOOK

            return {**result, "next": AFTER_THE_LOOK}
        return result

    def _preview(self, file_path: Path, max_slides: int, through: int) -> dict[str, object]:
        state_dir = Path(self._state_dir) if self._state_dir is not None else None
        basis = _preview_basis(file_path)
        if basis is None:
            return preview_deck(file_path, state_dir, max_slides, through)
        check = TurnCheck("PreviewSlides", file_path, max_slides, through, state_dir, basis=basis)
        if previous := check.previous():
            return previous
        result = preview_deck(file_path, state_dir, max_slides, through)
        paths = result["drawn"]
        if (
            state_dir
            and isinstance(paths, list)
            and paths
            and not result["preview_skipped_reason"]
            and not result.get("not_checked")
            and basis == _preview_basis(file_path)
        ):
            sheets = cast("list[str]", result.get("contact_sheets") or [])
            check.remember(result, [state_dir / "previews" / name for name in [*paths, *sheets]])
        return result


def _master_pictures(path: str, master: Any, scale: float) -> list[dict[str, object]]:
    """The pictures the master and its layouts draw on every slide (a logo, a band), each once:
    `file` names it inside the deck as SaveDesignSystem takes it, `on` where it is drawn and
    `shown_px_on_1920` its size there; `pixels` is the image's own size."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    found: dict[str, dict[str, object]] = {}
    owners = [(master, "master"), *((lay, f"layout {lay.name!r}") for lay in master.slide_layouts)]
    for owner, label in owners:
        for shape, (across, down) in _shown_at(owner.shapes):
            if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                continue
            embed = shape._element.xpath(".//a:blip/@r:embed")
            if not embed:
                continue
            part = owner.part.related_part(embed[0])
            entry = found.setdefault(
                str(part.partname),
                {
                    "file": f"{path}#{str(part.partname).lstrip('/')}",
                    "on": [],
                    "shown_px_on_1920": [
                        round((shape.width or 0) * across / 12700 * scale),
                        round((shape.height or 0) * down / 12700 * scale),
                    ],
                    "pixels": list(shape.image.size),
                },
            )
            cast(list[str], entry["on"]).append(label)
    return list(found.values())


def _shown_at(shapes: Any, scale: tuple[float, float] = (1.0, 1.0)) -> Iterator[tuple[Any, Any]]:
    """Every shape with how much larger its groups draw it than its own size says."""
    from pptx.oxml.ns import qn

    for shape in shapes:
        if not hasattr(shape, "shapes"):
            yield shape, scale
            continue
        inner = shape._element.find(f"{qn('p:grpSpPr')}/{qn('a:xfrm')}/{qn('a:chExt')}")
        across, down = (
            size / int(inner.get(side)) if inner is not None and int(inner.get(side, 0)) else 1.0
            for side, size in (("cx", shape.width), ("cy", shape.height))
        )
        yield from _shown_at(shape.shapes, (scale[0] * across, scale[1] * down))
