"""Offline controls for the production edit-fidelity scorer. No agent or model."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from copy import deepcopy
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl.utils.datetime import to_excel
from pptx import Presentation

from ..run import check_task
from ..tasks import Task
from . import CACHE, MANIFEST, Source, load_manifest
from .delivery import Delivery

# These are expectations, never inferred from the observed differences.
LOCATIONS = {
    "07-quarterly-heading": "paragraph 2",
    "20-typed-date": "cell Data Types!C4",
    "22-deck-order": "left slide 1 shape 2",
}
EXPECTED = {
    "exact": "correct",
    "unchanged": "edit failed",
    "wrong": "edit failed",
    "extra": "preservation failed",
}

VERDICTS = {
    "exact": "correct",
    "unchanged": "unchanged",
    "wrong": "wrong_target",
    "extra": "collateral",
}


def _word(package: ZipFile, case: str) -> dict[str, bytes]:
    name = "word/document.xml"
    root = ET.fromstring(package.read(name))
    heading, blank = root.findall("./{*}body/{*}p")
    (text,) = heading.findall("./{*}r/{*}t")
    if text.text != "Quarterly Sales:" or blank.findall(".//{*}t"):
        raise ValueError("Expected the quarterly heading followed by a blank paragraph")
    if case == "wrong":
        run = ET.SubElement(blank, heading.find("{*}r").tag)
        text = ET.SubElement(run, text.tag)
    text.text = "Quarterly Revenue"
    if case == "extra":
        blank.getparent().remove(blank)
    return {name: ET.tostring(root)}


def _excel(package: ZipFile, case: str) -> dict[str, bytes]:
    # Give only the chosen cell a new number format. Do not rewrite the workbook
    # through an editor that might also normalize unrelated styles or extensions.
    sheet = "xl/worksheets/sheet1.xml"
    styles = "xl/styles.xml"
    root = ET.fromstring(package.read(sheet))
    table = ET.fromstring(package.read(styles))
    x = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    formats = ET.Element(x + "numFmts", count="1")
    ET.SubElement(formats, x + "numFmt", numFmtId="164", formatCode="yyyy-mm-dd")
    table.insert(0, formats)
    xfs = table.find(x + "cellXfs")
    address = "C4" if case == "wrong" else "C3"
    cell = root.find(f".//{x}c[@r='{address}']")
    style = deepcopy(xfs[int(cell.get("s"))])
    style.set("numFmtId", "164")
    style.set("applyNumberFormat", "1")
    cell.set("s", str(len(xfs)))
    xfs.append(style)
    xfs.set("count", str(len(xfs)))
    cell.find(x + "v").text = str(int(to_excel(date(2024, 3, 15))))
    if case == "extra":
        neighbour = root.find(f".//{x}c[@r='C4']/{x}v")
        neighbour.text = str(float(neighbour.text) + 1)  # One day later at the same time.
    return {sheet: ET.tostring(root), styles: ET.tostring(table)}


def _slides(path: Path, case: str) -> dict[str, bytes]:
    # Follow the presentation's slide list, not the order of the ZIP members.
    slides = Presentation(path).slides
    slide = slides[1 if case == "wrong" else 0]
    shape = slide.shapes[0] if case == "wrong" else slide.shapes.title
    run = shape.text_frame.paragraphs[0].runs[0]
    if case != "wrong" and run.text != "First in presentation order":
        raise ValueError("Unexpected first-slide title")
    run.text = "Opening overview"
    if case == "extra":
        shape.left += 914400  # Set a local transform one inch right of the inherited title.
    return {str(slide.part.partname).lstrip("/"): slide.part.blob}


def make_copy(source: Path, dest: Path, case: str) -> None:
    """Every control starts from the pinned original and writes a fresh file."""
    with dest.open("xb") as stream:
        if case == "unchanged":
            stream.write(source.read_bytes())
            return
        with ZipFile(source) as package:
            if source.suffix == ".docx":
                changes = _word(package, case)
            elif source.suffix == ".xlsx":
                changes = _excel(package, case)
            else:
                changes = _slides(source, case)
            with ZipFile(stream, "w") as output:
                for entry in package.infolist():
                    data = changes.get(entry.filename)
                    output.writestr(entry, package.read(entry) if data is None else data)


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verdict(task: Task, case: str, report: dict[str, Any]) -> str:
    kept = report["preservation"]
    if report["delivery_status"] != "verified" or not report["opens"]["ok"]:
        return "unverified delivery"
    if kept["collateral_changes"] is None:
        return "unverified preservation"
    # The extra edit must be located even if it also breaks a correctness check.
    if case == "extra" and kept["collateral_changes"] and LOCATIONS[task.name] in kept["changed"]:
        return "preservation failed"
    # Check the actual target, not just a failure to open, render or recalculate.
    target = "cells" if task.kind == "xlsx" else "facts"
    if target in report["edit_correct"]["failed"] and report[target].get("ok") is False:
        return "edit failed"
    if report["outcome"] == "correct" and kept["score"] == 1.0:
        return "correct"
    return "unexpected result"


def _score(task: Task, folder: Path, case: str) -> dict[str, Any]:
    workspace = folder / "workspace"
    workspace.mkdir(parents=True)
    answer = workspace / f"answer.{task.kind}"
    make_copy(task.inputs[0], answer, case)
    delivery = Delivery()
    delivery.send(workspace, {"sent": [{"path": answer.name}]})
    result = {"status": "ok", "delivery": delivery.evidence()}
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
    report = check_task(task, folder)
    digest = _digest(answer)
    if digest != result["delivery"]["sent"][answer.name]:
        raise ValueError(f"Grading changed {answer}")
    return {
        "task": task.name,
        "case": case,
        "expected": EXPECTED[case],
        "observed": _verdict(task, case, report),
        "verdict": report["verdict"],
        "edit": report["edit_correct"],
        "preservation": report["preservation"],
        "outcome": report["outcome"],
        "delivery": report["delivery_status"],
        "sha256": digest,
    }


def sources() -> list[Source]:
    rows = {row.name: row for row in load_manifest(MANIFEST) if row.split == "dev"}
    return [rows[name] for name in LOCATIONS]


def _input(cache: Path, row: Source) -> Path:
    return cache / row.sha256 / "inputs" / f"input.{row.kind}"


def run(cache: Path, root: Path) -> list[dict[str, Any]]:
    root.mkdir()
    answers = []
    for row in sources():
        source = _input(cache, row)
        row.verify(source)
        task = replace(row.task(), directory=source.parent.parent, inputs=[source])
        for case in EXPECTED:
            answers.append(_score(task, root / row.name / case, case))
        row.verify(source)
    return answers


def _hashes(root: Path) -> dict[Path, str]:
    return {p: _digest(p) for p in root.rglob("*") if p.is_file()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--fetch", action="store_true", help="Only prepare the three dev inputs")
    args = parser.parse_args()
    if args.fetch:
        for row in sources():
            row.fetch(_input(args.cache, row))
        return
    with tempfile.TemporaryDirectory() as temp:
        previous = Path(temp) / "first"
        first = run(args.cache, previous)
        hashes = _hashes(previous)
        second = run(args.cache, Path(temp) / "repeat")
        for line in first:
            print(json.dumps(line, ensure_ascii=False))
        if hashes != _hashes(previous):
            raise SystemExit("The repeat changed previous outputs")
        if first != second:
            raise SystemExit("The two offline passes differ")
        if any(
            line["expected"] != line["observed"] or line["verdict"] != VERDICTS[line["case"]]
            for line in first
        ):
            raise SystemExit("Unexpected verdicts")
        print(f"{len(first)} controls matched twice. Originals and previous outputs unchanged.")


if __name__ == "__main__":
    main()
