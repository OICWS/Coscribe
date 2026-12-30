"""Dashboard commands use the same inputs and exit codes for a page and its export."""

from __future__ import annotations

import errno
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from coscribe_dashboard import MAX_DATA_BYTES


@pytest.fixture
def page(tmp_path: Path) -> Path:
    shutil.copytree(Path(__file__).with_name("sample"), tmp_path / "sample")
    return tmp_path / "sample/sales.html"


def _run(*args: str | Path, status: int = 0) -> dict[str, Any]:
    result = subprocess.run(
        [sys.executable, "-m", "coscribe_dashboard.cli", *args],
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == status, (result.stdout, result.stderr)
    report = json.loads(result.stdout)
    assert report["ok"] == (status == 0)
    return report


def test_check_and_build_leave_the_source_intact(page: Path, tmp_path: Path) -> None:
    original = page.read_bytes()
    checked = _run("check", page)
    assert checked["datasets"] == {"orders": 2}
    assert checked["figures"] == ["total"]
    default = page.with_suffix(".offline.html")
    assert not default.exists()
    assert _run("build", page)["path"] == str(default)
    output = tmp_path / "report.html"
    assert _run("build", page, "-o", output)["path"] == str(output)
    assert output.read_bytes() == default.read_bytes()
    assert b"window.coscribe=" in output.read_bytes()
    assert "already exists" in str(_run("build", page, "-o", page, status=1)["errors"])
    assert page.read_bytes() == original


def test_an_export_cut_short_leaves_no_file(page: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coscribe_dashboard import _export

    class Full(io.FileIO):
        def write(self, data: Any) -> int:
            super().write(data[:128])
            raise OSError(errno.ENOSPC, "No space left on device")

    plain = Path.open

    def opened(self: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        return Full(self, mode) if mode == "xb" else plain(self, mode, *args, **kwargs)

    output = page.with_suffix(".offline.html")
    with monkeypatch.context() as full:
        full.setattr(Path, "open", opened)
        assert "write the output" in str(_export.build_dashboard(page)["errors"])
    assert not output.exists()
    assert _run("build", page)["path"] == str(output)
    kept = output.read_bytes()
    assert "already exists" in str(_run("build", page, status=1)["errors"])
    assert output.read_bytes() == kept


def _rejected(page: Path, message: str) -> None:
    errors = _run("check", page, status=1)["errors"]
    assert message in str(errors)
    assert _run("build", page, status=1)["errors"] == errors
    assert not page.with_suffix(".offline.html").exists()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("from", ["orders", "other"], "total"),
        ("from", [], "total"),
        ("source", " ", "source"),
        ("updated", None, "updated"),
        ("updated", "2026-02-31", "updated"),
    ],
)
def test_bad_manifest(page: Path, field: str, value: object, message: str) -> None:
    index = page.parent / "sales.dashboard/datasets.json"
    data = json.loads(index.read_bytes())
    item = data["figures"]["total"] if field == "from" else data["datasets"]["orders"]
    item[field] = value
    index.write_text(json.dumps(data), encoding="utf-8")
    _rejected(page, message)


@pytest.mark.parametrize(
    ("markup", "message"),
    [
        ('<span data-figure="missing"></span>', "missing"),
        ('<div data-source="missing"></div>', "missing"),
        ('<link rel="stylesheet" href="data:text/css,body%7Bcolor:red%7D">', "offline"),
        ('<script src="data:text/javascript,void(0)"></script>', "offline"),
        ('<object data="data:text/plain,chart"></object>', "offline"),
        ("<style>@import url(data:text/css,body%7Bcolor:red%7D);</style>", "offline"),
        ('<script src="https://example.org/d3.js"></script>', "offline"),
        ('<style>body { background: url("https://example.org/chart.png") }</style>', "offline"),
        ('<style>@import "theme.css";</style>', "offline"),
        ('<div style="background-image: URL(chart.png)"></div>', "offline"),
        (
            '<img srcset="data:image/png;base64,AAAA 1x, https://example.org/chart.png 2x">',
            "offline",
        ),
        ('<source srcset="data:image/png;base64,AAAA, chart.png 640w">', "offline"),
    ],
)
def test_bad_page(page: Path, markup: str, message: str) -> None:
    page.write_bytes(page.read_bytes().replace(b"</body>", markup.encode() + b"</body>"))
    _rejected(page, message)


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([{"city": "Rome", "total": 10}], "columns"),
        ({"columns": ["city", "amount"], "rows": [["Rome"]]}, "same length"),
        ({"columns": ["amount", "city"], "rows": [[10, "Rome"]]}, "columns"),
    ],
)
def test_bad_columns(page: Path, rows: object, message: str) -> None:
    (page.parent / "sales.dashboard/data/orders.json").write_text(
        json.dumps(rows), encoding="utf-8"
    )
    _rejected(page, message)


def test_embedded_css_and_local_paint_references_are_available_offline(page: Path) -> None:
    styles = (
        b"<style>/* url(ignored) */ .plot { fill: url(#pattern) }"
        b'.key::after { content: "url(text)" }</style>'
        b'<div style="background: url(data:image/png;base64,AAAA)"></div>'
        b'<svg><use href="#pattern"/></svg>'
    )
    page.write_bytes(page.read_bytes().replace(b"</body>", styles + b"</body>"))
    assert _run("build", page)["ok"]


def test_embedded_srcset_candidates_keep_their_data_commas(page: Path) -> None:
    image = b'<img srcset="data:image/png;base64,AAAA 1x, data:image/png;base64,BBBB 2x">'
    page.write_bytes(page.read_bytes().replace(b"</body>", image + b"</body>"))
    assert _run("build", page)["ok"]


def test_unavailable_rows_and_size_of_all_inputs(page: Path) -> None:
    rows = page.parent / "sales.dashboard/data/orders.json"
    rows.unlink()
    _rejected(page, "orders.json")
    with rows.open("wb") as stream:
        stream.truncate(MAX_DATA_BYTES)
    _rejected(page, "8 MB")
