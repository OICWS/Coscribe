"""The chart workbook can change without touching a byte of its slide or chart."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_pptx.manifest import MANIFEST, read_manifest, slide_digest, write_manifest
from PIL import Image
from pptx import Presentation

from coscribe.tools.office.pptx import SectionError, save_slide

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _OTHER, _TITLE, _change, _parts

# The line chart in the model's quarterly review has multiple series.
_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
 <text id="title" x="64" y="118" font-size="40">月度销售额（万元）</text>
 <g id="trend-chart" data-pptx-replace-with="chart"><metadata type="application/json">
 {"x":64,"y":192,"width":700,"height":400,"type":"line","font_size":18,
 "categories":["7 月","8 月","9 月"],
 "series":[{"name":"扫地机器人","values":[180.7,135.5,149.9]},
           {"name":"智能门锁","values":[152.0,96.5,115.2]},
           {"name":"智能音箱","values":[125.0,130.0,121.7]}]}
 </metadata></g>
 <g id="note">
  <rect x="834" y="186" width="320" height="238" fill="#EFF6FF"/>
  <text x="866" y="300" font-size="25">Q3 销售趋势</text>
 </g>
 <desc id="notes">数据来源：Q3销售数据.xlsx</desc>
</svg>"""


def _rewrite(deck: Path, key: str, data: bytes) -> None:
    parts = _parts(deck)
    parts[key] = data
    with ZipFile(deck, "w") as z:
        for name, blob in parts.items():
            z.writestr(name, blob)


def _change_asset(deck: Path, what: str) -> None:
    parts = _parts(deck)
    if what == "image":
        (photo,) = [k for k in parts if k.startswith("ppt/media/") and k.endswith(".png")]
        data = BytesIO()
        Image.new("RGB", (48, 65), "#AB4329").save(data, format="PNG")
        _rewrite(deck, photo, data.getvalue())
    elif what == "chart":
        chart = "ppt/charts/chart1.xml"
        assert b"96.5" in parts[chart]
        _rewrite(deck, chart, parts[chart].replace(b"96.5", b"995.5"))
    else:
        (name,) = [k for k in parts if k.startswith("ppt/embeddings/") and k.endswith(".xlsx")]
        buf = BytesIO()
        with ZipFile(BytesIO(parts[name])) as src, ZipFile(buf, "w") as out:
            for key in src.namelist():
                blob = src.read(key)
                if key == "xl/worksheets/sheet1.xml" and what == "workbook":
                    assert b"96.5" in blob
                    blob = blob.replace(b"96.5", b"995.5")
                out.writestr(key, blob)
            out.comment = b"Saved by another application"
        _rewrite(deck, name, buf.getvalue())


@pytest.mark.parametrize("what", ["image", "chart", "workbook", "repack"])
def test_record_distinguishes_embedded_edits_from_repacking(tmp_path: Path, what: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER), ("03.svg", _PAGE))
    entries = read_manifest(tmp_path / "pages" / MANIFEST)["pages"]
    assert entries[0].get("assets") is None
    assert entries[1].get("assets") and entries[2].get("assets")
    before = _parts(deck)
    _change_asset(deck, what)
    after = _parts(deck)
    assert [n for n in before if n.startswith("ppt/slides/") and before[n] != after[n]] == []
    if what in ("workbook", "repack"):
        assert before["ppt/charts/chart1.xml"] == after["ppt/charts/chart1.xml"]

    from coscribe_pptx.slide_assets import assets_match

    original = deck.read_bytes()
    slides = Presentation(str(deck)).slides
    assert [assets_match(e, s) for e, s in zip(entries, slides, strict=True)] == [
        True,
        what != "image",
        what not in ("chart", "workbook"),
    ]
    assert not assets_match({}, slides[1])
    assert not assets_match({}, slides[2])
    if what == "workbook":
        assert entries[2]["slide"] == slide_digest(slides[2])
    assert deck.read_bytes() == original


def test_a_local_save_must_not_replace_a_conflicting_chart_record(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _PAGE))
    folder = tmp_path / "pages"
    record = read_manifest(folder / MANIFEST)
    record["pages"][1]["assets"] = "0" * 64
    write_manifest(folder, record)
    request = _change(deck)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError, match="inconsistent slide assets"):
        save_slide(deck, 0, **request)
    assert _snapshot(tmp_path) == before
