"""What the edit tools write follows the schema of Word, Excel and PowerPoint files, as Microsoft's
Open XML SDK checks it. `CheckDocument` can pass a file that Word calls unreadable (#1890).

Each edit in `tests/openxml/` runs on a clean file and on the real ones of the fidelity evaluation
(`evals/fidelity/tasks.toml`), and its result is compared with the file it started from: a fault
the file already had doesn't count. The known ones are in `fixtures/openxml_known_faults.json`,
each with its reason; one that is gone has to leave the list, and the list has a budget.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import shutil
import wave
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from zipfile import ZipFile

import pytest
from PIL import Image

from coscribe.runtime import get_tool_metadata
from coscribe.tools import doc_body, docx_from_doc
from coscribe.tools.office.xlsx.blocks import CHART_KINDS, CONDITIONAL_RULES, OPS
from evals.fidelity import CACHE, MANIFEST, load_manifest

from .openxml import Call, Edit, Fault, Known, excel, powerpoint, tools_of, validate, word
from .test_deck_engine_tool import EVERYTHING
from .test_doc_export import DOC
from .test_pptx_video import _mp4

KNOWN = Path(__file__).parent / "fixtures" / "openxml_known_faults.json"
BUDGET = Path(__file__).parents[1] / "quality" / "budgets.json"
FORMATS: dict[str, ModuleType] = {"docx": word, "xlsx": excel, "pptx": powerpoint}

# Tools with nothing to check here, and why.
LEFT_OUT = {"InsertWordDesign": "Word itself writes the design; without Word it writes nothing"}

CHART_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
<text id="title" x="64" y="90" font-size="40">Tons</text>
<desc id="notes">Say thanks</desc>
<g id="chart" data-pptx-replace-with="chart"><metadata type="application/json">
{"x": 64, "y": 160, "width": 560, "height": 480, "type": "TYPE", "categories": ["North", "South"],
 "series": [{"name": "Tons", "values": [12, 9]}], "data_labels": {"number_format": "0"}}
</metadata></g>
<g id="table" data-pptx-replace-with="table"><metadata type="application/json">
{"x": 680, "y": 180, "width": 536, "height": 260, "schema": "ppt-master.semantic-table.v2",
 "columns": ["Field", "Tons"], "rows": [["North", {"text": "12", "align": "r", "bold": true}]],
 "style": {"font_size": 18, "header_fill": "#0F172A", "header_text": "#FFFFFF"}}
</metadata></g>
<use data-icon="ship" x="600" y="600" width="48" height="48" stroke="#0E3A66"/>
</svg>"""


def _assets(folder: Path) -> None:
    folder.mkdir(parents=True)
    Image.new("RGB", (400, 200), "navy").save(folder / "picture.png")
    Image.new("RGB", (400, 400), "navy").save(folder / "photo.png")
    Image.new("RGBA", (40, 40), (0, 0, 0, 0)).save(folder / "icon.png")
    (folder / "data.csv").write_text("Field,Tons\nNorth,12\n", encoding="utf-8")
    (folder / "clip.mp4").write_bytes(_mp4(4, b"clip"))
    with wave.open(str(folder / "sound.wav"), "wb") as sound:
        sound.setparams((1, 2, 8000, 0, "NONE", ""))
        sound.writeframes(bytes(16000))
    (folder / "pages").mkdir()
    (folder / "pages" / "01.svg").write_text(EVERYTHING, encoding="utf-8")
    for number, kind in enumerate(("column", "bar", "line", "area", "pie", "doughnut"), 2):
        page = CHART_PAGE.replace("TYPE", kind)
        (folder / "pages" / f"{number:02}.svg").write_text(page, encoding="utf-8")


def _real(kind: str) -> Iterator[tuple[str, Path]]:
    for source in load_manifest(MANIFEST):
        if source.kind == kind:
            path = CACHE / source.sha256 / "inputs" / f"input.{kind}"
            source.fetch(path)
            yield source.name, path


def _written(folder: Path, before: dict[Path, bytes]) -> list[Path]:
    files = [path for kind in FORMATS for path in folder.rglob(f"*.{kind}")]
    return sorted(path for path in files if before.get(path) != path.read_bytes())


def _run(edit: Edit, folder: Path, name: str) -> tuple[list[Path], list[Call]]:
    """The Office files the edit wrote, and the calls it made."""
    before = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
    tools, made = tools_of(folder), []
    for tool, args in edit.calls(folder / name):
        tools[tool](**args)
        made.append((tool, args))
    return _written(folder, before), made


@dataclass
class _Sample:
    """One file with every edit made on it, each in a folder of its own."""

    name: str
    source: Path
    written: list[tuple[str, Path]]
    calls: list[Call]
    refused: list[str]


def _edited(kind: str, name: str, source: Path, work: Path, edits: list[Edit]) -> _Sample:
    module, sample = FORMATS[kind], _Sample(name, source, [], [], [])
    clean = name == "clean"
    for number, edit in enumerate(edits):
        folder = work / f"{name}-{number}"
        shutil.copytree(work / "assets", folder)
        shutil.copyfile(source, folder / module.NAME)
        try:
            written, calls = _run(edit, folder, module.NAME)
        # KeyError: a list goes into a document only when it has Word's list styles.
        except (ValueError, RuntimeError, KeyError) as exc:
            assert not clean, f"{edit.name}: {exc}"
            sample.refused.append(f"{edit.name}: {exc}")
            continue
        assert written or not clean, f"{edit.name} wrote nothing"
        sample.written.extend((f"{edit.name} on {name}", path) for path in written)
        sample.calls.extend(calls)
    return sample


def _clean(kind: str, work: Path, edits: list[Edit]) -> _Sample:
    _assets(work / "assets")
    FORMATS[kind].clean(work / "assets")
    source = work / f"clean.{kind}"
    shutil.move(work / "assets" / FORMATS[kind].NAME, source)
    return _edited(kind, "clean", source, work, edits)


def _known() -> list[Known]:
    return [Known(**row) for row in json.loads(KNOWN.read_text(encoding="utf-8"))]


def _writers(kind: str, root: Path) -> set[str]:
    return {
        name
        for name, tool in tools_of(root).items()
        if get_tool_metadata(tool).risk_category != "READ"
        and f".office.{kind}." in f"{inspect.unwrap(tool).__module__}."
    }


@pytest.mark.parametrize("kind", FORMATS)
def test_every_tool_that_writes_a_file_has_an_edit(kind: str, tmp_path: Path) -> None:
    calls = _clean(kind, tmp_path, FORMATS[kind].EDITS).calls

    writers = _writers(kind, tmp_path)
    assert writers and {tool for tool, _ in calls} == writers - LEFT_OUT.keys()
    if kind == "xlsx":
        ops = [op for tool, args in calls if tool == "EditSpreadsheet" for op in args["ops"]]
        assert {op["op"] for op in ops} == OPS.keys()
        assert {op["kind"] for op in ops if op["op"] == "chart"} == CHART_KINDS
        assert {op["rule"] for op in ops if op["op"] == "conditional"} == CONDITIONAL_RULES


@pytest.mark.parametrize("kind", FORMATS)
def test_what_the_tools_write_follows_the_schema(kind: str, tmp_path: Path) -> None:
    validate([])
    edits = FORMATS[kind].EDITS
    samples = [_clean(kind, tmp_path, [*edits, *getattr(FORMATS[kind], "SWEEPS", [])])]
    samples += [_edited(kind, name, path, tmp_path, edits) for name, path in _real(kind)]

    # A real file may lack what an edit needs, or hold what the tool refuses to touch.
    written = [(sample, *item) for sample in samples for item in sample.written]
    assert len(written) > 2 * sum(len(sample.refused) for sample in samples)
    faults = validate([sample.source for sample in samples] + [path for *_, path in written])
    before = {sample.name: faults[i] for i, sample in enumerate(samples)}
    assert not before["clean"], "the clean file has faults of its own"
    found: dict[Fault, list[str]] = defaultdict(list)
    for (sample, edit, _), after in zip(written, faults[len(samples) :], strict=True):
        for fault in after - before[sample.name]:
            found[fault].append(edit)

    known = [item for item in _known() if item.kind == kind]
    new = {
        fault: f"{len(edits)} edits, such as {edits[0]}"
        for fault, edits in found.items()
        if not any(item.covers(fault) for item in known)
    }
    assert new == {}, "the tools write what the schema doesn't allow"
    gone = [item for item in known if not any(item.covers(fault) for fault in found)]
    assert gone == [], "fixed: take them off the list, and lower the budget with it"


def test_the_list_of_known_faults_only_gets_shorter() -> None:
    limit = json.loads(BUDGET.read_text(encoding="utf-8"))["openxml_known_faults"]
    assert len(_known()) == limit, "lower the budget with the list"


def test_an_excel_input_copy_preserves_worksheet_and_chart_schema(tmp_path: Path) -> None:
    source = tmp_path / excel.NAME
    excel.sales_book(source)
    original = source.read_bytes()
    copy = excel.input_copy(source)
    local = asyncio.run(excel.local_input_copy(source))
    assert source.read_bytes() == original != copy.read_bytes()
    assert copy.read_bytes() == local.read_bytes()
    assert not any(validate([source, copy, local]))


def test_a_word_copy_preserves_the_schema_of_the_body_and_table(tmp_path: Path) -> None:
    assets = tmp_path / "assets"
    _assets(assets)
    word.clean(assets)
    source = assets / word.NAME
    original = source.read_bytes()
    copy = word.paragraph_copy(source)
    local = asyncio.run(word.local_paragraph_copy(source))

    assert source.read_bytes() == original
    assert copy.read_bytes() != original
    assert local.read_bytes() == copy.read_bytes()
    assert not any(validate([source, copy, local]))


def test_app_and_stdio_fill_identical_word_forms(tmp_path: Path) -> None:
    source = tmp_path / "registration.docx"
    word.registration_form(source)
    original = source.read_bytes()
    app, local = asyncio.run(word.form_copies(source))
    assert source.read_bytes() == original != app.read_bytes()
    assert local.read_bytes() == app.read_bytes()
    assert not any(validate([source, app, local]))


def test_a_doc_exported_to_word_follows_the_schema(tmp_path: Path) -> None:
    path = tmp_path / "doc.docx"
    path.write_bytes(docx_from_doc(doc_body(DOC)))

    (faults,) = validate([path])

    assert [f for f in faults if not any(item.covers(f) for item in _known())] == []


def _broken(source: Path, part: str, old: str, new: str) -> Path:
    target = source.with_name(f"broken{source.suffix}")
    with ZipFile(source) as package, ZipFile(target, "w") as out:
        for name in package.namelist():
            text = package.read(name)
            if name == part:
                assert old.encode() in text
                text = text.replace(old.encode(), new.encode(), 1)
            out.writestr(name, text)
    return target


@pytest.mark.parametrize(
    ("kind", "part", "old", "new", "fault"),
    [
        # Word's "unreadable content" of #1890: a part declared twice.
        (
            "docx",
            "[Content_Types].xml",
            "</Types>",
            '<Override PartName="/word/document.xml" ContentType="application/xml"/></Types>',
            "open",
        ),
        ("docx", "word/document.xml", "<w:body>", "<w:body><w:b/>", "Sch_"),
        ("xlsx", "xl/worksheets/sheet1.xml", "<sheetData>", "<mergeCells/><sheetData>", "Sch_"),
        ("pptx", "ppt/slides/slide1.xml", "<p:nvPr/>", "", "Sch_"),
    ],
)
def test_a_deliberate_break_is_caught(
    kind: str, part: str, old: str, new: str, fault: str, tmp_path: Path
) -> None:
    _assets(tmp_path / "assets")
    FORMATS[kind].clean(tmp_path / "assets")

    (faults,) = validate([_broken(tmp_path / "assets" / FORMATS[kind].NAME, part, old, new)])

    assert any(found.id.startswith(fault) for found in faults)
