"""Toolkit methods for raw XML, notes, transitions, animations and audio."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from coscribe_pptx.animation import (
    ANIMATIONS,
    AUDIO_CONTENT_TYPES,
    AUDIO_MARKER_SIZE_EMU,
    AUDIO_TRIGGERS,
    TRIGGERS,
    add_animation_step,
    build_audio_pic_element,
    build_audio_timing_node,
    ensure_paragraph_build,
    let_media_be_compared,
    next_timing_id,
    resolve_animation_preset,
    timing_root_child_list,
    verify_animation_readback,
)
from coscribe_pptx.transitions import (
    TRANSITIONS,
    set_slide_transition,
)
from coscribe_pptx.xmlns import (
    P_NS,
)

from ..._file_locks import locked_by_path
from ..._pptx_shapes import in_group
from . import toolkit_helpers as th
from .smartart import is_smartart, smartart_data_part
from .text_tools import write_notes
from .toolkit_base import ToolkitBase

if TYPE_CHECKING:
    pass


class XmlAnimationMixin(ToolkitBase):
    def list_pptx_transition_types(self) -> list[str]:
        """Every `transition` name `SetTransition` accepts, sorted --
        PowerPoint's real native transition gallery (48 effects) plus 8
        legacy aliases. No path/slide argument: this is a static list, the
        same regardless of which file or slide you're working on."""
        return sorted(TRANSITIONS - {"none"})

    def list_pptx_animation_types(self) -> list[str]:
        """Every `animation` name `AddAnimation` accepts, sorted --
        PowerPoint's real native animation gallery (203 presets, grouped
        by the `entrance_`/`emphasis_`/`exit_`/`path_` prefix) plus the 6
        legacy short aliases. No path/slide argument: this is a static
        list, the same regardless of which file or slide you're working
        on."""
        return sorted(ANIMATIONS)

    @locked_by_path
    def read_pptx_xml(
        self, path: str, slide: int, shape_index: int | str, part: str = "auto"
    ) -> dict[str, object]:
        """Raw OOXML for one shape -- the escape hatch for anything
        python-pptx has no API for at all beyond what AddShapeEffect/
        AddAnimation/SetTransition already hand-write (see this
        file's own module docstring): editing SmartArt node text, or
        inspecting/tweaking any other element this package's own tools
        don't wrap. Always read before calling EditSlideXml -- the real
        element names/namespaces/nesting are what xpath there has to
        target, and this is the only way to see them."""
        from lxml import etree

        th.validate_xml_part_arg(part)
        _prs, _file_path, target_slide = self._open_slide(path, slide)
        shape = th.get_shape_at_index(target_slide, slide, shape_index)
        use_smartart_data = part == "smartart_data" or (part == "auto" and is_smartart(shape))
        if use_smartart_data:
            root = etree.fromstring(smartart_data_part(shape).blob)
            source = "smartart_data"
        else:
            root = shape._element  # noqa: SLF001
            source = "shape"
        return {
            "xml": etree.tostring(root, pretty_print=True, encoding="unicode"),
            "source": source,
        }

    @locked_by_path
    def edit_pptx_xml(
        self,
        path: str,
        slide: int,
        shape_index: int | str,
        xpath: str,
        new_text: Optional[str] = None,  # noqa: UP045
        set_attributes: Optional[str] = None,  # noqa: UP045
        part: str = "auto",
    ) -> dict[str, object]:
        """Edit one element inside a shape's raw OOXML, found by XPath --
        the narrow, bounded escape hatch ROADMAP.md's own "Later" backlog
        named: element-scoped (an xpath must resolve to exactly one real
        element, same "unique match or raise" discipline Edit's own
        old_text uses), not an unrestricted whole-file patch -- there's no
        way to add/remove/reorder elements here, only change an existing
        one's text or attributes. Reach for this only when no dedicated
        tool already covers what's needed; it's real hand-XML, no
        argument-level guardrails beyond "the result must still be
        well-formed"."""
        from lxml import etree

        if new_text is None and not set_attributes:
            raise ValueError("Provide new_text and/or set_attributes -- nothing to change.")
        th.validate_xml_part_arg(part)
        parsed_attributes = th.parse_set_attributes(set_attributes)

        edit, file_path, target_slide = self._edit_slide(path, slide)
        shape = th.get_shape_at_index(target_slide, slide, shape_index)
        use_smartart_data = part == "smartart_data" or (part == "auto" and is_smartart(shape))

        # An absolute XPath like //a:t searches the entire document. Evaluate it
        # on a detached shape so it cannot match a sibling. A SmartArt data
        # part is already a separate document.
        data_part = None
        original_shape_element = None
        if use_smartart_data:
            data_part = smartart_data_part(shape)
            root = etree.fromstring(data_part.blob)
            source = "smartart_data"
        else:
            original_shape_element = shape._element  # noqa: SLF001
            root = etree.fromstring(etree.tostring(original_shape_element))
            source = "shape"

        matches = root.xpath(xpath, namespaces=th.GENERIC_XML_NSMAP)
        if len(matches) != 1:
            raise ValueError(
                f"xpath {xpath!r} matched {len(matches)} element(s) inside this {source} "
                "XML -- must match exactly one. Call ReadSlideXml first to see the real "
                "structure and narrow the xpath."
            )
        element = matches[0]
        if not isinstance(element, etree._Element):  # noqa: SLF001
            raise ValueError(
                f"xpath {xpath!r} matched an attribute or text value, not an element -- "
                "target the element itself (e.g. '//dgm:t' not '//dgm:t/@type')."
            )

        if new_text is not None:
            element.text = new_text
        for name, value in parsed_attributes.items():
            element.set(th.resolve_xml_qname(name), value)

        # Replace the selected shape in place to preserve stacking order and
        # validate the whole slide. For SmartArt we have no data-model schema,
        # so the data part has only a well-formedness and scope check.
        edit.scope.request(slide, shape.shape_id, "shape")
        if source == "shape":
            assert original_shape_element is not None  # narrows for mypy
            original_shape_element.getparent().replace(original_shape_element, root)
            edit.check_schema(target_slide.part, "EditSlideXml")
        else:
            assert data_part is not None  # narrows for mypy -- true whenever source != "shape"
            data_part.blob = etree.tostring(
                root, xml_declaration=True, encoding="UTF-8", standalone=True
            )
            edit.target_part(data_part)

        return {
            **edit.commit(edit.files),
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": shape_index,
            "source": source,
        }

    @locked_by_path
    def set_pptx_notes(self, path: str, slide: int, notes: str) -> dict[str, object]:
        edit, file_path, target_slide = self._edit_slide(path, slide)
        write_notes(edit, slide, target_slide, notes)
        return {**edit.commit(edit.files), "path": self._scope.relative(file_path), "slide": slide}

    @locked_by_path
    def set_pptx_transition(
        self, path: str, slide: int, transition: str, duration: float = 1.0
    ) -> dict[str, object]:
        if transition not in TRANSITIONS:
            raise ValueError(
                f"Unknown transition {transition!r}. Use one of: {', '.join(sorted(TRANSITIONS))}"
            )
        edit, file_path, target_slide = self._edit_slide(path, slide)
        # PowerPoint stores milliseconds. Derive the speed from the same
        # rounded value as the page, including at 500 and 1500 ms.
        duration_ms = 0 if transition == "none" else round(duration * 1000)
        set_slide_transition(target_slide.element, transition, duration_ms / 1000)
        edit.check_schema(target_slide.part, "SetTransition")
        edit.scope.slide_field(slide, "transition")
        from .engine.page_action import transition as save_transition

        return {
            **save_transition(edit, slide, transition, duration_ms),
            "path": self._scope.relative(file_path),
            "slide": slide,
            "transition": transition,
        }

    @locked_by_path
    def add_pptx_animation(
        self,
        path: str,
        slide: int,
        shape_index: int | str,
        animation: str,
        duration: float = 0.5,
        trigger: str = "on-click",
        delay: float = 0.0,
        by_paragraph: bool = False,
    ) -> dict[str, object]:
        if animation not in ANIMATIONS:
            raise ValueError(
                f"Unknown animation {animation!r}. Use one of: {', '.join(sorted(ANIMATIONS))}"
            )
        if trigger not in TRIGGERS:
            raise ValueError(
                f"Unknown trigger {trigger!r}. Use one of: {', '.join(sorted(TRIGGERS))}"
            )
        edit, file_path, target_slide = self._edit_slide(path, slide)
        shape = th.get_shape_at_index(target_slide, slide, shape_index)
        if in_group(shape):
            raise ValueError(
                f"Shape {shape_index!r} is inside a group, and PowerPoint animates a group as one "
                "shape: animate the group (the path before the last '/') instead."
            )
        shape_id = shape.shape_id
        duration_ms = max(1, round(duration * 1000))
        delay_ms = max(0, round(delay * 1000))

        paragraph_indexes: list[int] | None = None
        if by_paragraph:
            if not shape.has_text_frame:
                raise ValueError(
                    f"AddAnimation: shape {shape_index} on slide {slide} has no text "
                    "frame -- by_paragraph needs a shape with text."
                )
            paragraph_indexes = [
                index
                for index, paragraph in enumerate(shape.text_frame.paragraphs)
                if paragraph.text.strip()
            ]
            if not paragraph_indexes:
                raise ValueError(
                    f"AddAnimation: shape {shape_index} on slide {slide} has no "
                    "non-empty paragraphs to animate by_paragraph."
                )

        for paragraph_index in paragraph_indexes or (None,):
            add_animation_step(
                target_slide.element,
                shape_id,
                animation,
                duration_ms,
                trigger,
                delay_ms,
                paragraph_index,
            )
        if paragraph_indexes:
            timing = target_slide.element.find(f"{{{P_NS}}}timing")
            ensure_paragraph_build(timing, shape_id)

        edit.check_schema(target_slide.part, "AddAnimation")

        edit.scope.slide_field(slide, "timing")
        edit.check_stage = lambda stage: verify_animation_readback(
            stage, slide, shape_id, animation, trigger, paragraph_indexes
        )
        from coscribe_pptx import svg_animation

        from .engine.page_action import commit

        step = {
            "shape": shape_id,
            "name": shape.name,
            "animation": animation,
            "duration_ms": duration_ms,
            "trigger": trigger,
            "delay_ms": delay_ms,
            "by_paragraph": by_paragraph,
        }
        result = commit(edit, slide, lambda root: svg_animation.append(root, step))

        preset = resolve_animation_preset(animation)
        actual_duration_ms = (
            duration_ms
            if preset["duration_scalable"] and preset["default_duration_ms"] is not None
            else preset["default_duration_ms"]
        )
        return {
            **result,
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": shape_index,
            "animation": animation,
            "trigger": trigger,
            "by_paragraph": by_paragraph,
            "paragraph_count": len(paragraph_indexes) if paragraph_indexes is not None else None,
            "duration_ms": actual_duration_ms,
        }

    @locked_by_path
    def add_pptx_audio(
        self,
        path: str,
        slide: int,
        audio_path: str,
        left_in: float = 0.3,
        top_in: float = 0.3,
        trigger: str = "auto",
        start_delay: float = 0.0,
        hidden: bool = False,
    ) -> dict[str, object]:
        if trigger not in AUDIO_TRIGGERS:
            raise ValueError(
                f"Unknown trigger {trigger!r}. Use one of: {', '.join(sorted(AUDIO_TRIGGERS))}"
            )
        audio_file = self._check_readable(audio_path)
        ext = audio_file.suffix.lower()
        if ext not in AUDIO_CONTENT_TYPES:
            raise ValueError(
                f"AddAudio: unsupported audio format {ext!r} on {audio_path!r} -- "
                f"use one of: {', '.join(sorted(AUDIO_CONTENT_TYPES))}"
            )
        edit, file_path, target_slide = self._edit_slide(path, slide)

        import io

        from lxml import etree
        from pptx.media import SPEAKER_IMAGE_BYTES, Video
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        from pptx.oxml import parse_xml
        from pptx.util import Inches

        # Video also carries audio bytes. Bypass add_movie's hardcoded RT.VIDEO
        # relationship so the legacy audioFile and modern media nodes both work.
        video = Video.from_path_or_file_like(str(audio_file), AUDIO_CONTENT_TYPES[ext])
        slide_part = target_slide.part
        let_media_be_compared(slide_part.package)
        with edit.related_parts(target_slide.part):
            media_part = slide_part.package.get_or_add_media_part(video)
            audio_rid = slide_part.relate_to(media_part, RT.AUDIO)
            media_rid = slide_part.relate_to(media_part, RT.MEDIA)
            # Share python-pptx's bundled poster image with add_movie.
            _, poster_rid = slide_part.get_or_add_image_part(io.BytesIO(SPEAKER_IMAGE_BYTES))

        shape_id = target_slide.shapes._next_shape_id
        shape_name = audio_file.name
        if hidden:
            x_emu = y_emu = -AUDIO_MARKER_SIZE_EMU
        else:
            x_emu, y_emu = int(Inches(left_in)), int(Inches(top_in))

        pic = build_audio_pic_element(
            shape_id,
            shape_name,
            audio_rid,
            media_rid,
            poster_rid,
            x_emu,
            y_emu,
            AUDIO_MARKER_SIZE_EMU,
        )
        # `build_audio_pic_element` returns a plain lxml element -- python-
        # pptx's own shape factory (invoked whenever `target_slide.shapes`
        # is iterated, which `PreviewSlides`/`ListShapes` and
        # this method's own shape_index computation below all do) expects
        # its custom `CT_Picture` subclass instead, keyed off a parser
        # python-pptx registers globally -- round-tripping through
        # `parse_xml(etree.tostring(...))` re-parses with that same
        # parser, confirmed empirically to yield the real `CT_Picture`
        # class regardless of the (arbitrary, auto-generated) namespace
        # prefixes `etree.tostring` emits for Clark-notation tags.
        target_slide.shapes._spTree.append(parse_xml(etree.tostring(pic)))
        shape_index = len(list(target_slide.shapes)) - 1

        root_child = timing_root_child_list(target_slide.element)
        timing = target_slide.element.find(f"{{{P_NS}}}timing")
        next_id = next_timing_id(timing)
        start_delay_ms = None if trigger == "on-click" else max(0, round(start_delay * 1000))
        root_child.append(build_audio_timing_node(shape_id, next_id, start_delay_ms))

        edit.check_schema(target_slide.part, "AddAudio")
        edit.scope.request(slide, shape_id, "shape")
        edit.scope.slide_field(slide, "timing")

        return {
            **edit.commit(edit.files),
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": shape_index,
            "trigger": trigger,
            "start_delay": (None if start_delay_ms is None else round(start_delay_ms / 1000, 3)),
            "hidden": hidden,
        }
