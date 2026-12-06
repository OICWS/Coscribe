"""A checkpointed description of a visual the chat client draws with its own components.

Every kind is validated here, not only in the client: a malformed visual comes back to the model
as an error it can correct, instead of reaching the person as an empty card.
"""

import json
import math
from collections.abc import Callable
from typing import Any, Literal

VisualKind = Literal[
    "metrics",
    "comparison",
    "findings",
    "chart",
    "diagram",
    "steps",
    "checklist",
    "timeline",
    "board",
]

_MAX_BYTES = 24_000
_SEVERITIES = ("high", "medium", "low", "info")


def _text(value: Any, where: str, limit: int, *, required: bool = True) -> str:
    if value is None and not required:
        return ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f"{where} must be text.")
    text = str(value).strip()
    if (required and not text) or len(text) > limit:
        raise ValueError(f"{where} needs {'1' if required else '0'} to {limit} characters.")
    return text


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{where} must be a finite number.")
    if abs(value) > 1e100:
        raise ValueError(f"{where} is out of range.")
    return value


def _items(value: Any, where: str, low: int, high: int) -> list[Any]:
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise ValueError(f"{where} must be a list of {low} to {high} entries.")
    return value


def _record(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{where} must be an object.")
    return value


def _optional(entry: dict[str, Any], key: str, where: str, limit: int) -> dict[str, str]:
    text = _text(entry.get(key), f"{where}.{key}", limit, required=False)
    return {key: text} if text else {}


def _metrics(settings: dict[str, Any]) -> dict[str, Any]:
    items = []
    for i, raw in enumerate(_items(settings.get("items"), "items", 1, 8)):
        entry, where = _record(raw, f"items[{i}]"), f"items[{i}]"
        value = entry.get("value")
        item: dict[str, Any] = {
            "label": _text(entry.get("label"), f"{where}.label", 80),
            "value": _number(value, f"{where}.value")
            if isinstance(value, (int, float)) and not isinstance(value, bool)
            else _text(value, f"{where}.value", 40),
            **_optional(entry, "unit", where, 20),
            **_optional(entry, "period", where, 60),
            **_optional(entry, "note", where, 200),
        }
        if entry.get("change") is not None:
            item["change"] = _number(entry["change"], f"{where}.change")
            if entry.get("better") not in (None, "up", "down"):
                raise ValueError(f"{where}.better must be up or down.")
            item["better"] = entry.get("better") or "up"
        items.append(item)
    return {"items": items}


def _comparison(settings: dict[str, Any]) -> dict[str, Any]:
    options = [
        _text(name, f"options[{i}]", 60)
        for i, name in enumerate(_items(settings.get("options"), "options", 2, 4))
    ]
    rows = []
    for i, raw in enumerate(_items(settings.get("rows"), "rows", 1, 12)):
        entry, where = _record(raw, f"rows[{i}]"), f"rows[{i}]"
        values = _items(entry.get("values"), f"{where}.values", len(options), len(options))
        row: dict[str, Any] = {
            "label": _text(entry.get("label"), f"{where}.label", 80),
            "values": [_text(v, f"{where}.values[{j}]", 160) for j, v in enumerate(values)],
        }
        if entry.get("best") is not None:
            row["best"] = _index(entry["best"], f"{where}.best", len(options))
        rows.append(row)
    result: dict[str, Any] = {"options": options, "rows": rows}
    if settings.get("recommended") is not None:
        result["recommended"] = _index(settings["recommended"], "recommended", len(options))
    return {**result, **_optional(settings, "note", "settings", 300)}


def _index(value: Any, where: str, size: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < size:
        raise ValueError(f"{where} must be a zero-based index below {size}.")
    return value


def _findings(settings: dict[str, Any]) -> dict[str, Any]:
    items = []
    for i, raw in enumerate(_items(settings.get("items"), "items", 1, 30)):
        entry, where = _record(raw, f"items[{i}]"), f"items[{i}]"
        severity = entry.get("severity", "info")
        if severity not in _SEVERITIES:
            raise ValueError(f"{where}.severity must be one of {', '.join(_SEVERITIES)}.")
        items.append(
            {
                "severity": severity,
                "title": _text(entry.get("title"), f"{where}.title", 160),
                **_optional(entry, "location", where, 80),
                **_optional(entry, "detail", where, 400),
            }
        )
    return {
        "items": items,
        **_optional(settings, "path", "settings", 400),
        **_optional(settings, "summary", "settings", 300),
    }


def _chart(settings: dict[str, Any]) -> dict[str, Any]:
    style = settings.get("style", "line")
    if style not in ("line", "bar", "stacked", "pie"):
        raise ValueError("style must be line, bar, stacked or pie.")
    low = 2 if style == "line" else 1
    labels = [
        _text(label, f"labels[{i}]", 120)
        for i, label in enumerate(
            _items(settings.get("labels"), "labels", low, 8 if style == "pie" else 24)
        )
    ]
    series = []
    for i, raw in enumerate(
        _items(settings.get("series"), "series", 1, 1 if style == "pie" else 4)
    ):
        entry, where = _record(raw, f"series[{i}]"), f"series[{i}]"
        values = _items(entry.get("values"), f"{where}.values", len(labels), len(labels))
        numbers = [_number(v, f"{where}.values[{j}]") for j, v in enumerate(values)]
        if style == "pie" and (any(n < 0 for n in numbers) or not any(numbers)):
            raise ValueError("A pie chart needs non-negative values that are not all zero.")
        series.append({"name": _text(entry.get("name"), f"{where}.name", 120), "values": numbers})
    result: dict[str, Any] = {
        "style": style,
        "labels": labels,
        "series": series,
        **_optional(settings, "unit", "settings", 40),
        **_optional(settings, "source", "settings", 160),
    }
    if settings.get("reference") is not None and style != "pie":
        result["reference"] = _number(settings["reference"], "reference")
    if settings.get("sample") is True:
        result["sample"] = True
    return result


def _diagram(settings: dict[str, Any]) -> dict[str, Any]:
    nodes, ids = [], set()
    for i, raw in enumerate(_items(settings.get("nodes"), "nodes", 1, 12)):
        entry, where = _record(raw, f"nodes[{i}]"), f"nodes[{i}]"
        node_id = _text(entry.get("id"), f"{where}.id", 60)
        if node_id in ids:
            raise ValueError(f"Node id {node_id!r} appears twice.")
        ids.add(node_id)
        nodes.append(
            {
                "id": node_id,
                "label": _text(entry.get("label"), f"{where}.label", 120),
                **_optional(entry, "detail", where, 400),
            }
        )
    edges = []
    for i, raw in enumerate(_items(settings.get("edges", []), "edges", 0, 32)):
        entry = _record(raw, f"edges[{i}]")
        ends = (entry.get("from"), entry.get("to"))
        if not all(end in ids for end in ends) or ends[0] == ends[1]:
            raise ValueError(f"edges[{i}] must join two different node ids.")
        edges.append({"from": ends[0], "to": ends[1]})
    center = settings.get("center")
    if center is not None and center not in ids:
        raise ValueError("center must be one of the node ids.")
    return {"nodes": nodes, "edges": edges, **({"center": center} if center else {})}


def _list(settings: dict[str, Any]) -> dict[str, Any]:
    items = []
    for i, raw in enumerate(_items(settings.get("items"), "items", 1, 24)):
        entry, where = _record(raw, f"items[{i}]"), f"items[{i}]"
        items.append(
            {
                "label": _text(entry.get("label"), f"{where}.label", 160),
                **_optional(entry, "detail", where, 400),
                **_optional(entry, "time", where, 50),
                **_optional(entry, "status", where, 50),
            }
        )
    return {"items": items}


def _board(settings: dict[str, Any]) -> dict[str, Any]:
    groups = []
    for i, raw in enumerate(_items(settings.get("groups"), "groups", 1, 6)):
        entry, where = _record(raw, f"groups[{i}]"), f"groups[{i}]"
        items = []
        for j, item in enumerate(_items(entry.get("items"), f"{where}.items", 1, 12)):
            inner = item if isinstance(item, dict) else {"label": item}
            items.append(
                {
                    "label": _text(inner.get("label"), f"{where}.items[{j}]", 160),
                    **_optional(inner, "detail", f"{where}.items[{j}]", 400),
                }
            )
        groups.append({"label": _text(entry.get("label"), f"{where}.label", 100), "items": items})
    return {"groups": groups}


_KINDS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "metrics": _metrics,
    "comparison": _comparison,
    "findings": _findings,
    "chart": _chart,
    "diagram": _diagram,
    "steps": _list,
    "checklist": _list,
    "timeline": _list,
    "board": _board,
}


def show_interactive_visual(
    kind: VisualKind, title: str, settings: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Place a visual in this chat at the current point in the answer, drawn by the app.

    Write a short lead-in before it and the explanation after it; use one call per visual.
    Supply only data. For a chart of workbook ranges use ShowSpreadsheetChart instead, which
    reads the numbers from the file.

    Args:
        kind: One of these views, with its settings:
            metrics: items (1-8) with label, value (number or short text), optional unit,
                period, note, change (percent change) and better ("up" or "down").
            comparison: options (2-4 names); rows (1-12) with label, values (one text per
                option) and optional best (zero-based option index); optional recommended
                (option index) and note.
            findings: results of a check. items (1-30) with severity (high, medium, low or
                info), title, optional location (e.g. Sheet1!C12 or "Section 2") and detail;
                optional path of the checked file and summary.
            chart: labels (1-24 strings; 2+ for line, up to 8 for pie), series (1-4, exactly 1
                for pie) with name and values, style (line, bar, stacked or pie), optional unit
                and reference (numeric guide line). Name where the numbers come from in source,
                or set sample to true if they are illustrative.
            steps, checklist, timeline: items (1-24) with label and optional detail, time and
                status.
            board: groups (1-6) with label and items (strings or objects with label and detail).
            diagram: nodes (1-12) with id, label and optional detail; edges with from and to
                (node ids); optional center id for a hub layout.
        title: Short visible title in the user's language.
        settings: A JSON object following the selected kind's description above.
    """
    title = title.strip()
    if not title or len(title) > 160:
        raise ValueError("Use a visual title of 1 to 160 characters.")
    try:
        encoded = json.dumps(settings or {}, allow_nan=False, ensure_ascii=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("Visual settings must contain finite JSON data.") from exc
    if len(encoded.encode("utf-8")) > _MAX_BYTES:
        raise ValueError("Visual settings must fit within 24 KB.")
    if kind not in _KINDS:
        raise ValueError(f"Unknown visual kind {kind!r}; use one of {', '.join(_KINDS)}.")
    normalized = _KINDS[kind](_record(settings or {}, "settings"))
    return {"version": 1, "kind": kind, "title": title, "settings": normalized}
