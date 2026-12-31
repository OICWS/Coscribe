"""The deck engine's one tool: build a .pptx from a folder of SVG pages.

Decision 0001 keeps the tool list fixed and small, so the engine adds this tool only: the pages
are written and edited with the file tools the agent already has, and a page is read back with
`Read`. The page contract lives in this tool's description, which is static.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from coscribe_pptx.compiler import checking_pictures
from coscribe_pptx.template import describe

from .....runtime import tool_metadata
from ...._file_locks import file_lock
from ...._revisions import mark_office_tools, marked_this_turn
from ...._workspace import WorkspaceScope
from ....design_systems import DesignSystemStore
from .build import DeckChangedError, build_deck, page_files
from .design_system import seed_design_system

# A reviewer round sends every slide image to a vision model: on a deck the build has checked, it
# cost about as much time as all the rest of the checking together.
_AFTER_A_CLEAN_BUILD = (
    "PreviewSlides once, open its contact_sheets with ViewImage in one reply, and change only "
    "what is clearly wrong, with one more build at most; this deck needs no ReviewWork, the "
    "build has checked every page"
)
# Without a ReviewWork the model kept its own loop going instead: after one look it edited,
# rebuilt and looked at every slide again, adding about ten minutes to a 17-slide deck (#1341).
AFTER_THE_LOOK = (
    "You have looked at this deck once in this request: deliver it now (CheckDocument, then "
    "send it). Don't preview or edit it again unless the build reports an error or the user "
    "asks; name anything you would still change in your answer."
)
_REBUILD_CONFLICT = (
    "Use the edit_pptx_* tools on the original if they can preserve its existing edits. "
    "If rebuilding is necessary, ask the user before using replace_changes. "
    "Do not build a temporary deck and move or copy it over the original. "
    "Create a separate version only if the user requests one."
)


def _as_tool(func: Callable[..., Any]) -> Callable[..., Any]:
    return tool_metadata(
        func, name="BuildPresentation", risk_category="WRITE_LOCAL", category="documents"
    )


def build_engine_tools(
    root: str | Path,
    *,
    extra_readable: Sequence[str | Path] = (),
    extra_writable: Sequence[str | Path] = (),
    state_dir: str | Path | None = None,
    thread_id: str | None = None,
) -> list[Callable[..., Any]]:
    scope = WorkspaceScope(root, extra_readable=extra_readable, extra_writable=extra_writable)

    def build_pptx_from_pages(
        pages_dir: str,
        path: str,
        sources: list[str] | None = None,
        replace_changes: bool = False,
        template: str = "",
    ) -> dict[str, Any]:
        """Build a PowerPoint deck from a folder of SVG pages, one page per slide, and check it.

        Write the pages with Write first (`01-cover.svg`, `02-agenda.svg`, ...; slides follow
        the file names) and call this again after any page changes: the pages are the deck's
        source. Every shape and text becomes a native, editable PowerPoint object.

        Page language (anything else is reported as an error):
        - Root: <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
          font-family="Microsoft YaHei, Arial">, the same viewBox on every page; 1 px = 1/96 in.
        - Elements: rect (rx for rounded), circle, ellipse, line, polyline, polygon, path, text
          with tspan, image (href relative to the pages folder, inside the workspace), g. In defs:
          linearGradient, radialGradient, filter with feDropShadow, clipPath for an image, marker.
        - Not allowed: mask, <style>, class, CSS, foreignObject, textPath, animation, script, web
          fonts, HTML entities (write characters; escape & < > as &amp; &lt; &gt;).
        - Colours as #RRGGBB; transparency with fill-opacity, stroke-opacity or opacity.
        - The page's title is one <text id="title">: it becomes the slide title (outline view,
          accessibility, EditSlideText).
        - Text never wraps: one <text> per paragraph, each further line a
          <tspan x="(same x)" dy="(line height)">; a styled word is a <tspan> without x/dy.
        - A <g id="..."> per logical unit (card, chart, list item), and an id on a figure the
          user may change (<text id="price">): any id becomes the shape's name, which the edit
          tools take. A group's transform is translate(x y) only; size and rotate its elements.
        - An icon: <use data-icon="ship" x y width height stroke="#RRGGBB"/>, names in the
          "PPTX Pages" skill's icons.md.
        - A <rect> covering the whole canvas, drawn first, becomes the slide background.
        - What the presenter says goes in <desc id="notes">, one paragraph per line: it becomes
          the slide's speaker notes, not drawn.
        - On the user's own template (`template`): call this first with the template and the
          empty pages folder to get its canvas, colours, fonts and example slides; a page then
          starts from one example slide's decoration with data-template-slide="N" on its root
          (or uses a layout by name with data-layout), and draws no background of its own.
        - A chart or a table is a native PowerPoint object whose data the user can edit: a <g
          id="..." data-pptx-replace-with="chart"> (or "table") holding only one <metadata
          type="application/json"> with its box (x, y, width, height in px) and its data; the
          "PPTX Pages" skill has the fields.

        Returns per page `errors` (fix the page and build again) and `warnings` (judge them: a
        number no source has may be a sum you computed or an axis tick). `sources` are the files
        the content comes from, for that number check; a picture the pages redraw (one per
        page, in order) is checked for text set much smaller than in the picture.

        Args:
            pages_dir: folder holding the .svg pages, relative to the workspace root
            path: the .pptx to write, relative to the workspace root
            sources: the files the deck's facts come from (documents, sheets, notes)
            template: the user's own .pptx or .potx the deck is built on (its master, layouts
                and example slides' decoration)
            replace_changes: only when the user agreed: build even though the .pptx was changed
                after its last build (in PowerPoint or with the edit_pptx_* tools), which throws
                those changes away
        """
        folder = scope.resolve(pages_dir)
        template_path = scope.resolve(template) if template else None
        if template_path is not None and not template_path.is_file():
            raise ValueError(f"Template does not exist: {template}")
        if template_path and not _has_pages(folder):
            return {"template": describe(template_path), "next": "write the pages, then build"}
        if not folder.is_dir():
            raise ValueError(f"Not a folder: {pages_dir}")
        if not path.lower().endswith(".pptx"):
            raise ValueError(f"path must end in .pptx: {path}")
        out = scope.resolve(path, write=True)
        _refuse_pages_away_from(out, folder, scope, pages_dir)
        for page in page_files(folder, (".svg", ".html")):
            scope.check_readable(page)
        source_paths = _existing_sources(scope, sources or [])
        _seed_from_conversation(folder, state_dir, thread_id)
        with file_lock(out), checking_pictures(scope.check_readable):
            try:
                report = build_deck(
                    folder,
                    out,
                    sources=source_paths,
                    resource_root=_allowed_root(scope, folder),
                    replace_changes=replace_changes,
                    template=template_path,
                )
            except DeckChangedError as e:
                raise ValueError(f"{e}. {_REBUILD_CONFLICT}") from e
        result = {**report.as_dict(), "path": scope.relative(out)}
        return {**result, **_next_step(report, out)}

    return mark_office_tools([_as_tool(build_pptx_from_pages)], scope)


def _next_step(report: Any, out: Path) -> dict[str, str]:
    if report.ok and marked_this_turn("looked at deck", out.resolve()):
        return {"next": AFTER_THE_LOOK}
    return {"next": _AFTER_A_CLEAN_BUILD} if report.ok and not report.warning_count() else {}


def _has_pages(folder: Path) -> bool:
    return folder.is_dir() and bool(page_files(folder, (".svg", ".html")))


def _refuse_pages_away_from(out: Path, folder: Path, scope: WorkspaceScope, pages_dir: str) -> None:
    # The viewer, its edits and later builds find a deck's pages beside it only.
    if folder.resolve().parent != out.resolve().parent:
        raise ValueError(
            f"pages_dir must be a folder in the same folder as the .pptx: put the pages in "
            f"{scope.relative(out.parent / folder.name)} or write the deck next to {pages_dir}"
        )


def _seed_from_conversation(
    folder: Path, state_dir: str | Path | None, thread_id: str | None
) -> None:
    """A deck folder without a design system of its own takes the library system the
    conversation started with, so the build checks the deck against it."""
    if state_dir is not None and thread_id:
        seed_design_system(folder, DesignSystemStore(state_dir).deck_system_for_thread(thread_id))


def _existing_sources(scope: WorkspaceScope, sources: list[str]) -> list[Path]:
    paths = [scope.resolve(s) for s in sources]
    for path, given in zip(paths, sources, strict=True):
        if not path.is_file():
            raise ValueError(f"Source file does not exist: {given}")
    return paths


def _allowed_root(scope: WorkspaceScope, folder: Path) -> Path:
    """The workspace, or the trusted folder the pages are in: images may come from anywhere in
    it, and from nowhere outside it."""
    for root in (scope.root, *scope.extra_readable):
        if folder == root or root in folder.parents:
            return root
    return folder
