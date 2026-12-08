"""A finished deck's findings for CheckDocument, by slide: what the compiled-deck checker sees on
any deck (text off the slide, text over text, text that cannot be read, XML PowerPoint repairs),
and what only matters once the file leaves this computer (a hidden slide, a font another machine
may lack, heavy media)."""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

from pptx import Presentation

from .engine.checker import check_deck
from .engine.compiler import CompileReport, PageReport
from .toolkit_helpers import DELIVERY_MEDIA_ADVISORY_BYTES, analyze_pptx_delivery


def deck_findings(path: Path) -> list[dict[str, Any]]:
    """Raises what python-pptx raises for a file it cannot read as a deck."""
    count = len(Presentation(str(path)).slides)
    report = CompileReport(path, [PageReport(str(n)) for n in range(1, count + 1)])
    # Without the texts the deck was made from, every number would read as invented.
    check_deck(report, sources=None)
    findings = [
        _finding(severity, {"slide": n}, problem)
        for n, page in enumerate(report.pages, 1)
        for severity, problems in (("error", page.errors), ("warning", page.warnings))
        for problem in problems
    ]
    delivery = analyze_pptx_delivery(path)
    findings += [
        _finding(
            "warning",
            {"slide": n},
            "the slide is hidden and will not show in a slideshow",
            fix="show it, or delete it if it was left behind",
        )
        for n in delivery["hidden_slides"]
    ]
    if delivery["unsafe_fonts"]:
        findings.append(
            _finding(
                "warning",
                {"part": "fonts"},
                "fonts another computer may not have, so its lines can break differently",
                evidence=", ".join(delivery["unsafe_fonts"]),
                fix="use a font that ships with Windows and macOS, or embed the fonts",
            )
        )
    findings += _media(path)
    return findings


def _media(path: Path) -> list[dict[str, Any]]:
    with zipfile.ZipFile(path) as archive:
        media = [i for i in archive.infolist() if i.filename.startswith("ppt/media/")]
    total = sum(info.file_size for info in media)
    if total <= DELIVERY_MEDIA_ADVISORY_BYTES:
        return []
    largest = sorted(media, key=lambda info: info.file_size, reverse=True)[:3]
    return [
        _finding(
            "warning",
            {"part": "media"},
            f"pictures and media add up to {total / 1_000_000:.1f} MB, heavy for email",
            evidence=", ".join(f"{i.filename} ({i.file_size / 1_000_000:.1f} MB)" for i in largest),
            fix="compress the largest pictures",
        )
    ]


def _finding(
    severity: str, where: dict[str, Any], problem: str, *, evidence: str = "", fix: str = ""
) -> dict[str, Any]:
    finding: dict[str, Any] = {"severity": severity, "where": where, "problem": problem}
    if evidence:
        finding["evidence"] = evidence
    if fix:
        finding["fix"] = fix
    return finding
