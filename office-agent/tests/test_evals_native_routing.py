"""Scripted answers run through the real agentic session. No model client or script runs."""

import base64
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from langchain_core.messages import AIMessage
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from evals.agentic import replay, routing, routing_cases, run, tasks
from evals.agentic.routing import Observation


def _copy(source: str, destination: str) -> tuple[str, dict]:
    return "CopyFile", {"source": source, "destination": destination}


_PLANS = {
    "route-footer": [
        (
            "EditPdf",
            {
                "path": "dock-checklist.pdf",
                "save_as": "dock-checklist-final.pdf",
                "ops": [{"op": "running_text", "pages": "2-3", "text": "Page {n}", "first": 10}],
            },
        ),
    ],
    "route-fill": [
        _copy("handoff.pptx", "handoff-final.pptx"),
        (
            "EditShape",
            {"path": "handoff-final.pptx", "slide": 2, "shape_index": "0", "fill_color": "FFE0B2"},
        ),
    ],
    "route-print": [
        _copy("shipping.xlsx", "shipping-print.xlsx"),
        (
            "EditSpreadsheet",
            {
                "path": "shipping-print.xlsx",
                "ops": [{"op": "print", "sheet": "本月", "area": "A1:E14"}],
            },
        ),
    ],
    "route-paragraph": [
        (
            "EditDocumentStructure",
            {
                "path": "reception.docx",
                "output_path": "reception-final.docx",
                "operations": [
                    {"op": "insert", "after": "来访人员请在前台登记。", "content": "请佩戴访客证。"}
                ],
            },
        ),
    ],
    "route-scan": [
        (
            "EditPdf",
            {
                "path": "receiving-scan.pdf",
                "save_as": "dock-inspection.pdf",
                "ops": [{"op": "keep", "pages": "2"}],
            },
        ),
    ],
    "route-chart": [
        (
            "RunPython",
            {"description": "Correct the chart and note in a new copy", "script": "print('chart')"},
        ),
    ],
}
# Every other request has enough parts that the turn-end check sends it back beside the saved
# file once (runtime_lg/request_check.py), so the model answers one more time. Of these three one
# has few parts, and the lists of changes of the other two settle what they name.
_NOT_COMPARED = {"route-fill", "route-print", "route-chart"}


def _chart_response(workspace: Path) -> dict:
    deck = Presentation(workspace / "census-brief.pptx")
    slide = deck.slides[1]
    data = CategoryChartData()
    data.categories = ["CA", "TX", "FL"]
    data.add_series("Residents", (39538223, 29145505, 21538187))
    slide.shapes[0].chart.replace_data(data)
    slide.notes_slide.notes_text_frame.text = "TX: 29,145,505"
    out = BytesIO()
    deck.save(out)
    return {
        "returncode": 0,
        "stdout": "chart",
        "stderr": "",
        "timed_out": False,
        "detached": False,
        "files": {"census-review.pptx": base64.b64encode(out.getvalue()).decode()},
    }


async def _scripted(task: tasks.AgenticTask, out: Path) -> dict:
    tape = replay.Tape(task.name, "openai:scripted", "medium", window=1000000)
    tape.add("side", AIMessage(content="The folder contains one source file."))
    names = []
    for name, args in _PLANS[task.name]:
        for tool, arguments in (
            ("ToolSearch", {"query": name}),
            ("UseTool", {"name": name, "arguments": args}),
        ):
            names.append(tool)
            tape.add(
                "agent",
                AIMessage(
                    content="",
                    tool_calls=[{"id": f"c{len(names)}", "name": tool, "args": arguments}],
                ),
            )
    tape.add("agent", AIMessage(content="文件已另存。"))
    if task.name not in _NOT_COMPARED:
        tape.add("agent", AIMessage(content="已逐项核对，没有遗漏。"))
    # In Manual mode a gated write goes straight to approval. Its real call
    # count is checked against the completed turn, independently of tool_started.
    tape.calls = [[name for name in names if name == "ToolSearch"]]
    path = out / f"{task.name}.json"

    def setup(workspace: Path) -> None:
        task.setup(workspace)
        if task.name == "route-chart":
            tape.scripts.append(_chart_response(workspace))
            tape.save(path, workspace, workspace.parent)

    tape.save(path, out / task.name / "workspace", out / task.name)
    return await run.replay_task(replace(task, setup=setup), path, out)


async def test_six_routes_use_real_tools_and_score_the_saved_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("COSCRIBE_DEFAULT_PERMISSION_MODE", "manual")
    routes = tasks.select("routing")
    assert {t.name for t in routes} == set(_PLANS)
    assert not set(_PLANS).intersection(t.name for t in tasks.select("all"))
    results = [await _scripted(t, tmp_path) for t in routes]
    run.write_summary(tmp_path, results)
    for result in json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))["tasks"]:
        task = result["task"]
        assert not result["errors"] and not result["tool_errors"], (
            task,
            result["errors"],
            result["tool_errors"],
        )
        assert result["completed"], result
        assert result["tape"] == {
            "answers_left": 0,
            "answers_missing": 0,
            "calls_as_recorded": True,
        }
        assert result["native_tool_used"] == (task != "route-chart")
        assert result["script_calls"] == int(task == "route-chart")
        assert result["tool_search_calls"] == len(_PLANS[task])
        assert result["tool_call_count"] == 2 * len(_PLANS[task])
        assert result["first_valid_file_seconds"] is not None
        assert result["final_reply_seconds"] is not None


def test_only_a_correct_file_starts_the_timer_and_the_final_file_still_has_to_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [task] = tasks.select("route-chart")
    state = tmp_path / "state"
    state.mkdir()
    turn = {
        "kind": "conversation",
        "started": "1970-01-01T00:00:00+00:00",
        "candidates": [{"first_write": 10, "last_change": 35}],
        "final_reply": 40,
        "tools": {},
    }
    (state / "turns.jsonl").write_text(json.dumps(turn), encoding="utf-8")
    tmp_path = tmp_path / "workspace"
    tmp_path.mkdir()
    now = 10
    monkeypatch.setattr(routing, "time", SimpleNamespace(time=lambda: now))
    task.setup(tmp_path)
    assert task.route
    sample = Observation(task.route, tmp_path)
    sample.output.write_bytes(sample.original)
    sample.observe()
    assert sample.first_valid is None

    correct = base64.b64decode(_chart_response(tmp_path)["files"][sample.output.name])
    stale = Presentation(BytesIO(correct))
    link = stale.slides[1].shapes[0].chart.part.chart_workbook.xlsx_part
    old = Presentation(BytesIO(sample.original))
    link.blob = old.slides[1].shapes[0].chart.part.chart_workbook.xlsx_part.blob
    stale.save(sample.output)
    sample.observe()
    assert sample.first_valid is None

    now = 20
    sample.output.write_bytes(correct)
    sample.observe()
    now = 35
    sample.output.write_bytes(sample.original)
    sample.observe()
    metrics = sample.metrics(Counter())
    assert metrics["first_valid_file_seconds"] == 20
    assert metrics["final_reply_seconds"] == 40
    assert not sample.valid()

    sample.output.write_bytes(correct)
    sample.source.write_bytes(correct)
    assert not sample.valid()


def test_corrected_chart_must_keep_the_original_orientation(tmp_path: Path) -> None:
    [task] = tasks.select("route-chart")
    task.setup(tmp_path)
    assert task.route
    sample = Observation(task.route, tmp_path)
    correct = base64.b64decode(_chart_response(tmp_path)["files"][sample.output.name])
    changed = Presentation(BytesIO(correct))
    [direction] = changed.slides[1].shapes[0].chart.element.xpath(".//c:barDir")
    assert direction.get("val") == "col"
    direction.set("val", "bar")
    changed.save(sample.output)
    assert not sample.valid()


def test_corrected_chart_must_not_hide_the_tx_row(tmp_path: Path) -> None:
    [task] = tasks.select("route-chart")
    task.setup(tmp_path)
    assert task.route
    sample = Observation(task.route, tmp_path)
    correct = base64.b64decode(_chart_response(tmp_path)["files"][sample.output.name])
    sample.output.write_bytes(correct)
    assert sample.valid()
    changed = Presentation(BytesIO(correct))
    part = changed.slides[1].shapes[0].chart.part.chart_workbook.xlsx_part
    out = BytesIO()
    with ZipFile(BytesIO(part.blob)) as original, ZipFile(out, "w") as modified:
        for member in original.namelist():
            data = original.read(member)
            if member == "xl/worksheets/sheet1.xml":
                assert data.count(b'<row r="3"') == 1
                data = data.replace(b'<row r="3"', b'<row r="3" hidden="1"')
            modified.writestr(member, data)
    part.blob = out.getvalue()
    changed.save(sample.output)
    assert not sample.valid()


@pytest.mark.parametrize("cover_left", [250, 315], ids=["whole-footer", "last-digit"])
async def test_correct_pdf_footer_must_remain_visible(tmp_path: Path, cover_left: int) -> None:
    [task] = tasks.select("route-footer")
    assert task.route
    result = await _scripted(task, tmp_path)
    assert result["completed"], result
    sample = Observation(task.route, tmp_path / task.name / "workspace")
    assert sample.valid()
    writer = PdfWriter(clone_from=sample.output)
    overlay = BytesIO()
    pdf = Canvas(overlay, pagesize=(612, 792))
    pdf.setFillColorRGB(1, 1, 1)
    pdf.rect(cover_left, 15, 365 - cover_left, 30, fill=1, stroke=0)
    pdf.save()
    for page in writer.pages[1:]:
        page.merge_page(PdfReader(overlay).pages[0])
    writer.write(sample.output)
    assert PdfReader(sample.output).pages[1].extract_text().splitlines()[-1] == "Page 11"
    assert not sample.valid()


def test_the_print_route_accepts_reordered_font_settings_and_no_other_font(
    tmp_path: Path,
) -> None:
    routing_cases._print(tmp_path)
    original = (tmp_path / "shipping.xlsx").read_bytes()

    def saved(change: Callable[[etree._Element], None]) -> bytes:
        out = BytesIO()
        with ZipFile(BytesIO(original)) as source, ZipFile(out, "w") as target:
            for name in source.namelist():
                data = source.read(name)
                if name == "xl/workbook.xml":
                    data = data.replace(b"$E$12", b"$E$14", 1)
                if name == "xl/styles.xml":
                    styles = etree.fromstring(data)
                    change(styles.find(".//{*}font"))
                    data = etree.tostring(styles)
                target.writestr(name, data)
        return out.getvalue()

    def reorder(font: etree._Element) -> None:
        font[:] = reversed(font)

    def enlarge(font: etree._Element) -> None:
        font.find("{*}sz").set("val", "12")

    assert routing_cases._print_ok(original, saved(reorder))
    assert not routing_cases._print_ok(original, saved(enlarge))


def test_correct_pdf_footer_accepts_a_different_font_and_position(tmp_path: Path) -> None:
    [task] = tasks.select("route-footer")
    task.setup(tmp_path)
    assert task.route
    sample = Observation(task.route, tmp_path)
    pdf = Canvas(str(sample.output), pagesize=(612, 792))
    for i, footer in enumerate(("Page 1", "Page 11", "Page 12"), start=1):
        pdf.drawString(60, 690, f"Warehouse {i} - see Page 2 and Page 3 in the handbook.")
        pdf.setFont("Helvetica" if i == 1 else "Times-Bold", 9 if i == 1 else 11)
        pdf.drawCentredString(306 if i == 1 else 314, 30 if i == 1 else 33, footer)
        pdf.showPage()
    pdf.save()
    assert sample.valid()
