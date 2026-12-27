"""A slide as text for the model: its title, text, tables, chart data, pictures and notes."""

from __future__ import annotations

from typing import Any

from coscribe_pptx.slide_text import Passage, read_slide


def render_slide(slide: Any, with_heading: bool = False) -> str:
    title, lines = "", []
    for passage in read_slide(slide):
        if passage.kind == "title":
            title = passage.text
        else:
            lines.append(_line(passage))
    if with_heading or title:
        lines.insert(0, f"## {title}" if with_heading else title)
    return "\n".join(lines)


def _line(passage: Passage) -> str:
    text = passage.text
    match passage.kind:
        case "text":
            return f"{'  ' * passage.level}- {text}"
        case "row":
            return f"| {text} |"
        case "chart":
            return f"[{f'chart {passage.chart}'.strip()}{': ' + text if text else ''}]"
        case "axes":
            return f"  axis titles: {text}"
        case "series":
            return f"  {text}"
        # A redesign that only sees text drops the pictures without knowing they were there.
        case "picture":
            return f"[{text}]"
        case "notes":
            return f"[notes] {text}"
    return text
