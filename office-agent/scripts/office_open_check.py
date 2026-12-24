"""Open what the edit tools write in the real Word, Excel and PowerPoint, on Windows.

Microsoft's schema check in CI (`tests/test_openxml_schema.py`) says whether a file follows the
format. Only the program itself says whether it opens the file without repairing it. Two steps,
run from `office-agent/`:

    python scripts/office_open_check.py make DIR   # about 60 files, on any machine
    python scripts/office_open_check.py open DIR   # Windows with Office; writes DIR/result.json

DIR is best inside the repository's `.cache`. Each file is opened from there, read-only, and
nothing else is opened. `open` starts only when no Office program runs, stops when one is opened
meanwhile, and ends only a program that it started itself. One broken file of each kind goes
along: a run that does not report those three proves nothing, and fails.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PER_KIND = 20
SECONDS = 120
PROCESSES = {"docx": "WINWORD", "xlsx": "EXCEL", "pptx": "POWERPNT"}
COLLECTIONS = {"docx": "Documents", "xlsx": "Workbooks", "pptx": "Presentations"}
# In a window's title, after the file's name. Other words there, "Read-Only" say, are harmless.
REPAIRED = re.compile("repaired|修复|修復", re.IGNORECASE)
# A part that breaks the file for the program, though the package itself is whole.
BREAKS = {
    "docx": ("word/document.xml", b"<w:body>", b"<w:body><w:tbl><w:tr/></w:tbl><w:p><w:p/></w:p>"),
    # Excel says nothing about a stray cell, but refuses merged areas that overlap.
    "xlsx": (
        "xl/worksheets/sheet1.xml",
        b"</sheetData>",
        b"</sheetData><mergeCells count='2'><mergeCell ref='A6:B7'/><mergeCell ref='B7:C8'/>"
        b"</mergeCells>",
    ),
    "pptx": ("ppt/slides/slide1.xml", b"<p:nvPr/>", b""),
}

# Each prints one JSON line. The programs mark a file they repaired in the window's title only.
_OPEN = {
    "docx": """
$app = New-Object -ComObject Word.Application
$app.Visible = $true; $app.DisplayAlerts = 0; $app.AutomationSecurity = 3
$doc = $app.Documents.Open($env:CHECK_FILE, $false, $true, $false)
$found.title = $doc.ActiveWindow.Caption
$found.count = $doc.ComputeStatistics(2)
$doc.ExportAsFixedFormat("$env:CHECK_OUT.pdf", 17, $false, 0, 3, 1, 1)
$doc.Close(0)
""",
    "xlsx": """
$app = New-Object -ComObject Excel.Application
$app.Visible = $true; $app.DisplayAlerts = $false; $app.AutomationSecurity = 3
$doc = $app.Workbooks.Open($env:CHECK_FILE, 0, $true)
$found.title = $doc.Windows.Item(1).Caption
$found.count = $doc.Sheets.Count
$doc.ExportAsFixedFormat(0, "$env:CHECK_OUT.pdf", 0, $true, $false, 1, 1)
$doc.Close($false)
""",
    "pptx": """
$app = New-Object -ComObject PowerPoint.Application
$app.DisplayAlerts = 1; $app.AutomationSecurity = 3
$doc = $app.Presentations.Open($env:CHECK_FILE, -1, 0, -1)
$found.title = $doc.Windows.Item(1).Caption
$found.count = $doc.Slides.Count
$doc.Slides.Item(1).Export("$env:CHECK_OUT.png", "PNG")
$doc.Close()
""",
}
_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$found = @{{ title = ''; count = 0; error = '' }}
$app = $null
try {{ {body} }} catch {{ $found.error = "$_" }}
finally {{ if ($app) {{ try {{ if (-not $app.{open}.Count) {{ $app.Quit() }} }} catch {{}} }} }}
$found | ConvertTo-Json -Compress
"""


def make(folder: Path) -> None:
    sys.path.insert(0, str(ROOT))
    from tests import test_openxml_schema as schema

    if folder.exists():
        raise SystemExit(f"{folder} exists already; give a new folder")
    folder.mkdir(parents=True)
    chosen = random.Random(47)
    with tempfile.TemporaryDirectory() as scratch:
        for kind, module in schema.FORMATS.items():
            work = Path(scratch) / kind
            clean = schema._clean(kind, work, module.EDITS)
            real = [
                schema._edited(kind, name, path, work, module.EDITS)
                for name, path in schema._real(kind)
            ]
            # Half from the clean file, where every edit works, half from one real file each.
            picked = chosen.sample(clean.written, min(PER_KIND // 2, len(clean.written)))
            others = [chosen.choice(sample.written) for sample in real if sample.written]
            picked += chosen.sample(others, min(PER_KIND - len(picked), len(others)))
            rows = {f"{kind}-{n:02}.{kind}": item for n, item in enumerate(picked, 1)}
            for name, (_, path) in rows.items():
                shutil.copyfile(path, folder / name)
            _broken(kind, clean.source, folder / f"{kind}-broken.{kind}")
            listed = {name: edit for name, (edit, _) in rows.items()}
            (folder / f"{kind}.json").write_text(json.dumps(listed, indent=1), encoding="utf-8")
            print(f"{kind}: {len(rows)} files and a broken one")


def _broken(kind: str, source: Path, target: Path) -> None:
    part, old, new = BREAKS[kind]
    with ZipFile(source) as package, ZipFile(target, "w") as out:
        for name in package.namelist():
            data = package.read(name)
            if name == part:
                assert old in data
                data = data.replace(old, new, 1)
            out.writestr(name, data)


def _running() -> dict[int, tuple[str, bool]]:
    """The Office programs by process number, and whether a script started them."""
    names = " or ".join(f"Name='{name}.EXE'" for name in PROCESSES.values())
    by_script = "$_.CommandLine -match '(?i)[-/](automation|embedding)'"
    row = f'"$($_.ProcessId)|$($_.Name)|$({by_script})"'
    code = f'Get-CimInstance Win32_Process -Filter "{names}" | ForEach-Object {{ {row} }}'
    run = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", code],
        capture_output=True,
        text=True,
        check=True,
    )
    rows = [line.strip().split("|") for line in run.stdout.splitlines() if line.strip()]
    return {int(number): (name, ours == "True") for number, name, ours in rows}


def _wait_until_closed() -> None:
    """Office takes a moment to exit. One that stays is ended if a script started it; one that
    the user opened stops the run."""
    for _ in range(10):
        if not _running():
            return
        time.sleep(1)
    for number, (_, ours) in _running().items():
        if ours:
            subprocess.run(["taskkill", "/F", "/PID", str(number)], capture_output=True)
    time.sleep(2)
    if left := _running():
        raise SystemExit(f"Close this, then start again: {sorted({n for n, _ in left.values()})}")


def is_repaired(title: str, name: str) -> bool:
    return bool(REPAIRED.search(title.replace(name, "")))


def _open_one(path: Path, scratch: Path) -> dict[str, Any]:
    kind = path.suffix[1:]
    out = scratch / path.stem
    env = {**os.environ, "CHECK_FILE": str(path), "CHECK_OUT": str(out)}
    env.update(TEMP=str(scratch), TMP=str(scratch))
    code = _SCRIPT.format(body=_OPEN[kind], open=COLLECTIONS[kind])
    try:
        run = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", code],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=SECONDS,
            env=env,
        )
        found = json.loads(run.stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        found = {"title": "", "count": 0, "error": f"no answer in {SECONDS} seconds"}
    except (IndexError, ValueError):
        found = {"title": "", "count": 0, "error": run.stderr.strip()[-500:] or "no result"}
    exported = [p for p in (out.with_suffix(".pdf"), out.with_suffix(".png")) if p.is_file()]
    return {**found, "repaired": is_repaired(found["title"], path.name), "exported": bool(exported)}


def _problem(found: dict[str, Any]) -> str:
    if found["error"]:
        return str(found["error"])
    if found["repaired"]:
        return f"opened after a repair: {found['title']}"
    if not found["count"]:
        return "it has no page, sheet or slide"
    return "" if found["exported"] else "its first page was not exported"


def open_all(folder: Path) -> int:
    if sys.platform != "win32":
        raise SystemExit("`open` needs Windows with Microsoft Office")
    if running := _running():
        raise SystemExit(f"Close these first: {sorted({name for name, _ in running.values()})}")
    folder = folder.resolve()
    scratch = folder / "exported"
    scratch.mkdir(exist_ok=True)
    edits: dict[str, str] = {}
    for kind in PROCESSES:
        edits.update(json.loads((folder / f"{kind}.json").read_text(encoding="utf-8")))
        edits[f"{kind}-broken.{kind}"] = "broken on purpose"
    rows, wrong = [], 0
    for name, edit in edits.items():
        found = _open_one(folder / name, scratch)
        _wait_until_closed()
        problem = _problem(found)
        broken = "-broken." in name
        wrong += bool(problem) != broken
        rows.append({"file": name, "edit": edit, "problem": problem, **found})
        print(f"{name:20} {'ok' if not problem else 'PROBLEM'}  {edit}  {problem}", flush=True)
        # Written after each file, so a run that is cut off still says what it saw.
        text = json.dumps(rows, indent=1, ensure_ascii=False)
        (folder / "result.json").write_text(text, encoding="utf-8")
    print(f"{len(rows)} files, {wrong} not as they should be")
    return 1 if wrong else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("step", choices=("make", "open"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.step == "open":
        return open_all(args.folder)
    make(args.folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
