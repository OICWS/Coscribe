"""Microsoft's schema check on what the edit tools write (`tests/test_openxml_schema.py`).

`word.py`, `excel.py` and `powerpoint.py` hold the edits: the tool calls, and the clean file they
run on. Here is what they share: running the calls and asking the validator in
`scripts/openxml_check` what is wrong with a file.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import pytest

from coscribe.runtime_lg.agent import tool_name

# The built validator (see `scripts/openxml_check/README.md`). CI's Linux runs set it.
VALIDATOR = "COSCRIBE_OPENXML_CHECK"

Call = tuple[str, dict[str, Any]]


@dataclass(frozen=True)
class Edit:
    """One edit. `calls` gives its tool calls one by one, each after the one before has run, and
    none when the file has nothing to do the edit on."""

    name: str
    calls: Callable[[Path], Iterator[Call]]


@dataclass(frozen=True)
class Fault:
    """What the schema check says, without the numbers that differ from file to file."""

    part: str
    id: str
    node: str
    text: str


def tools_of(root: Path) -> dict[str, Callable[..., Any]]:
    from coscribe.tools.office.docx import DocxToolkit, build_docx_tools
    from coscribe.tools.office.pptx.engine.tool import build_engine_tools
    from coscribe.tools.office.xlsx import build_spreadsheet_tools
    from coscribe.tools.presentations import build_presentation_tools

    built = [
        *build_docx_tools(DocxToolkit(root)),
        *build_spreadsheet_tools(root),
        *build_presentation_tools(root, custom_templates_dir=root / "templates"),
        *build_engine_tools(root),
    ]
    return {tool_name(tool): tool for tool in built}


@dataclass(frozen=True)
class Known:
    """A line of `fixtures/openxml_known_faults.json`. `part` and `node` may hold `*`."""

    kind: str
    part: str
    id: str
    node: str
    why: str

    def covers(self, fault: Fault) -> bool:
        return (
            fault.id == self.id
            and fnmatchcase(fault.part, self.part)
            and fnmatchcase(fault.node, self.node)
        )


def _fault(raw: dict[str, str]) -> Fault:
    return Fault(
        part=re.sub(r"\d+", "", raw["part"]),
        id=raw["id"],
        node=re.sub(r"\[\d+\]", "", raw["node"]),
        text=raw["text"],
    )


def validate(paths: Sequence[Path]) -> list[Counter[Fault]]:
    """The faults of each file. Skips where the validator isn't built."""
    built, dotnet = os.environ.get(VALIDATOR), shutil.which("dotnet")
    if not built or not dotnet:
        pytest.skip(f"needs .NET and {VALIDATOR}, see scripts/openxml_check/README.md")
    run = subprocess.run(
        [dotnet, built],
        input="".join(f"{path}\n" for path in paths),
        capture_output=True,
        encoding="utf-8",
        timeout=300,
        check=True,
    )
    rows = [json.loads(line) for line in run.stdout.splitlines()]
    assert [row["path"] for row in rows] == [str(path) for path in paths]
    return [Counter(map(_fault, row["faults"])) for row in rows]
