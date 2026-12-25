"""The same tests run on the installed wheel without Coscribe or a transport."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from coscribe_dashboard import (
    MAX_DATA_BYTES,
    DashboardDataError,
    dashboard_folder,
    is_dashboard,
    read_dashboard_data,
    render_dashboard,
)

PAGE = (
    b'<html><head><meta name="coscribe" content="dashboard">'
    b'<script data-coscribe-lib="d3"></script></head>'
    b'<body><div data-figure="total"></div><script>draw()</script></body></html>'
)


@pytest.fixture
def page(tmp_path: Path) -> Path:
    file = tmp_path / "store.q3.html"
    file.write_bytes(PAGE)
    folder = tmp_path / "store.q3.dashboard"
    (folder / "data").mkdir(parents=True)
    manifest = {
        "datasets": {"sales": {"source": "book.xlsx", "updated": "2026-12-16"}},
        "figures": {"total": {"value": 12, "from": ["sales"]}},
    }
    (folder / "datasets.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "data/sales.json").write_text('[{"amount": 12}]', encoding="utf-8")
    return file


def test_render_includes_the_wheels_assets_and_keeps_the_sources(page: Path) -> None:
    assert is_dashboard(PAGE)
    assert dashboard_folder(page) == page.parent / "store.q3.dashboard"
    assert not is_dashboard(b" " * 8192 + PAGE)
    files = [p for p in page.parent.rglob("*") if p.is_file()]
    before = {p: p.read_bytes() for p in files}
    body = render_dashboard(page, PAGE)
    assert body.index(b"window.coscribe=") < body.index(b"scaleLinear") < body.index(b"draw()")
    assert b'"rows": [{"amount": 12}]' in body
    assert b'"from": ["sales"]' in body
    assert body.index(b"draw()") < body.index(b"Where this comes from") < body.index(b"</body>")
    assert {p: p.read_bytes() for p in files} == before


def test_invalid_row_width_and_combined_data_limit(page: Path) -> None:
    data = dashboard_folder(page) / "data/sales.json"
    data.write_text('{"columns":["amount"],"rows":[[1,2]]}', encoding="utf-8")
    with pytest.raises(DashboardDataError, match="same length"):
        read_dashboard_data(page)
    with data.open("wb") as handle:
        handle.truncate(MAX_DATA_BYTES)
    with pytest.raises(DashboardDataError, match="larger than 8 MB"):
        read_dashboard_data(page)


def test_failed_read_leaves_a_renderable_page_without_partial_figures(
    page: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = dashboard_folder(page) / "data/sales.json"
    original = Path.read_text

    def read(path: Path, *, encoding: str) -> str:
        if path == data:
            raise PermissionError("locked")
        return original(path, encoding=encoding)

    monkeypatch.setattr(Path, "read_text", read)
    with pytest.raises(DashboardDataError, match="sales.json"):
        read_dashboard_data(page)
    body = render_dashboard(page, PAGE)
    assert b'"datasets": {}, "figures": {}, "error":' in body
    assert b"draw()" in body
    assert page.read_bytes() == PAGE
    assert data.read_bytes() == b'[{"amount": 12}]'


@pytest.mark.parametrize("number", ["9007199254740993", "-9007199254740993", "1" + "0" * 400 + "1"])
def test_a_number_the_page_would_change_is_refused(page: Path, number: str) -> None:
    data = dashboard_folder(page) / "data/sales.json"
    data.write_text(f'[{{"order": {number}}}]', encoding="utf-8")
    with pytest.raises(DashboardDataError, match="write it as text"):
        read_dashboard_data(page)


def test_numbers_and_ids_the_page_keeps_are_read(page: Path) -> None:
    data = dashboard_folder(page) / "data/sales.json"
    rows = [{"order": 9007199254740992}, {"order": "9007199254740993"}, {"order": 1.5}]
    data.write_text(json.dumps(rows), encoding="utf-8")
    assert read_dashboard_data(page)["datasets"]["sales"]["rows"] == rows


@pytest.mark.parametrize(
    "before",
    [
        b'<!-- <head><script data-coscribe-lib="d3"></script></body> -->',
        b'<!--><script>const note = "<!-- </body>";</script>',
        b"<style>/* <!-- */</style>",
    ],
)
def test_a_tag_in_a_comment_or_a_script_is_not_a_tag(page: Path, before: bytes) -> None:
    plain = render_dashboard(page, PAGE)
    assert render_dashboard(page, before + PAGE) == before + plain
    inside = PAGE.replace(b"<script data", before.replace(b"<head>", b"") + b"<script data")
    assert render_dashboard(page, inside).count(b"d3js.org") == plain.count(b"d3js.org") > 0
    assert b'"d3"></script></head>' not in render_dashboard(page, inside)
