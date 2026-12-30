"""The parts of the public-benchmark runner that need no model, no LibreOffice and no download:
how tasks are read, which files count as the agent's answer, and how a verifier's report becomes
a score."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from evals import external


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        ({"status": "ok", "dim1_pass": False, "total_score": 40, "max_score": 50}, 0.0),
        ({"status": "ok", "dim1_pass": True, "total_score": -5, "max_score": 50}, 0.0),
        ({"status": "ok", "dim1_pass": True, "total_score": 42, "max_score": 56}, 0.75),
        ({"status": "ok", "dim1_pass": True, "total_score": 3}, None),
        ({"status": "error", "total_score": True, "max_score": 10}, None),
        ({"status": "ok", "dim1_pass": True, "total_score": 3, "max_score": 0}, None),
    ],
)
def test_an_officeval_report_scores_as_the_benchmark_counts_it(report, expected):
    assert external.officeval_fraction(report) == expected


def test_only_office_files_the_agent_made_or_changed_count(tmp_path: Path):
    kept = tmp_path / "input.xlsx"
    kept.write_bytes(b"original")
    edited = tmp_path / "report.docx"
    edited.write_bytes(b"before")
    originals = {
        "input.xlsx": hashlib.sha256(b"original").hexdigest(),
        "report.docx": hashlib.sha256(b"before").hexdigest(),
    }
    edited.write_bytes(b"after")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "new.pptx").write_bytes(b"deck")
    (tmp_path / "~$report.docx").write_bytes(b"lock")
    (tmp_path / "notes.txt").write_text("not office")

    found = external.changed_files(tmp_path, originals, external.OFFICE_SUFFIXES)

    assert [p.relative_to(tmp_path).as_posix() for p in found] == ["out/new.pptx", "report.docx"]


def test_officeval_tasks_read_the_instruction_and_the_inputs(tmp_path: Path):
    (tmp_path / "tasks").mkdir()
    spec = {
        "id": "officeval_003",
        "instruction": "Add a total row.",
        "origin_files": [{"dest": "sales.xlsx"}],
    }
    (tmp_path / "tasks" / "officeval_003.json").write_text(json.dumps(spec), "utf-8")
    folder = tmp_path / "task_files" / "officeval_003"
    folder.mkdir(parents=True)
    (folder / "sales.xlsx").write_bytes(b"x")

    [task] = external.officeval_tasks(tmp_path, tmp_path, ["003"], "python")

    assert task.name == "officeval_003"
    assert task.inputs == [folder / "sales.xlsx"]
    assert "Add a total row." in task.brief


def test_an_officeval_task_whose_files_are_missing_is_refused(tmp_path: Path):
    (tmp_path / "tasks").mkdir()
    spec = {"id": "officeval_004", "instruction": "x", "origin_files": [{"dest": "a.docx"}]}
    (tmp_path / "tasks" / "officeval_004.json").write_text(json.dumps(spec), "utf-8")

    with pytest.raises(FileNotFoundError, match="not downloaded"):
        external.officeval_tasks(tmp_path, tmp_path, ["004"], "python")


def test_a_verifier_that_defines_a_dataclass_grades(tmp_path: Path):
    # With string annotations, a dataclass looks its module up in sys.modules while it loads.
    (tmp_path / "verifiers").mkdir()
    (tmp_path / "verifiers" / "officeval_005_verifier.py").write_text(
        "from __future__ import annotations\n"
        "from dataclasses import dataclass\n"
        "@dataclass\n"
        "class Item:\n"
        "    score: int\n"
        "def evaluate(path):\n"
        "    return {'status': 'ok', 'dim1_pass': True, 'total_score': Item(3).score,"
        " 'max_score': 4}\n",
        "utf-8",
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "deck.pptx").write_bytes(b"deck")
    task_out = tmp_path / "out"
    task_out.mkdir()
    (task_out / "inputs.json").write_text("{}", "utf-8")
    grade = external._officeval_grader("officeval_005", tmp_path, sys.executable)

    report = grade(workspace, task_out)

    assert report["score_fraction"] == 0.75


def test_a_spreadsheet_task_names_the_sheet_of_its_answer(tmp_path: Path):
    entries = [
        {
            "id": 45738,
            "instruction": "Sum column B.",
            "spreadsheet_path": "spreadsheet/45738",
            "instruction_type": "Cell-Level Manipulation",
            "answer_position": "C2:C10",
            "answer_sheet": "Data",
        },
        {
            "id": "41-47",
            "instruction": "Fill D.",
            "spreadsheet_path": "spreadsheet/41-47",
            "instruction_type": "Sheet-Level Manipulation",
            "answer_position": "'Sheet1'!D1:D4",
            "answer_sheet": "Sheet1",
        },
    ]
    (tmp_path / "dataset.json").write_text(json.dumps(entries), "utf-8")

    first, second = external.spreadsheet_tasks(tmp_path, tmp_path, ["45738", "41-47"], "python")

    assert first.name == "sb-45738"
    assert first.inputs == [tmp_path / "spreadsheet/45738/1_45738_init.xlsx"]
    assert "'Data'!C2:C10" in first.brief
    assert "output.xlsx" in first.brief
    assert "'Sheet1'!D1:D4" in second.brief
    assert "''Sheet1'" not in second.brief


def test_a_spreadsheet_task_whose_files_lack_its_id_finds_them(tmp_path: Path):
    entry = {
        "id": 56274,
        "instruction": "Fill B.",
        "spreadsheet_path": "spreadsheet/56274",
        "instruction_type": "Cell-Level Manipulation",
        "answer_position": "B2:B5",
    }
    (tmp_path / "dataset.json").write_text(json.dumps([entry]), "utf-8")
    folder = tmp_path / "spreadsheet/56274"
    folder.mkdir(parents=True)
    (folder / "initial.xlsx").write_bytes(b"x")

    (task,) = external.spreadsheet_tasks(tmp_path, tmp_path, ["56274"], "python")

    assert task.inputs == [folder / "initial.xlsx"]


def test_a_spreadsheet_grader_that_cannot_run_leaves_the_task_ungraded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace, task_out = tmp_path / "w", tmp_path / "out"
    workspace.mkdir()
    task_out.mkdir()
    (workspace / "output.xlsx").write_bytes(b"x")
    monkeypatch.setattr(external, "recalculate", lambda source, target: None)
    entry = {"instruction_type": "Cell-Level Manipulation", "answer_position": "B2:B5"}
    grade = external._spreadsheet_grader(entry, tmp_path / "g.xlsx", tmp_path, sys.executable)

    report = grade(workspace, task_out)

    assert "No module named 'evaluation'" in report["grader_error"]
    assert report["score_fraction"] is None


def test_a_spreadsheet_grader_hands_the_checker_absolute_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    Path("w").mkdir()
    Path("out").mkdir()
    Path("w/output.xlsx").write_bytes(b"x")
    monkeypatch.setattr(external, "recalculate", lambda source, target: None)
    seen: list[str] = []
    monkeypatch.setattr(
        external, "_run_json", lambda command, cwd: seen.extend(command[3:6]) or {"passed": True}
    )
    entry = {"instruction_type": "Cell-Level Manipulation", "answer_position": "B2:B5"}
    grade = external._spreadsheet_grader(entry, Path("g.xlsx"), Path("repo"), sys.executable)

    grade(Path("w"), Path("out"))

    assert seen[2] == str(tmp_path / "out" / "graded.xlsx")


def test_a_summary_averages_only_the_graded_tasks():
    rows = [
        {
            "task": "a",
            "status": "ok",
            "score_fraction": 1.0,
            "cost": 0.02,
            "wall_seconds": 10,
            "model_calls": 3,
        },
        {
            "task": "b",
            "status": "ok",
            "score_fraction": 0.5,
            "cost": 0.04,
            "wall_seconds": 20,
            "model_calls": 5,
        },
        {
            "task": "c",
            "status": "error",
            "score_fraction": None,
            "cost": None,
            "wall_seconds": 1,
            "model_calls": 0,
        },
    ]

    summary = external.summarize(rows)

    assert summary["tasks"] == 3
    assert summary["graded"] == 2
    assert summary["mean_score"] == 0.75
    assert summary["total_cost"] == 0.06
    assert summary["cost_per_task"] == 0.03
    assert [r["task"] for r in summary["rows"]] == ["a", "b", "c"]


def test_the_frozen_splits_do_not_overlap():
    for bench in ("officeval", "spreadsheetbench"):
        dev, held = external.split_tasks(bench, "dev"), external.split_tasks(bench, "held")
        assert dev and held
        assert not set(dev) & set(held)
    assert external.split_tasks("officeval", "003, 033") == ["003", "033"]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in interpreter is a shell script")
def test_each_task_runs_in_a_process_of_its_own_and_one_that_dies_loses_only_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A child prints its row as its last line; one killed (for memory, say) is an error row and
    the other tasks still run."""
    import argparse
    import asyncio

    child = tmp_path / "child.py"
    child.write_text(
        "import json, sys\n"
        "task = sys.argv[sys.argv.index('--tasks') + 1]\n"
        "if task == 'bad':\n"
        "    sys.exit(137)\n"
        "print('noise')\n"
        "print(json.dumps({'task': task, 'status': 'ok', 'score_fraction': 0.5, 'cost': None,"
        " 'wall_seconds': 1, 'model_calls': 1, 'argv': sys.argv[1:]}))\n",
        encoding="utf-8",
    )
    wrapper = tmp_path / "python"
    wrapper.write_text(f'#!/bin/sh\nshift 2\nexec {sys.executable} {child} "$@"\n', "utf-8")
    wrapper.chmod(0o755)
    monkeypatch.setattr(external.sys, "executable", str(wrapper))
    task = external.ExternalTask(name="t", brief="", inputs=[], grade=lambda w, o: {})
    argv = external._without_tasks(["--bench", "officeval", "--tasks", "good,bad", "--jobs", "2"])

    rows = asyncio.run(
        external.run_all([("good", task), ("bad", task)], argparse.Namespace(jobs=2), argv)
    )

    assert argv == ["--bench", "officeval", "--jobs", "2"]
    assert rows[0]["score_fraction"] == 0.5
    assert rows[0]["argv"] == [*argv, "--tasks", "good", "--child"]
    assert rows[1]["status"] == "error" and "137" in rows[1]["error"]
    assert rows[1]["score_fraction"] is None


def test_a_docops_check_reads_the_workspace_and_its_own_copy(tmp_path: Path):
    from evals.external_docops import pointed_copy

    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "task_metadata.json").write_text('{"output_path": "/root/submission/a.docx"}')
    (tests / "test_outputs.py").write_text("META = Path('/tests/task_metadata.json')\n")
    workspace, copy = tmp_path / "workspace", tmp_path / "copy"

    pointed_copy(tests, copy, workspace)

    meta = json.loads((copy / "task_metadata.json").read_text())
    assert meta["output_path"] == f"{workspace.as_posix()}/submission/a.docx"
    assert f"Path('{copy.as_posix()}/task_metadata.json')" in (copy / "test_outputs.py").read_text()
    assert "/root/" in (tests / "task_metadata.json").read_text()  # the checkout is untouched


def test_a_docops_task_passes_only_when_every_check_passes():
    from evals.external_docops import junit_score

    one_failed = (
        '<testsuites><testsuite><testcase name="test_exists"/>'
        '<testcase name="test_style"><failure message="heading not bold">x</failure></testcase>'
        "</testsuite></testsuites>"
    )
    all_passed = '<testsuites><testsuite><testcase name="test_exists"/></testsuite></testsuites>'

    report = junit_score(one_failed)

    assert report["score_fraction"] == 0.0 and report["check_fraction"] == 0.5
    assert report["failed"] == ["test_style: heading not bold"]
    assert junit_score(all_passed)["score_fraction"] == 1.0
    assert junit_score("<testsuites/>")["score_fraction"] is None


def test_a_docops_check_that_cannot_import_is_left_ungraded(tmp_path):
    from evals.external_docops import junit_score

    checks = tmp_path / "test_outputs.py"
    checks.write_text("import a_module_the_grader_lacks\n\ndef test_x():\n    pass\n")
    report = tmp_path / "report.xml"
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         f"--junitxml={report}", str(checks)],
        cwd=tmp_path, capture_output=True, check=False,
    )  # fmt: skip

    result = junit_score(report.read_text(encoding="utf-8"))

    assert result["score_fraction"] is None and "collection failure" in result["grader_error"]


def test_a_docops_output_named_as_the_instruction_asks_is_graded_under_the_checks_name(tmp_path):
    from evals.external_docops import _grader, renamed_outputs

    task = tmp_path / "task"
    (task / "tests").mkdir(parents=True)
    (task / "instruction.md").write_text(
        "## Required Outputs\n\nWrite both files to `/root/submission`:\n\n"
        "- `clean.docx`\n- `log.xlsx`\n- `redline.docx`\n\n## Required Edit\n\n- `other.docx`\n"
    )
    (task / "tests" / "task_metadata.json").write_text(
        json.dumps(
            {"output_paths": {
                "clean": "/root/submission/t_clean_doc.docx",
                "redline": "/root/submission/t_redline_doc.docx",
                "log": "/root/submission/log.xlsx",
            }}
        )
    )  # fmt: skip
    (task / "tests" / "test_outputs.py").write_text(
        "from pathlib import Path\n\ndef test_x():\n"
        "    assert Path('/root/submission/t_redline_doc.docx').read_text() == 'red'\n"
    )
    workspace = tmp_path / "ws"
    (workspace / "submission").mkdir(parents=True)
    (workspace / "submission" / "redline.docx").write_text("red")

    renamed = renamed_outputs(task)
    report = _grader(task / "tests", sys.executable, renamed)(workspace, tmp_path)

    assert renamed == [("clean.docx", "t_clean_doc.docx"), ("redline.docx", "t_redline_doc.docx")]
    assert report["score_fraction"] == 1.0
    assert (workspace / "submission" / "redline.docx").is_file()


def test_a_wordeval_prediction_is_kept_and_laid_out_for_the_windows_evaluator(tmp_path):
    from evals.external_wordeval import collect, wordeval_tasks

    data = tmp_path / "wordeval"
    for track in ("atomic", "compositional"):
        (data / track / "inputs").mkdir(parents=True)
    (data / "atomic" / "inputs" / "input-1.docx").write_bytes(b"in")
    (data / "atomic" / "cases.jsonl").write_text(
        json.dumps({"case_id": "case-atomic-1", "instruction": "Bold 'Target'.",
                    "input_document": "inputs/input-1.docx"}) + "\n"
    )  # fmt: skip
    (data / "compositional" / "cases.jsonl").write_text("")
    (task,) = wordeval_tasks(data, ["case-atomic-1"])
    run = tmp_path / "run"
    task_out = run / task.name
    (task_out / "workspace").mkdir(parents=True)
    (task_out / "workspace" / "pred.docx").write_bytes(b"out")

    report = task.grade(task_out / "workspace", task_out)
    (task_out / "grade.json").write_text(json.dumps(report))

    assert "input-1.docx" in task.brief and "Bold 'Target'." in task.brief
    assert report["score_fraction"] is None and report["made"] is True
    assert collect(run, tmp_path / "preds") == 1
    assert (tmp_path / "preds" / "atomic" / "case-atomic-1" / "pred.docx").read_bytes() == b"out"
    with pytest.raises(ValueError, match="not empty"):
        collect(run, tmp_path / "preds")


@pytest.mark.asyncio
async def test_unattended_eval_approves_only_the_two_script_tools(tmp_path: Path):
    from coscribe.conversation.approvals import AuditLog
    from evals import run

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = run._build_session(tmp_path, workspace, run.DEFAULT_MODEL, "sb-test", window=64000)
    recorder = run.Recorder(session=session)
    for name in ("RunPython", "RunNode"):
        decision = await session._approvals._decide_gated_request(
            name, {"script": "1 + 1"}, recorder, AuditLog(session.settings.state_dir)
        )
        assert decision == {"type": "approve"}
    assert session.preapproved_tools == {"RunPython", "RunNode"}
    assert session._effective_run_approval_mode() == "auto"


@pytest.mark.asyncio
async def test_unattended_eval_records_who_blocked_the_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from langchain_core.messages import AIMessage

    from coscribe.conversation import session as conversation
    from evals import run

    from .web.helpers import FakeToolCallingChatModel, _tool_call

    call = _tool_call("c1", "RunPython", {"script": "print(1)", "description": "print"})
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    monkeypatch.setattr(conversation, "resolve_chat_model", lambda *a, **kw: model)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = run._build_session(tmp_path, workspace, "fake:model", "sb-test", window=64000)
    # Reproduce the unattended approval in #1517 without the harness's script exemption.
    session.preapproved_tools = frozenset()
    monkeypatch.setattr(session, "_auto_review", AsyncMock(return_value=None))
    recorder = run.Recorder(session=session)

    await session.handle_user_message("run it", recorder)

    refusal = (
        "Auto mode blocked this: No one is available to approve this -- this is an unattended run."
    )
    assert recorder.tool_errors == [f"RunPython: {refusal}"]
    assert model.received[-1][-1].content == refusal


@pytest.mark.parametrize("tag", ["skipped", "error"])
def test_incomplete_docops_checks_are_ungraded(tag):
    from evals.external_docops import junit_score

    xml = f"<testsuite><testcase/><testcase><{tag}/></testcase></testsuite>"
    assert junit_score(xml)["score_fraction"] is None


def test_officeval_verifier_error_is_not_a_structural_miss():
    report = dict(status="error", dim1_pass=False, total_score=0, max_score=10)
    assert external.officeval_fraction(report) is None
