"""Undo and redo in the Slides panel (design §9): every build records the pages, an undo puts
the previous ones back and builds the deck, a change after an undo drops what was undone."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from coscribe.tools.office.pptx import (
    deck_history,
    read_deck,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_engine import CARDS, COVER


def _deck(tmp_path: Path) -> Path:
    folder = tmp_path / "pages"
    folder.mkdir()
    (folder / "01-cover.svg").write_text(COVER, encoding="utf-8")
    (folder / "02-cards.svg").write_text(CARDS, encoding="utf-8")
    assert build_deck(folder, tmp_path / "deck.pptx", resource_root=tmp_path).ok
    return tmp_path / "deck.pptx"


def _save(deck: Path, tmp_path: Path, transition: str) -> None:
    read = slide_parts(deck, 0, tmp_path)
    source = read["source"].replace("<section", f'<section data-transition="{transition}"', 1)
    save_slide(deck, 0, source=source, version=read["version"], resource_root=tmp_path)


def test_an_edit_is_undone_and_redone(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    assert deck_history(deck) == {"undo": None, "redo": None}
    _save(deck, tmp_path, "fade")
    assert deck_history(deck) == {"undo": "you", "redo": None}

    result = step_history(deck, -1, resource_root=tmp_path)
    assert result.pop("receipt")["requested"] == ["restore slide 1"]
    assert result == {"undo": None, "redo": "you"}
    names = [s["name"] for s in read_deck(deck)["slides"]]
    assert names == ["01-cover.svg", "02-cards.svg"] and not read_deck(deck)["changed"]
    assert not (tmp_path / "pages" / "01-cover.html").exists()

    step_history(deck, 1, resource_root=tmp_path)
    assert read_deck(deck)["slides"][0]["transition"] == "fade"
    with pytest.raises(ValueError):
        step_history(deck, 1, resource_root=tmp_path)


def test_coscribes_build_is_one_step_and_a_new_change_drops_the_undone_ones(
    tmp_path: Path,
) -> None:
    deck = _deck(tmp_path)
    folder = tmp_path / "pages"
    (folder / "02-cards.svg").write_text(CARDS.replace("</svg>", "<rect/></svg>"), "utf-8")
    build_deck(folder, deck, resource_root=tmp_path)
    assert deck_history(deck)["undo"] == "coscribe"
    step_history(deck, -1, resource_root=tmp_path)
    assert (folder / "02-cards.svg").read_text(encoding="utf-8") == CARDS
    _save(deck, tmp_path, "push")
    assert deck_history(deck) == {"undo": "you", "redo": None}


def _rename(deck: Path, title: str) -> None:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    old = ET.fromstring(slide["source"]).findtext('./*[@id="title"]')
    assert old
    save_slide(
        deck,
        0,
        source=slide["source"].replace(old, title),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


def test_discard_after_fifty_five_edits_keeps_last_build_and_redoes_them_together(
    tmp_path: Path,
) -> None:
    deck = _deck(tmp_path)
    folder = tmp_path / "pages"
    page = folder / "01-cover.svg"
    _rename(deck, "试改")
    delivered = COVER.replace("第三季度经营回顾", "年终汇报第1版")
    page.write_text(delivered, encoding="utf-8")
    assert build_deck(folder, deck, resource_root=tmp_path, replace_changes=True).ok
    before = deck.read_bytes()
    for number in range(55):
        _rename(deck, f"业务回顾第{number}稿")
    after = page.read_bytes()
    assert "第54稿" in after.decode()
    assert len([p for p in (folder / ".history").iterdir() if p.is_dir()]) == 50
    step_history(deck, -1, resource_root=tmp_path, discard=True)
    assert page.read_text(encoding="utf-8") == delivered
    assert deck.read_bytes() == before
    assert deck_history(deck)["redo"] == "you"
    step_history(deck, 1, resource_root=tmp_path)
    assert page.read_bytes() == after
    step_history(deck, -1, resource_root=tmp_path)
    assert "第53稿" in page.read_text(encoding="utf-8")


def test_redo_after_discard_stops_at_the_edit_visible_when_discarding(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    for name in ("经营回顾", "经营计划", "经营预测"):
        _rename(deck, name)
    step_history(deck, -1, resource_root=tmp_path)
    step_history(deck, -1, resource_root=tmp_path, discard=True)
    step_history(deck, 1, resource_root=tmp_path)
    assert "经营计划" in slide_parts(deck, 0, tmp_path)["source"]
    step_history(deck, 1, resource_root=tmp_path)
    assert "经营预测" in slide_parts(deck, 0, tmp_path)["source"]


def test_discard_refuses_a_legacy_history_with_no_coscribe_state(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine.view_history import IncompleteHistory

    deck = _deck(tmp_path)
    _rename(deck, "销售计划")
    log = tmp_path / "pages/.history/states.json"
    log.write_text(log.read_text(encoding="utf-8").replace('"coscribe"', '"you"'), "utf-8")
    before = deck.read_bytes(), log.read_bytes()
    with pytest.raises(IncompleteHistory):
        step_history(deck, -1, resource_root=tmp_path, discard=True)
    assert (deck.read_bytes(), log.read_bytes()) == before


@pytest.mark.parametrize("discard", [True, False])
def test_redo_retains_the_chart_workbook_dates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, discard: bool
) -> None:
    from datetime import UTC, datetime
    from unittest.mock import Mock

    # The revenue chart from the recorded Chinese Q3 deck. A rebuild writes
    # fresh core properties in each embedded workbook, even on unedited slides.
    chart = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
<g id="month-chart" data-pptx-replace-with="chart"><metadata type="application/json">
{"x": 64, "y": 190, "width": 620, "height": 400, "type": "column",
 "categories": ["7 月", "8 月", "9 月"],
 "series": [{"name": "销售额（万元）", "values": [547.7, 476.1, 533.3],
             "point_colors": ["#94A3B8", "#B4342C", "#2B6CB0"]}],
 "data_labels": {"number_format": "0.0"}, "font_size": 18,
 "style": {"colors": ["#94A3B8"], "text_color": "#374151", "grid_color": "#E5E7EB"}}
</metadata></g></svg>"""
    folder = tmp_path / "pages"
    folder.mkdir()
    (folder / "01-cover.svg").write_text(COVER, encoding="utf-8")
    (folder / "02-chart.svg").write_text(chart, encoding="utf-8")
    deck = tmp_path / "deck.pptx"
    assert build_deck(folder, deck, resource_root=tmp_path).ok
    before = deck.read_bytes()
    _rename(deck, "经营情况")
    latest = deck.read_bytes()
    clock = Mock(wraps=datetime)
    clock.now.return_value = datetime(2007, 10, 10, tzinfo=UTC)
    monkeypatch.setattr("xlsxwriter.core.datetime", clock)
    step_history(deck, -1, discard=discard, resource_root=tmp_path)
    assert deck.read_bytes() == before
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == latest
