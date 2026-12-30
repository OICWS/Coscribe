"""A finished workbook's findings for CheckDocument, by cell: formulas that show an error, and what
a reader would see wrong on each sheet (`findings.py`). The formulas are computed on a copy, so the
file itself is never written."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

from coscribe_xlsx import snapshot

from .calc import recalculate
from .findings import sheet_findings


def workbook_findings(path: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The findings, and each check that could not run with why. Raises what openpyxl raises for
    a file it cannot read as a workbook."""
    from coscribe_xlsx import open_workbook

    out_dir = Path(tempfile.mkdtemp(prefix="coscribe_book_check_"))
    try:
        copy = out_dir / path.name
        shutil.copyfile(path, copy)
        recalc = recalculate(
            copy, cache_source=lambda: snapshot(copy, open_workbook(copy)), original=path
        )
        workbook = open_workbook(str(copy))
        shown = open_workbook(str(copy), data_only=True)
        found = sheet_findings(workbook, shown, copy)
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)
    not_checked: dict[str, str] = {}
    if recalc["status"] == "skipped":
        not_checked["formulas"] = (
            f"{recalc['skipped_reason']}; the sheets were checked with the values last saved"
        )
    elif "unchecked" in recalc:
        cells = recalc["unchecked"]["cells"]
        not_checked["some formulas"] = f"{', '.join(cells)}: {recalc['unchecked']['why']}"
    findings = _formula_errors(recalc, workbook) + [
        {
            "severity": f.severity,
            "where": {"sheet": f.sheet, **({"cell": f.cell} if f.cell else {})},
            "problem": f.text,
            **({"fix": f.fix} if f.fix else {}),
        }
        for f in found
    ]
    return findings, not_checked


def _formula_errors(recalc: dict[str, Any], workbook: Any) -> list[dict[str, Any]]:
    findings = []
    for code, places in recalc.get("error_locations", {}).items():
        for place in places:
            sheet, cell = place.rsplit("!", 1)
            findings.append(
                {
                    "severity": "error",
                    "where": {"sheet": sheet, "cell": cell},
                    "problem": f"the formula shows {code}",
                    "evidence": str(workbook[sheet][cell].value),
                    "fix": "correct the formula or the cells it refers to",
                }
            )
    listed = len(findings)
    if recalc.get("total_errors", 0) > listed:
        findings.append(
            {
                "severity": "error",
                "where": {"part": "formulas"},
                "problem": f"{recalc['total_errors'] - listed} more formulas show an error",
            }
        )
    return findings
