"""Check a complete dashboard and export the checked snapshot as one HTML file."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from ._page import MAX_DATA_BYTES, DashboardDataError, _read_data, _render, is_dashboard

# The app sends a response header. A file opened directly needs its policy inside the page.
_OFFLINE = (
    b'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'
    b"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    b"img-src data: blob:; font-src data:; media-src data: blob:; "
    b"base-uri 'none'; form-action 'none'\">"
)


# Skip comments and quoted strings (e.g. generated content). Match just the introducer
# so a quoted URL is consumed as a single string on the next iteration.
_CSS_TOKEN = re.compile(
    r"""/\*.*?(?:\*/|\Z)|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|"""
    r"""(?P<resource>\burl\()|(?P<stylesheet>@import\b)""",
    re.I | re.S,
)
_EMBEDDED = re.compile(r"""\s*(?:["']\s*)?(?:data:|#)""", re.I)


_CANDIDATE = re.compile(r"[^, \t\n\f\r][^ \t\n\f\r]*")
_SRCSETS = {"srcset", "imagesrcset"}
# Only image and media elements may load data URLs under _OFFLINE. In particular,
# scripts and styles must be inline, and objects have no permitted source.
_MEDIA = {"img", "image", "feimage", "input", "audio", "video", "source", "track"}
_HREF_RESOURCES = {"link", "image", "feimage", "use", "script"}


def _srcset_urls(value: str) -> Iterator[str]:
    # A data URL contains commas. Only a trailing comma on a URL token, or the
    # comma after a width/density descriptor, starts the next candidate.
    start = 0
    while candidate := _CANDIDATE.search(value, start):
        url = candidate.group()
        yield url.rstrip(",")
        start = candidate.end()
        if not url.endswith(","):
            separator = value.find(",", start)
            if separator < 0:
                return
            start = separator + 1


def _offline_resource(tag: str, key: str, value: str) -> bool:
    if tag == "use":
        return value.strip().startswith("#")
    if tag not in _MEDIA:
        return False
    urls = _srcset_urls(value) if key in _SRCSETS else (value.strip(),)
    return all(url.lower().startswith("data:") for url in urls)


class _Bindings(HTMLParser):
    def __init__(self, data: dict[str, Any], errors: list[str]) -> None:
        super().__init__()
        self.data = data
        self.errors = errors
        self.in_style = False

    def _check_css(self, css: str) -> None:
        for token in _CSS_TOKEN.finditer(css):
            if token["stylesheet"]:
                self.errors.append("Write CSS inline instead of using @import for an offline page")
                break
            if token["resource"] and not _EMBEDDED.match(css, token.end()):
                self.errors.append("Embed CSS resources to use the page offline")
                break

    def handle_data(self, data: str) -> None:
        if self.in_style:
            self._check_css(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self.in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "style":
            self.in_style = True
        for key, value in attrs:
            if key == "style" and value:
                self._check_css(value)
            if key == "data-figure" and value not in self.data["figures"]:
                self.errors.append(f"Unknown data-figure: {value}")
            if key == "data-source" and value not in self.data["datasets"]:
                self.errors.append(f"Unknown data-source: {value}")
            resource = (
                key in {"src", "poster"}
                or key in _SRCSETS
                or (key in {"href", "xlink:href"} and tag in _HREF_RESOURCES)
                or (key == "data" and tag == "object")
            )
            if resource and value and not _offline_resource(tag, key, value):
                self.errors.append(f"Remove the {tag} {key} or inline its content for offline use")


def _errors(body: str, data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    datasets = data["datasets"]
    if not datasets:
        errors.append("Declare at least one dataset")
    for name, info in datasets.items():
        source = info.get("source")
        if not isinstance(source, str) or not source.strip():
            errors.append(f"Dataset {name} needs a source")
        try:
            datetime.fromisoformat(info.get("updated"))
        except (ValueError, TypeError):
            errors.append(f"Dataset {name} needs an ISO updated date")
    for name, figure in data["figures"].items():
        refs = figure.get("from") if isinstance(figure, dict) else None
        if not isinstance(refs, list) or not refs:
            errors.append(f"Figure {name} needs a nonempty from list")
        else:
            for ref in refs:
                if not isinstance(ref, str) or ref not in datasets:
                    errors.append(f"Figure {name} names an unknown dataset: {ref}")
    parser = _Bindings(data, errors)
    parser.feed(body)
    parser.close()
    return errors


def _write_new(output: Path, page: bytes) -> None:
    """A new file with the whole page, or none: what a full disk cut short would refuse the retry."""
    stream = output.open("xb")
    try:
        with stream:
            stream.write(page)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def _run(page: Path, output: Path | None) -> dict[str, Any]:
    try:
        if page.stat().st_size > MAX_DATA_BYTES:
            raise DashboardDataError("The dashboard is larger than 8 MB")
        body = page.read_bytes()
        if not is_dashboard(body):
            raise DashboardDataError("Missing the coscribe dashboard marker in the page head")
        data = _read_data(page, complete=True, limit=MAX_DATA_BYTES - len(body))
        errors = _errors(body.decode("utf-8"), data)
        report: dict[str, Any] = {
            "ok": not errors,
            "errors": errors,
            "datasets": {name: len(item["rows"]) for name, item in data["datasets"].items()},
            "figures": list(data["figures"]),
        }
        if output is not None and not errors:
            if output.suffix.lower() != ".html":
                raise DashboardDataError("Choose an .html output file")
            result = _render(body, data, _OFFLINE)
            _write_new(output, result)
            report["path"] = str(output)
        return report
    except DashboardDataError as exc:
        return {"ok": False, "errors": [str(exc)]}
    except FileExistsError:
        return {"ok": False, "errors": ["The output already exists. Choose a new file."]}
    except (OSError, UnicodeError):
        return {"ok": False, "errors": ["Could not read the UTF-8 dashboard or write the output."]}


def check_dashboard(page: Path) -> dict[str, Any]:
    """Report broken references, metadata, columns and inputs without writing a file."""
    return _run(page, None)


def build_dashboard(page: Path, output: Path | None = None) -> dict[str, Any]:
    """Export a checked page to a new HTML file. Existing files are never replaced."""
    return _run(page, output if output is not None else page.with_suffix(".offline.html"))
