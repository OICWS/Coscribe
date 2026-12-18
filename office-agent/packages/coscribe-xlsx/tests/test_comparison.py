"""Public comparison contract, with no writer or calculator installed."""

from pathlib import Path

from coscribe_xlsx import Scope, snapshot
from openpyxl import Workbook


def test_only_the_requested_field_can_change(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.append([7, "=A1*2"])
    before, after = tmp_path / "before.xlsx", tmp_path / "after.xlsx"
    book.save(before)
    sheet["A1"] = 8
    sheet["A1"].number_format = "0.00"
    book.save(after)
    original = before.read_bytes(), after.read_bytes()
    scope = Scope(snapshot(before), requested={("Sheet", "cell", "A1")})
    report = scope.differences(snapshot(after))
    assert report.requested == ["cell Sheet!A1"]
    assert report.collateral == ["style Sheet!A1"]
    assert report.unverified == {("Sheet", "recalculated", "B1"): "missing_formula_cache"}
    assert report.allowed_consequences == []
    assert (before.read_bytes(), after.read_bytes()) == original


def test_changed_cache_is_not_proof_of_recalculation() -> None:
    key = ("Sheet", "recalculated", "B1")
    scope = Scope({key: ("n", "14")})
    after = {key: ("n", "16")}
    assert scope.differences(after).unverified == {
        ("Sheet", "recalculated", "B1"): "unchecked_cache"
    }
    assert scope.differences(after, verified_caches=True).allowed_consequences == [
        "recalculated Sheet!B1"
    ]
    assert scope.differences(scope.before).allowed_consequences == []
    stale = {**scope.before, ("Sheet", "cell", "A1"): ("n", 8)}
    assert scope.differences(stale).unverified == {key: "unchecked_cache"}


def test_missing_chart_cache_and_pivot_loss_are_both_reported() -> None:
    series = ("Data", "series", "D4 #1")
    before = {
        series: "A1:A3",
        ("Data", "chart cache", "D4 #1"): [1, 2, 3],
        ("Data", "pivot cache", "Sales"): frozenset({("Data", "Sales")}),
    }
    report = Scope(before).differences({series: "A1:A3"})
    assert report.collateral == ["pivot cache Data!Sales"]
    assert report.unverified == {("Data", "chart cache", "D4 #1"): "missing_chart_cache"}


def test_read_only_comparison_reports_new_errors_without_verifying_caches() -> None:
    changed = ("Sheet", "recalculated", "B1")
    existing = ("Sheet", "recalculated", "B2")
    scope = Scope({changed: ("n", "14"), existing: ("e", "#N/A")})
    after = {changed: ("e", "#DIV/0!"), existing: ("e", "#N/A")}

    report = scope.differences(after)

    assert report.new_errors == ["Sheet!B1 #DIV/0!"]
    assert report.unverified == {changed: "unchecked_cache", existing: "unchecked_cache"}
    assert report.allowed_consequences == []
