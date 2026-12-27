"""The deck toolkit: every method of the topic mixins in one class."""

from __future__ import annotations

from .format_match import FormatMatchMixin
from .image_tools import ImageToolsMixin
from .review_tools import ReviewToolsMixin
from .shape_tools import ShapeToolsMixin
from .table_tools import TableToolsMixin
from .template_tools import TemplateToolsMixin
from .text_tools import TextToolsMixin
from .toolkit_base import ToolkitBase
from .video import VideoMixin
from .xml_animation import XmlAnimationMixin


class PresentationToolkit(
    ReviewToolsMixin,
    TemplateToolsMixin,
    TextToolsMixin,
    ShapeToolsMixin,
    TableToolsMixin,
    FormatMatchMixin,
    XmlAnimationMixin,
    VideoMixin,
    ImageToolsMixin,
    ToolkitBase,
):
    """Every deck tool as a method; the topics live in the mixins under office/pptx/."""

    def list_slide_options(self, kind: str) -> list[str]:
        """Every name AddShape, AddIcon, SetTransition or AddAnimation accepts, by `kind`."""
        lists = {
            "shapes": self.list_pptx_shape_types,
            "icons": self.list_pptx_icons,
            "transitions": self.list_pptx_transition_types,
            "animations": self.list_pptx_animation_types,
        }
        if kind not in lists:
            raise ValueError(f"kind must be one of {', '.join(lists)}, not {kind!r}.")
        return lists[kind]()
