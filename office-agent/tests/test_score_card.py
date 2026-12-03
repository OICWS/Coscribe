"""scripts/score_card.py: the README's score card says what docs/scores/scores.toml says."""

from __future__ import annotations

import importlib.util
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "office-agent" / "scripts" / "score_card.py"
SCORES = ROOT / "docs" / "scores" / "scores.toml"


@pytest.fixture(scope="module")
def card() -> ModuleType:
    spec = importlib.util.spec_from_file_location("score_card", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["score_card"] = module
    spec.loader.exec_module(module)
    return module


def test_the_committed_cards_are_drawn_from_the_scores(card: ModuleType) -> None:
    assert card.main(["--check"]) == 0


def test_every_score_names_a_record_that_exists() -> None:
    for score in tomllib.loads(SCORES.read_text("utf-8"))["score"]:
        assert (ROOT / score["record"]).is_file(), score["name"]


def test_the_readme_badges_show_the_same_values() -> None:
    readme = (ROOT / "README.md").read_text("utf-8")
    for score in tomllib.loads(SCORES.read_text("utf-8"))["score"]:
        badge = next(line for line in readme.splitlines() if f"/badge/{score['name']}-" in line)
        assert score["value"] in badge, score["name"]


def test_a_card_shows_each_score_and_escapes_its_text(card: ModuleType) -> None:
    data = {
        "model": "M",
        "score": [
            {
                "name": "A & B",
                "by": "x",
                "value": "0.5",
                "unit": "u",
                "fraction": 0.5,
                "sample": "s",
                "note": "n",
                "date": "d",
            },
        ]
        * 3,
    }
    svg = card.render(data, card.THEMES["light"])
    assert svg.count("A &amp; B") == 3
    assert 'width="114"' in svg  # half of the 228px bar


def test_the_card_refuses_a_count_it_cannot_lay_out(card: ModuleType) -> None:
    with pytest.raises(ValueError):
        card.render({"model": "M", "score": []}, card.THEMES["dark"])
