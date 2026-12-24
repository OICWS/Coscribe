"""Open what the edit tools write in the real Word, Excel and PowerPoint, on Windows.

Microsoft's schema check in CI (`tests/test_openxml_schema.py`) says whether a file follows the
format. Only the program itself says whether it opens the file without repairing it. Two steps,
run from `office-agent/`:

    python scripts/office_open_check.py make DIR   # about 60 files, on any machine
    python scripts/office_open_check.py open DIR   # Windows with Office; writes DIR/result.json

DIR is best inside the repository's `.cache`. Each file is opened from there, read-only, and
nothing else is opened. `open` starts only when no Office program runs, and stops as soon as one
stays open after a file: it never ends one, since the user may have opened a file of their own in
it. Close the program and start `open` again; it goes on with the next file. One broken file of
each kind goes along: a run in which Office does not refuse or repair those three proves nothing,
and fails. A file that is missing or changed since `make` stops the run before it starts.
"""

from __future__ import annotations

import argparse
import hashlib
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
$found.stage = 'opening'
$doc = $app.Documents.Open($env:CHECK_FILE, $false, $true, $false)
$found.stage = 'opened'
$found.title = $doc.ActiveWindow.Caption
$found.count = $doc.ComputeStatistics(2)
$doc.ExportAsFixedFormat("$env:CHECK_OUT.pdf", 17, $false, 0, 3, 1, 1)
$doc.Close(0)
""",
    "xlsx": """
$app = New-Object -ComObject Excel.Application
$app.Visible = $true; $app.DisplayAlerts = $false; $app.AutomationSecurity = 3
$found.stage = 'opening'
$doc = $app.Workbooks.Open($env:CHECK_FILE, 0, $true)
$found.stage = 'opened'
$found.title = $doc.Windows.Item(1).Caption
$found.count = $doc.Sheets.Count
$doc.ExportAsFixedFormat(0, "$env:CHECK_OUT.pdf", 0, $true, $false, 1, 1)
$doc.Close($false)
""",
    "pptx": """
$app = New-Object -ComObject PowerPoint.Application
$app.DisplayAlerts = 1; $app.AutomationSecurity = 3
$found.stage = 'opening'
$doc = $app.Presentations.Open($env:CHECK_FILE, -1, 0, -1)
$found.stage = 'opened'
$found.title = $doc.Windows.Item(1).Caption
$found.count = $doc.Slides.Count
$doc.Slides.Item(1).Export("$env:CHECK_OUT.png", "PNG")
$doc.Close()
""",
}
_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$found = @{{ title = ''; count = 0; error = ''; stage = 'starting' }}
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
            listed = {name: _listed(folder / name, edit) for name, (edit, _) in rows.items()}
            broken = f"{kind}-broken.{kind}"
            listed[broken] = _listed(folder / broken, "broken on purpose")
            (folder / f"{kind}.json").write_text(json.dumps(listed, indent=1), encoding="utf-8")
            print(f"{kind}: {len(rows)} files and a broken one")


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def _listed(path: Path, edit: str) -> dict[str, str]:
    return {"edit": edit, "sha256": _hash(path)}


def _broken(kind: str, source: Path, target: Path) -> None:
    part, old, new = BREAKS[kind]
    with ZipFile(source) as package, ZipFile(target, "w") as out:
        for name in package.namelist():
            data = package.read(name)
            if name == part:
                assert old in data
                data = data.replace(old, new, 1)
            out.writestr(name, data)


def _running() -> list[str]:
    """The Office programs that run now."""
    listing = subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, check=True
    )
    found = {line.split(",")[0].strip('"').upper() for line in listing.stdout.splitlines()}
    return [name for name in PROCESSES.values() if f"{name}.EXE" in found]


def _wait_until_closed() -> None:
    """Office takes a moment to exit."""
    for _ in range(15):
        if not (left := _running()):
            return
        time.sleep(1)
    raise SystemExit(f"Still open: {', '.join(left)}. Close it, then start `open` again.")


def is_repaired(title: str, name: str) -> bool:
    return bool(REPAIRED.search(title.replace(name, "")))


def _open_one(path: Path, scratch: Path) -> dict[str, Any]:
    kind = path.suffix[1:]
    out = scratch / path.stem
    env = {**os.environ, "CHECK_FILE": str(path), "CHECK_OUT": str(out)}
    env.update(TEMP=str(scratch), TMP=str(scratch))
    code = _SCRIPT.format(body=_OPEN[kind], open=COLLECTIONS[kind])
    exports = (out.with_suffix(".pdf"), out.with_suffix(".png"))
    for old in exports:
        old.unlink(missing_ok=True)
    failed = {"title": "", "count": 0, "stage": ""}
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
        if run.returncode:
            found = {**failed, "error": f"the script ended with {run.returncode}"}
    except subprocess.TimeoutExpired:
        found = {**failed, "error": f"no answer in {SECONDS} seconds"}
    except (IndexError, ValueError):
        found = {**failed, "error": run.stderr.strip()[-500:] or "no result"}
    exported = any(p.is_file() and p.stat().st_size for p in exports)
    return {**found, "repaired": is_repaired(found["title"], path.name), "exported": exported}


def _problem(found: dict[str, Any]) -> str:
    if found["error"]:
        return str(found["error"])
    if found["repaired"]:
        return f"opened after a repair: {found['title']}"
    if not found["count"]:
        return "it has no page, sheet or slide"
    return "" if found["exported"] else "its first page was not exported"


def _as_it_should_be(row: dict[str, Any]) -> bool:
    if "-broken." not in row["file"]:
        return not row["problem"]
    # The program itself has to notice: a script that fails in another way proves nothing.
    return bool(row["repaired"] or (row["error"] and row["stage"] == "opening"))


def _files(folder: Path) -> dict[str, dict[str, str]]:
    """What `make` wrote, each file still as it was."""
    files: dict[str, dict[str, str]] = {}
    for kind in PROCESSES:
        listed = json.loads((folder / f"{kind}.json").read_text(encoding="utf-8"))
        if f"{kind}-broken.{kind}" not in listed or len(listed) < 2:
            raise SystemExit(f"{kind}.json does not list edits and a broken file; run `make` again")
        files.update(listed)
    changed = [name for name, item in files.items() if _hash(folder / name) != item["sha256"]]
    if changed or not all(item["sha256"] for item in files.values()):
        raise SystemExit(f"Missing or changed since `make`: {', '.join(changed)}")
    return files


def open_all(folder: Path) -> int:
    if sys.platform != "win32":
        raise SystemExit("`open` needs Windows with Microsoft Office")
    if running := _running():
        raise SystemExit(f"Close these first: {', '.join(running)}")
    folder = folder.resolve()
    scratch = folder / "exported"
    scratch.mkdir(exist_ok=True)
    files = _files(folder)
    result = folder / "result.json"
    rows = json.loads(result.read_text(encoding="utf-8")) if result.exists() else []
    kept = {(name, item["sha256"]) for name, item in files.items()}
    rows = [row for row in rows if (row["file"], row.get("sha256")) in kept]
    done = {row["file"] for row in rows}
    for name, item in files.items():
        if name in done:
            continue
        found = _open_one(folder / name, scratch)
        problem = _problem(found)
        rows.append({"file": name, **item, "problem": problem, **found})
        print(
            f"{name:20} {'ok' if not problem else 'PROBLEM'}  {item['edit']}  {problem}", flush=True
        )
        # Written after each file, so a run that is cut off still says what it saw.
        text = json.dumps(rows, indent=1, ensure_ascii=False)
        result.write_text(text, encoding="utf-8")
        _wait_until_closed()
    wrong = sum(not _as_it_should_be(row) for row in rows)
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
