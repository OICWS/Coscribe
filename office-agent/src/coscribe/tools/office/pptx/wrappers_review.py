"""Tool wrappers for reading, previewing, delivery checks and theme colours."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

from ....runtime import current_agent
from ..._output_truncation import cap_read_output
from .toolkit import PresentationToolkit

# Asked to fix one thing in a deck (a picture's fit, one slide's layout), the model fixed it and
# then restyled the slide's other text and boxes, and the person got a deck they did not ask
# for; at the moment it has the deck in hand it hears where the edit stops. The format tool is
# named here because the model reaches for a script before it loads the skill that names it, and
# a script tends to copy a box's size and font but not its fill and border. A marked-up picture
# was misread: a box already the model's size looked done though its fill and border were not.
SCOPE_NOTE = (
    "\n\nChange only what the person asked for in this deck. Every other shape keeps its "
    "text, font, size, colour and position, even where you would lay it out differently; "
    'the "PPTX Editing" skill lists the tool for each edit. To make boxes look like another '
    "one, CopyShapeFormat copies its size, outline, fill, border and text format in "
    "one call; a box's format includes its fill and border, not only its size and font. "
    "In a picture that marks the edit, a coloured frame holds the shapes to change and the "
    "arrow of the same colour points at the model: every shape in the frame takes its look, "
    "even one already its size."
)


def _read_presentation_tool(toolkit: PresentationToolkit) -> Callable[..., Any]:
    # The note is guidance each agent needs once, when it first has a deck in hand; repeating
    # it on every later read spends tokens on words the model already has. Keyed by agent:
    # a sub-agent calls this same closure with a context of its own.
    noted: set[str] = set()

    # `Optional[int]`, not `int | None`: aisuite's Tools.__infer_from_signature
    # only unwraps typing.Optional (checks `get_origin(t) is Union`), and PEP
    # 604 `X | None` has origin `types.UnionType` instead -- it slips through
    # unwrapped and gets serialized as the literal string "int | None" for
    # the "type" field, which Gemini's strict OpenAPI-subset schema rejects.
    def read_pptx(path: str, slide: Optional[int] = None) -> str:  # noqa: UP045
        """Read a PowerPoint (.pptx) file under the workspace as markdown.

        Without `slide`, every slide is rendered as a `## <title>` heading
        (empty if the slide has none) followed by its bullets/table, joined
        by `---` -- a full deck overview in one call. With `slide` (1-based),
        only that slide is rendered -- use this to avoid spending context on
        slides you don't need in a large deck.

        Args:
            path: file to read, relative to the workspace root
            slide: 1-based slide number to read; omit to read every slide
        """
        deck = cap_read_output(
            toolkit.read_pptx(path=path, slide=slide),
            "read one slide at a time with the slide argument",
        )
        agent = current_agent.get()
        if agent in noted:
            return deck
        noted.add(agent)
        return deck + SCOPE_NOTE

    return read_pptx


def build_review_tools(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def render_pptx_preview(path: str, max_slides: int = 8) -> dict[str, object]:
        """Render the slides of a PowerPoint file to images, to look at the
        result: Read shows only the words. Call it after building or editing
        a deck with RunNode, which returns no preview of its own.

        `contact_sheets` holds the slides drawn small, nine to a numbered
        sheet: ViewImage the sheets (all in one reply), and a single
        slide's preview only for a detail. Pass `preview_paths_csv` as
        ReviewWork's `preview_name` to have the reviewer see every slide.
        Without an office program `preview_paths` is empty and
        `preview_skipped_reason` says why; that is no error.

        Always filled in, and to be fixed before calling the deck done:
        `text_overlap_warnings` (text boxes that cover each other),
        `slides_missing_visual_elements` (slides of plain text only) and
        `low_contrast_warnings` (text too close to its background's color;
        text on a photo or gradient is not checked). Measured on the drawn
        slides: `small_text_slides` (body text under 14pt: raise the size
        or cut words) and `sparse_slides` (content ends in the upper half,
        at `content_ends_at_pct`: enlarge it, add what belongs there or
        merge the slide; a title or closing slide may be sparse).

        Args:
            path: the .pptx file to render, relative to the workspace root
            max_slides: cap on how many slides to render (default 8)
        """
        return toolkit.render_pptx_preview(path=path, max_slides=max_slides)

    def read_pptx_theme_colors(path: str) -> dict[str, object]:
        """Read an existing .pptx file's real master theme color palette
        (its `<a:clrScheme>`) -- the same colors PowerPoint's own Design
        tab color picker edits, not any one slide's own shape colors.

        Returns all 12 real slots: `dk1`/`lt1` (the base dark/light
        pair most placeholder text and backgrounds are ultimately
        derived from), `dk2`/`lt2` (a secondary dark/light pair), `accent1`
        through `accent6`, and `hlink`/`folHlink` (hyperlink colors) --
        each a 6-hex-digit string (no `#`), or `None` if that slot is
        genuinely missing (shouldn't happen in a real, valid template).
        Call this before `EditThemeColors` to see what's actually
        there rather than guessing which slot is "the primary blue."

        Args:
            path: file to read, relative to the workspace root
        """
        return toolkit.read_pptx_theme_colors(path=path)

    def edit_pptx_theme_colors(path: str, colors: str) -> dict[str, object]:
        """Change one or more of an existing .pptx file's real master
        theme colors in place -- the same edit PowerPoint's own Design
        tab "Customize Colors" dialog makes, not a single shape's fill.

        Because every placeholder/theme-color-referencing shape across
        every slide in the file draws from these 12 shared slots, this
        can genuinely re-color an entire already-designed deck's accent
        identity (or restyle a client's branded template) in one call --
        but for that exact reason it's also the most far-reaching edit
        in this whole tool file: call `ReadThemeColors` first to
        see the current palette, and confirm with the user which slot
        (`accent1`? `dk1`?) actually corresponds to the color they mean
        before changing it, since slot names don't self-evidently map to
        "the color used in the title" without looking.

        Plain hardcoded-RGB shape fills (not created via this tool) are
        untouched -- only shapes/text that reference a theme color (via
        `theme_color`, or that inherit a template layout's own
        theme-linked placeholder styling) visibly change.

        `colors` is comma-separated `key=value` pairs naming real
        `<a:clrScheme>` slots directly (`dk1`, `lt1`, `dk2`, `lt2`,
        `accent1`-`accent6`, `hlink`, `folHlink`), each a 6-hex-digit
        color (no `#`) -- only the slots you name are changed, e.g.
        `"accent1=0F6B5C,accent2=C2410C"`.

        Args:
            path: file to modify, relative to the workspace root
            colors: comma-separated slot=hexcolor pairs, e.g.
                "accent1=0F6B5C,hlink=0F6B5C"
        """
        return toolkit.edit_pptx_theme_colors(path=path, colors=colors)

    return {
        "ReadPresentation": _read_presentation_tool(toolkit),
        "PreviewSlides": render_pptx_preview,
        "ReadThemeColors": read_pptx_theme_colors,
        "EditThemeColors": edit_pptx_theme_colors,
    }
