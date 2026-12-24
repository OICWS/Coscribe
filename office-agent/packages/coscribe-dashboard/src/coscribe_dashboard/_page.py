"""A Dashboard artifact's source: an `.html` page marked as a dashboard and, in the folder beside
it, the datasets it shows. Embed the datasets and chart library so the page can run offline.

    sales.html              <meta name="coscribe" content="dashboard"> in its head
    sales.dashboard         the folder beside it, holding
      datasets.json         {"datasets": {id: {title, source, updated, columns}},
                             "figures": {id: {label, value, formula, from}}}
      data/<id>.json        the rows: objects, or {"columns": [...], "rows": [[...]]}
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_LIBRARY_TAG = re.compile(
    rb"<script\b[^>]*\bdata-coscribe-lib\s*=\s*[\"']d3[\"'][^>]*>\s*</script>", re.I
)
# What a browser does not read as tags: comments, and the text of these elements.
_NO_TAGS = re.compile(
    rb"<!--(?:-?>|.*?(?:--!?>|\Z))|<(script|style|title|textarea)\b.*?</\1\s*>", re.I | re.DOTALL
)
_HEAD_OPEN = re.compile(rb"<head\b[^>]*>", re.IGNORECASE)
_BODY_CLOSE = re.compile(rb"</body\s*>", re.IGNORECASE)
_SOURCES = Path(__file__).with_name("dashboard_sources.js")
_VENDOR = Path(__file__).parent / "_vendor"
# Combined size of datasets.json and the declared data files.
MAX_DATA_BYTES = 8 * 1024 * 1024


class DashboardDataError(ValueError):
    """The datasets beside a dashboard cannot be read; only the public message goes to the page."""

    def __init__(self, public_message: str) -> None:
        super().__init__(public_message)
        self.public_message = public_message


_NAME = rb"name\s*=\s*[\"']coscribe[\"']"
_CONTENT = rb"content\s*=\s*[\"']dashboard[\"']"
_MARKER = re.compile(
    rb"<meta\s+(?:" + _NAME + rb"\s+" + _CONTENT + rb"|" + _CONTENT + rb"\s+" + _NAME + rb")",
    re.IGNORECASE,
)
# The marker belongs in the head; a page is not read further to find it.
_HEAD_BYTES = 8192


def is_dashboard(page: bytes) -> bool:
    return _MARKER.search(page[:_HEAD_BYTES]) is not None


def dashboard_folder(page: Path) -> Path:
    return page.with_name(f"{page.stem}.dashboard")


def _rows(raw: Any, dataset: str) -> list[dict[str, Any]]:
    if isinstance(raw, list) and all(isinstance(row, dict) for row in raw):
        return raw
    if (
        isinstance(raw, dict)
        and isinstance(raw.get("columns"), list)
        and isinstance(raw.get("rows"), list)
    ):
        columns = [str(c) for c in raw["columns"]]
        if all(isinstance(row, list) and len(row) == len(columns) for row in raw["rows"]):
            return [dict(zip(columns, row, strict=True)) for row in raw["rows"]]
    raise DashboardDataError(
        f"data/{dataset}.json is neither a list of rows nor columns with rows of the same length"
    )


def read_dashboard_data(page: Path) -> dict[str, Any]:
    """The datasets and figures the page shows, each dataset with its rows; empty when the page has
    no folder yet."""
    return _read_data(page, complete=False, limit=MAX_DATA_BYTES)


def _check_columns(name: str, info: dict[str, Any], raw: Any, rows: list[dict[str, Any]]) -> None:
    # An object row carries its own names. A positional table carries them in its header.
    header = raw["columns"] if isinstance(raw, dict) else list(rows[0]) if rows else []
    columns = info.get("columns", header)
    if not isinstance(columns, list) or any(
        not isinstance(c, str) or not c.strip() for c in columns
    ):
        raise DashboardDataError(f"Dataset {name} needs a list of named columns")
    keys = set(columns)
    if (
        len(keys) != len(columns)
        or (isinstance(raw, dict) and header != columns)
        or any(row.keys() != keys for row in rows)
    ):
        raise DashboardDataError(f"data/{name}.json rows must match the dataset columns")


def _read_json(path: Path, label: str) -> Any:
    def whole(digits: str) -> int:
        number = int(digits)
        # A page holds every number as a double, which would show another order id.
        if number.bit_length() > 53 and (
            number.bit_length() > 1023 or int(float(number)) != number
        ):
            raise DashboardDataError(
                f"{label} holds {digits[:40]}, a number a page would change; write it as text"
            )
        return number

    try:
        return json.loads(path.read_text(encoding="utf-8"), parse_int=whole)
    except DashboardDataError:
        raise
    except OSError as exc:
        raise DashboardDataError(f"{label} could not be read") from exc
    except ValueError as exc:
        raise DashboardDataError(f"{label} is not valid JSON") from exc


def _read_data(page: Path, *, complete: bool, limit: int) -> dict[str, Any]:
    folder = dashboard_folder(page)
    index = folder / "datasets.json"
    if not index.is_file():
        if complete:
            raise DashboardDataError(f"Missing {folder.name}/datasets.json")
        return {"datasets": {}, "figures": {}}
    total = index.stat().st_size
    if complete and total > limit:
        raise DashboardDataError("The dashboard's data is larger than 8 MB")
    manifest = _read_json(index, "datasets.json")
    if not isinstance(manifest, dict):
        raise DashboardDataError(f"{folder.name}/datasets.json is not an object")
    declared = manifest.get("datasets") or {}
    figures = manifest.get("figures") or {}
    if not isinstance(declared, dict) or not isinstance(figures, dict):
        raise DashboardDataError("datasets and figures are objects keyed by their id")
    datasets: dict[str, Any] = {}
    for name, info in declared.items():
        data = folder / "data" / f"{name}.json"
        if not isinstance(info, dict) or not re.fullmatch(r"[\w-]+", name):
            raise DashboardDataError(f"Dataset {name!r} needs a plain id and an object")
        rows: list[dict[str, Any]] = []
        if data.is_file():
            total += data.stat().st_size
            if total > limit:
                raise DashboardDataError("The dashboard's data is larger than 8 MB")
            raw = _read_json(data, f"data/{name}.json")
            rows = _rows(raw, name)
            if complete:
                _check_columns(name, info, raw, rows)
        elif complete:
            raise DashboardDataError(f"Missing data/{name}.json")
        datasets[name] = {**info, "rows": rows}
    return {"datasets": datasets, "figures": figures}


def _script(code: bytes) -> bytes:
    return b"<script>" + code + b"</script>"


def _json_script(name: str, value: Any) -> bytes:
    # Inside a script element only "</" can end it early, and in JSON it can only sit in a string,
    # where "<\/" reads the same.
    text = json.dumps(value, ensure_ascii=False).replace("</", "<\\/")
    return _script(f"window.{name}={text};".encode())


def render_dashboard(page: Path, body: bytes) -> bytes:
    """The page with `window.coscribe` (its datasets and figures) set before its own scripts run,
    d3 where the page asks for it with `<script data-coscribe-lib="d3"></script>`, and at its end
    what lets a reader see where a figure or chart came from. A page whose
    data cannot be read is served with the reason in `window.coscribe.error`, so it can say so."""
    try:
        payload: dict[str, Any] = read_dashboard_data(page)
    except DashboardDataError as exc:
        payload = {"datasets": {}, "figures": {}, "error": exc.public_message}
    return _render(body, payload)


def _tag(pattern: re.Pattern[bytes], body: bytes) -> re.Match[bytes] | None:
    """The first tag that `pattern` finds where a browser reads one."""
    at = 0
    while found := pattern.search(body, at):
        skipped = _NO_TAGS.search(body, at)
        if skipped is None or found.start() <= skipped.start():
            return found
        at = skipped.end()
    return None


def _render(body: bytes, payload: dict[str, Any], prefix: bytes = b"") -> bytes:
    """Embed precisely the data that the caller read and checked."""
    data = prefix + _json_script("coscribe", payload)
    if tag := _tag(_LIBRARY_TAG, body):
        # The vendored file holds no "</", so it goes in as it is.
        library = (_VENDOR / "d3.min.js").read_bytes()
        body = body[: tag.start()] + _script(library) + body[tag.end() :]
    head = _tag(_HEAD_OPEN, body)
    at = head.end() if head else 0
    body = body[:at] + data + body[at:]
    # After the page's own scripts, so what they drew is there to point at.
    sources = _script(_SOURCES.read_bytes())
    end = _tag(_BODY_CLOSE, body)
    return body[: end.start()] + sources + body[end.start() :] if end else body + sources
