"""The deterministic parts of the Doc routing evaluation: what the agent left is classified, and a
Doc is read as the app reads it."""

from __future__ import annotations

from pathlib import Path

from evals.doc_route import BRIEFS, Brief, classify, dates_in, doc_report, judge, summary

GOOD = """---
coscribe: doc
---

# Plan

Ships 15 March for 4,800.

> [!NOTE]
> Budget is not final.

```chart
bar Sales
| q | n |
| --- | --- |
| Q1 | 3 |
```
"""


def test_the_briefs_cover_the_three_routes() -> None:
    assert sorted({b.expect for b in BRIEFS}) == ["chat", "doc", "docx"]
    assert len({b.name for b in BRIEFS}) == len(BRIEFS) == 17


def test_what_the_agent_left_is_classified_and_an_input_left_alone_is_not_counted(
    tmp_path: Path,
) -> None:
    (tmp_path / "in.docx").write_bytes(b"input")
    (tmp_path / "plain.md").write_text("# Notes\n", encoding="utf-8")
    assert classify(tmp_path, {"in.docx": b"input"})["got"] == "plain_md"

    (tmp_path / "plan.md").write_text(GOOD, encoding="utf-8")
    found = classify(tmp_path, {"in.docx": b"input"})
    assert (found["got"], found["docs"], found["plain_md"]) == ("doc", ["plan.md"], ["plain.md"])

    (tmp_path / "in.docx").write_bytes(b"changed")
    assert classify(tmp_path, {"in.docx": b"input"})["docx"] == ["in.docx"]
    assert classify(tmp_path / "nothing-here", {})["got"] == "none"


def test_a_doc_is_read_for_raw_blocks_bad_charts_and_missing_facts() -> None:
    good = doc_report(GOOD, ("15 March", "4,800"))
    assert good["blocks"] == {"heading": 1, "paragraph": 1, "callout": 1, "chart": 1}
    assert not (good["raw_blocks"] or good["bad_charts"] or good["missing_facts"])

    broken = GOOD.replace("| Q1 | 3 |", "| Q1 | lots |") + "\n<div>x</div>\n"
    report = doc_report(broken, ("15 March", "June"))
    assert report["raw_blocks"] == ["html"] and len(report["bad_charts"]) == 1
    assert report["missing_facts"] == ["June"]


def test_a_route_is_right_only_when_it_is_the_expected_one(tmp_path: Path) -> None:
    (tmp_path / "plan.md").write_text(GOOD, encoding="utf-8")
    brief = Brief("x", "write", "doc", ("15 March",))

    right = judge(brief, tmp_path, {}, {"Skill": 1})
    wrong = judge(Brief("y", "write", "docx"), tmp_path, {}, {})

    assert right["route_ok"] and right["skill_loaded"] and right["valid"]
    assert not wrong["route_ok"] and not wrong["skill_loaded"]
    # A result recorded before the rename, re-judged with --check-only.
    assert judge(brief, tmp_path, {}, {"load_skill": 1})["skill_loaded"]


def test_an_answer_in_chat_is_the_right_route_when_no_file_was_left(tmp_path: Path) -> None:
    chat = Brief("q", "what is margin?", "chat")

    assert judge(chat, tmp_path, {}, {})["route_ok"]
    (tmp_path / "plan.md").write_text(GOOD, encoding="utf-8")
    assert not judge(chat, tmp_path, {}, {})["route_ok"]


def test_a_doc_report_counts_words_and_the_blanks_left_for_the_person() -> None:
    source = (
        "---\ncoscribe: doc\n---\n\n# Plan\n\n"
        "- [ ] Book [venue] by [date], see [it](p.md).\n\n会议纪要\n"
    )

    report = doc_report(source, ())

    assert report["placeholders"] == ["venue", "date"]
    assert report["words"] == 1 + 1 + 6 + 4


APOLOGY = Brief(
    "a",
    "Draft a letter: order 4471 ships on 22 June 2026, five days late, with a 3% discount.",
    "chat",
    ("4471", "3%"),
    made_up=("next invoice", "booked"),
)


def test_dates_are_read_however_a_draft_writes_them() -> None:
    text = "22 June 2026, June 17th, 3rd of Sept, 2026-12-07, 6月22日, 4471 pallets, June 2026"

    assert dates_in(text) == {
        (2026, 6, 22),
        (None, 6, 17),
        (None, 9, 3),
        (2026, 12, 7),
        (None, 6, 22),
    }
    assert dates_in("June 22, 2027 and 2026年6月22日") == {(2027, 6, 22), (2026, 6, 22)}


def test_a_chat_draft_is_held_to_the_facts_and_dates_its_brief_gave(tmp_path: Path) -> None:
    faithful = "Dear Ms Okafor,\n\nOrder 4471 ships on 22 June 2026 with a 3% discount.\n\n[Date]"
    invented = (
        "17 June 2026 was the date we confirmed. Order 4471 now ships on June 22; your 3% "
        "discount will be credited to your next invoice and a delivery slot is booked."
    )

    good = judge(APOLOGY, tmp_path, {}, {}, [faithful])
    bad = judge(APOLOGY, tmp_path, {}, {}, [invented])
    short = judge(APOLOGY, tmp_path, {}, {}, ["Order 4471 ships on 22 June."])

    assert good["valid"] and good["made_up"] == {"dates": [], "commitments": []}
    assert good["chat"]["placeholders"] == ["Date"]
    assert not bad["valid"]
    assert bad["made_up"] == {"dates": ["17-06-2026"], "commitments": ["next invoice", "booked"]}
    assert not short["valid"] and short["chat"]["missing_facts"] == ["3%"]
    assert "17-06-2026, next invoice, booked" in summary(
        [{**bad, "task": "a", "expect": "chat", "cost": 0, "model_calls": 1}]
    )


def test_a_doc_draft_is_read_for_made_up_dates_and_a_brief_without_the_list_is_not(
    tmp_path: Path,
) -> None:
    source = "---\ncoscribe: doc\n---\n\n7 June 2026\n\nOrder 4471 ships 22 June, 3% off.\n"
    (tmp_path / "letter.md").write_text(source, encoding="utf-8")

    held = judge(Brief("d", APOLOGY.text, "doc", ("4471",), made_up=("booked",)), tmp_path, {}, {})
    free = judge(Brief("e", APOLOGY.text, "doc", ("4471",)), tmp_path, {}, {})

    assert held["made_up"] == {"dates": ["07-06-2026"], "commitments": []} and not held["valid"]
    assert "made_up" not in free and free["valid"]


def test_an_answer_in_chat_with_no_facts_to_check_is_not_read_as_a_draft(tmp_path: Path) -> None:
    report = judge(Brief("q", "what is margin?", "chat"), tmp_path, {}, {}, ["On 3 May..."])

    assert report["route_ok"] and "chat" not in report and "made_up" not in report


def test_a_changed_year_is_made_up_and_a_blank_or_a_note_of_what_was_not_assumed_is_not(
    tmp_path: Path,
) -> None:
    moved = "Order 4471 ships on 22 June 2027 with a 3% discount."
    noted = (
        "Order 4471 ships on 22 June with a 3% discount.\n\n[Confirm whether a delivery slot is "
        "booked]\n\nI haven't said the discount is credited to the next invoice."
    )

    assert judge(APOLOGY, tmp_path, {}, {}, [moved])["made_up"]["dates"] == ["22-06-2027"]
    report = judge(APOLOGY, tmp_path, {}, {}, [noted])
    assert report["made_up"] == {"dates": [], "commitments": []} and report["valid"]


def test_a_negation_elsewhere_in_the_sentence_does_not_hide_a_commitment(tmp_path: Path) -> None:
    hidden = (
        "Order 4471 ships on 22 June with a 3% discount; we have booked a delivery slot at no "
        "extra cost. The discount is credited to your next invoice without any action from you."
    )
    negated = (
        "Order 4471 ships on 22 June with a 3% discount. A delivery slot has not been booked yet."
    )

    assert judge(APOLOGY, tmp_path, {}, {}, [hidden])["made_up"]["commitments"] == [
        "next invoice",
        "booked",
    ]
    assert judge(APOLOGY, tmp_path, {}, {}, [negated])["made_up"]["commitments"] == []
