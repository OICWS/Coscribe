"""Seeing the page as a picture and clicking by position, for what has no element to name (a
canvas, a chart, an icon without a label), and reading the text by a label, for a value a
saved workflow compares with the last run's to tell the person what changed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ._browser_pages import DEFAULT_TIMEOUT, DEFAULT_WAIT, tab_line, wait_limit, with_tab


def _text_result(
    result: dict[str, Any], near: str, start: int, tab_id: int | str
) -> dict[str, Any]:
    """Older desktop builds report no bounds, and cannot honor a continuation."""
    text = str(result.get("text") or "")
    message = text or "(no text)"
    total = result.get("total_chars")
    if total is None:
        if start:
            raise ValueError("This desktop does not support continuation; update it first.")
        limit = 2000 if near.strip() else 20000
        if len(text.encode("utf-16-le", errors="surrogatepass")) // 2 >= limit:
            message += (
                "\n[Text may be truncated. This desktop cannot report the omitted scope. "
                "Update it to continue with ReadPageText; ReadPage can read the page in parts.]"
            )
        return {"text": text, "message": with_tab(message, result)}

    shown_from, shown_to = int(result["start"]), int(result["end"])
    more = shown_to < total
    next_start = shown_to if more else None
    if more or start:
        message += (
            f"\n[Showing text offsets {shown_from}–{shown_to} of {total} UTF-16 units. "
            f"{total - shown_to} units after this part."
        )
        if more:
            tab = result.get("tab")
            target = tab.get("id", tab_id) if isinstance(tab, dict) else tab_id
            message += (
                f" Repeat ReadPageText with the same near, tab_id={target!r}, "
                f"start={next_start}. Restart at 0 if the page has changed."
            )
        if shown_from < start:
            message += " The requested offset was adjusted to the current text."
        message += "]"
    return {
        "text": text, "message": with_tab(message, result),
        "start": shown_from, "end": shown_to, "total_chars": total,
        "truncated": more, "next_start": next_start,
    }


def look_tools(call: Callable[..., dict[str, Any]]) -> dict[str, Callable[..., Any]]:
    def browser_screenshot(tab_id: int | str = 0) -> list[dict[str, Any]]:
        """See the visible part of the page as a picture. For what ReadPage
        doesn't name -- a canvas, a chart, a map, an icon without a label -- then click
        it with ClickAt. Prefer the snapshot's refs wherever they exist.

        Args:
            tab_id: runtime tab id or saved name; 0 uses the automation-selected page
        """
        result = call("look", tab_id=tab_id)
        text = (
            f"The page's visible part, {result.get('width')}x{result.get('height')} pixels; "
            "ClickAt takes x and y in this picture's pixels from its top left."
        )
        line = tab_line(result.get("tab"))
        picture = {
            "type": "image_url",
            "image_url": {"url": f"data:image/png;base64,{result['png']}"},
        }
        return [{"type": "text", "text": f"{line}\n{text}" if line else text}, picture]

    def browser_click_at(x: int, y: int, double: bool = False, tab_id: int | str = 0) -> str:
        """Click a point of the page as the last Screenshot showed it, for what has
        no ref. Take a new screenshot after the page changes, scrolls or resizes.

        Args:
            x: pixels from the picture's left edge
            y: pixels from the picture's top edge
            double: a double click
            tab_id: runtime tab id or saved name; 0 uses the automation-selected page
        """
        if x < 0 or y < 0:
            raise ValueError("x and y are pixels from the picture's top left, 0 or more.")
        result = call("click_at", x=x, y=y, double=double, tab_id=tab_id)
        return with_tab(f"{'Double-clicked' if double else 'Clicked'} at ({x}, {y}).", result)

    def browser_read_text(
        near: str = "", timeout: float = DEFAULT_WAIT, tab_id: int | str = 0, start: int = 0
    ) -> dict[str, Any]:
        """Read the text next to a label on the page -- "Price" gives the block it sits
        in, like "Price ¥89" -- or the whole page's text. In a saved workflow, compare it
        with the last run's (a remember step) to act only when it changed.
        The text is bounded: at most 2,000 UTF-16 units by a label, or 20,000 for
        the whole page. A truncated result gives next_start for the same live text;
        keep the tab and label, and restart at 0 if the page changes.

        Args:
            near: a label or text on the page; empty reads the whole page
            timeout: seconds to wait for it to appear
            tab_id: runtime tab id or saved name; 0 uses the automation-selected page
            start: offset in normalized UTF-16 text; use the previous result's next_start
        """
        if not 0 <= start <= 2**53 - 1:
            raise ValueError("start must be a nonnegative safe integer.")
        wait = wait_limit(timeout)
        result = call(
            "read_text", wait + DEFAULT_TIMEOUT, near=near, timeout=wait, tab_id=tab_id, start=start
        )
        return _text_result(result, near, start, tab_id)

    return {
        "Screenshot": browser_screenshot,
        "ClickAt": browser_click_at,
        "ReadPageText": browser_read_text,
    }
