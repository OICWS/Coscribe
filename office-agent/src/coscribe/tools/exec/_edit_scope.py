"""Bind typed script edits to the pre-image. Scope alone cannot prove the intended value."""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO
from typing import Any, Literal
from zipfile import ZipFile

import coscribe_docx
import coscribe_xlsx
from coscribe_pptx import verification
from pydantic import BaseModel, TypeAdapter


class _Target(BaseModel, extra="forbid", strict=True, frozen=True, allow_inf_nan=False):
    pass


class ExcelValue(_Target, frozen=True):
    sheet: str
    cell: str
    field: Literal["value"]
    expected: str | int | float | bool | None


class SlideText(_Target, frozen=True):
    slide_id: int
    shape_id: int
    field: Literal["text"]
    expected: str


class WordText(_Target, frozen=True):
    paragraph_id: str | None = None
    anchor: str | None = None
    field: Literal["text"]
    expected: str


Target = ExcelValue | SlideText | WordText
targets = TypeAdapter(list[Target])
Report = dict[str, list[str]]
Compare = Callable[[bytes], Report]


def _excel(original: bytes, edits: list[Target]) -> Compare:
    scope = coscribe_xlsx.Scope(coscribe_xlsx.snapshot(original))
    expected = {}
    for edit in edits:
        if not isinstance(edit, ExcelValue) or not scope.request_cell(
            edit.sheet, edit.cell, edit.field
        ):
            raise ValueError("Specify an existing Excel cell.")
        key = edit.sheet, "cell", edit.cell.upper()
        value = edit.expected
        kind = "b" if isinstance(value, bool) else "s" if isinstance(value, str) else "n"
        expected[key] = (kind, value) if value is not None else None
    if len(expected) != len(edits):
        raise ValueError("Specify each cell once.")

    def compare(data: bytes) -> Report:
        saved = coscribe_xlsx.snapshot(data)
        changes = scope.differences(saved)
        gaps = [f"{coscribe_xlsx.describe(k)}: {v}" for k, v in changes.unverified.items()]
        gaps.extend(changes.new_errors)
        gaps.extend(
            f"Expected value missing at {coscribe_xlsx.describe(key)}"
            for key, value in expected.items()
            if saved.get(key) != value or scope.before.get(key) == saved.get(key)
        )
        incidental = [key for key in changes.outside if scope.incidental(key, saved)]
        report = {
            "requested": changes.requested,
            "allowed_consequences": changes.allowed_consequences,
            "collateral": [
                coscribe_xlsx.describe(key) for key in changes.outside if key not in incidental
            ],
            "unverified": sorted(gaps),
        }
        if incidental:
            report["not_kept"] = [coscribe_xlsx.describe(key) for key in incidental]
        return report

    return compare


def _text_report(
    changes: verification.Comparison | coscribe_docx.Comparison, matches: bool
) -> Report:
    gaps = changes.unverified + [f"Unchanged {name}" for name in changes.unchanged]
    if not matches:
        gaps.append("Expected text missing.")
    leftover = [key for key in changes.collateral if coscribe_docx.unlinked(key)]
    report = {
        "requested": changes.requested,
        "allowed_consequences": changes.allowed,
        "collateral": [key for key in changes.collateral if key not in leftover],
        "unverified": gaps,
    }
    if leftover:
        report["not_kept"] = leftover
    return report


def _slides(original: bytes, edits: list[Target]) -> Compare:
    from pptx import Presentation

    bound = []
    expected = {}
    for edit in edits:
        if not isinstance(edit, SlideText):
            raise ValueError("Specify PowerPoint slide and shape IDs.")
        bound.append(verification.Target(edit.slide_id, edit.shape_id, edit.field))
        expected[edit.slide_id, edit.shape_id] = edit.expected
    if len(expected) != len(edits) or verification.compare(original, original, bound).unverified:
        raise ValueError("Missing or ambiguous PowerPoint target.")

    def shape_text(data: bytes) -> dict[tuple[int, int], str]:
        deck = Presentation(BytesIO(data))
        return {
            (slide.slide_id, shape.shape_id): shape.text
            for slide in deck.slides
            for shape in slide.shapes
            if (slide.slide_id, shape.shape_id) in expected and shape.has_text_frame
        }

    before = shape_text(original)
    if before.keys() != expected.keys():
        raise ValueError("Specify a shape with a text frame.")

    def compare(data: bytes) -> Report:
        changes = verification.compare(original, data, bound)
        # The PPTX field includes the entire text body. Formatting alone cannot satisfy a
        # required text edit.
        changed = all(before[key] != text for key, text in expected.items())
        return _text_report(changes, changed and shape_text(data) == expected)

    return compare


def _paragraphs(data: bytes) -> list[Any]:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    doc = Document(BytesIO(data))
    return [Paragraph(p, doc) for p in doc.element.iter(qn("w:p"))]


def _word(original: bytes, edits: list[Target]) -> Compare:
    from docx.oxml.ns import qn

    paragraphs = _paragraphs(original)
    bound = []
    expected = {}
    for edit in edits:
        if not isinstance(edit, WordText):
            raise ValueError("Specify a Word paragraph ID or exact original text.")
        bound.append(coscribe_docx.Target(edit.paragraph_id, edit.anchor))
        matches = [
            i
            for i, p in enumerate(paragraphs)
            if (
                p.text == edit.anchor
                if edit.anchor is not None
                else p._p.get(qn("w14:paraId")) == edit.paragraph_id
            )
        ]
        if len(matches) != 1 or matches[0] in expected:
            raise ValueError("Missing or ambiguous paragraph.")
        expected[matches[0]] = edit.expected
    if coscribe_docx.compare(original, original, bound).unverified:
        raise ValueError("Unverified Word paragraph target.")

    def compare(data: bytes) -> Report:
        changes = coscribe_docx.compare(original, data, bound)
        saved = _paragraphs(data)
        return _text_report(
            changes, all(i < len(saved) and saved[i].text == text for i, text in expected.items())
        )

    return compare


def _unique(data: bytes) -> None:
    with ZipFile(BytesIO(data)) as package:
        if len(package.infolist()) != len(package.NameToInfo):
            raise ValueError("Ambiguous Office package.")


def bind(extension: str, original: bytes, edits: list[Target]) -> Compare:
    _unique(original)
    compare = {".xlsx": _excel, ".pptx": _slides, ".docx": _word}[extension](original, edits)

    def verify(data: bytes) -> Report:
        _unique(data)
        return compare(data)

    return verify
