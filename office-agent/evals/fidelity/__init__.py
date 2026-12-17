"""Real Office edits. Verify every selected original before starting any agent."""

from __future__ import annotations

import hashlib
import tempfile
import tomllib
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from ..tasks import Task, parse_expect, select_names

MANIFEST = Path(__file__).with_name("tasks.toml")
CACHE = MANIFEST.parents[1] / "runs" / ".fidelity-cache"

# The checkers also report unsolicited diagnostics (rendering, layout, etc.). Only the
# checks requested by the task measure edit correctness, independently of preservation.
_CHECKS = {
    "docx": {
        "pages",
        "headings",
        "toc",
        "tables",
        "images_min",
        "image_fit",
        "captions",
        "tracked",
        "charts_min",
        "chart_values",
        "header_has",
        "footer_has",
        "style_uses",
    },
    "pptx": {"pages", "pictures_min", "notes"},
    "xlsx": {
        "sheets",
        "cells",
        "formulas",
        "constants",
        "number_formats",
        "bold",
        "used_range",
        "formulas_min",
        "figures",
        "input_probe",
        "probe",
        "charts",
        "validations",
    },
}
_REPORT_KEYS = {
    "absent": "facts",
    "images_min": "images",
    "image_fit": "images",
    "charts_min": "charts",
    "chart_values": "charts",
    "header_has": "template",
    "footer_has": "template",
    "style_uses": "template",
    "pictures_min": "pictures",
}


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[0-9]+-[a-z0-9][a-z0-9-]*$")
    kind: Literal["docx", "xlsx", "pptx"]
    split: Literal["dev", "held"]
    url: HttpUrl
    licence: str = Field(pattern=r"\S")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    size: int = Field(strict=True, gt=0)
    prompt: str = Field(pattern=r"\S")
    may_change: list[str]
    checks: dict[str, object] = Field(min_length=1)

    def task(self) -> Task:
        filename = f"input.{self.kind}"
        directory = CACHE / self.sha256
        invalid = self.checks.keys() - _CHECKS[self.kind] - {"facts", "absent"}
        if invalid or not all(self.checks.values()):
            raise ValueError(f"{self.name}: unknown or empty checks: {invalid or self.checks}")
        raw = {
            **self.checks,
            "original": filename,
            "unchanged": {"may_change": self.may_change},
        }
        expect = parse_expect(raw, MANIFEST, self.kind)
        keys = {_REPORT_KEYS.get(key, key) for key in self.checks}
        if self.kind == "xlsx":
            from openpyxl.worksheet.cell_range import CellRange

            if any(not CellRange(item).title for item in self.may_change):
                raise ValueError(f"{self.name}: qualify each may_change range with a sheet")
            keys.add("recalc")
        return Task(
            name=self.name,
            directory=directory,
            brief=self.prompt,
            inputs=[directory / "inputs" / filename],
            expect=expect,
            kind=self.kind,
            edit_checks=tuple(sorted(keys)),
        )

    def verify(self, path: Path) -> None:
        if path.stat().st_size != self.size:
            raise ValueError(f"{self.name}: size mismatch, expected {self.size} bytes")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != self.sha256:
                raise ValueError(f"{self.name}: sha256 mismatch, expected {self.sha256}")

    def fetch(self, path: Path) -> None:
        if path.exists():
            self.verify(path)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            partial = Path(temp) / path.name
            with httpx.stream("GET", str(self.url), follow_redirects=True, timeout=30) as response:
                response.raise_for_status()
                with partial.open("wb") as stream:
                    for chunk in response.iter_bytes():
                        stream.write(chunk)
                        if stream.tell() > self.size:
                            raise ValueError(f"{self.name}: download exceeds {self.size} bytes")
            self.verify(partial)
            partial.replace(path)


def load_manifest(path: Path) -> list[Source]:
    with path.open("rb") as stream:
        rows = tomllib.load(stream).get("task", [])
    sources = [Source.model_validate(row) for row in rows]
    if len({s.name for s in sources}) != len(sources):
        raise ValueError(f"{path}: task names must be unique across splits")
    return sources


def discover(split: str, selector: str, kind: str | None) -> list[Task]:
    sources = load_manifest(MANIFEST)
    selected = {s.name: s for s in sources if s.split == split and (kind is None or kind == s.kind)}
    names = select_names(list(selected), selector)
    if not names:
        raise ValueError(f"{MANIFEST}: no matching fidelity tasks in {split}")
    tasks = [selected[name].task() for name in names]
    for task in tasks:
        selected[task.name].fetch(task.inputs[0])
    return tasks
