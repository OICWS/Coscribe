"""Run public office benchmarks through coscribe's real agent and grade them with each
benchmark's own checker.

    python -m evals.external --bench officeval --data <dataset> --grader <repo> \\
        --tasks 003,033 --out evals/runs/officeval-smoke
    python -m evals.external --bench spreadsheetbench --data <spreadsheetbench_verified_400> \\
        --grader <SpreadsheetBench repo> --tasks 13-1,10452 --out evals/runs/sb-smoke

- OmegaUse-OfficeVal (https://github.com/baidu-frontier-research/OmegaUse-OfficeVal, Apache-2.0):
  `--data` is a download of the Hugging Face dataset (`tasks/`, `task_files/`), `--grader` a
  checkout of the repository, whose `verifiers/officeval_NNN_verifier.py` scores the Office files
  the agent changed or made, collected into a folder named after the task as the benchmark's
  submission layout asks.
- SpreadsheetBench Verified (https://github.com/RUCKBReasoning/SpreadsheetBench, CC BY-SA 4.0):
  `--data` is the unpacked `spreadsheetbench_verified_400`, `--grader` a checkout of the
  repository, whose `evaluation/evaluation.py` compares the answer range of the agent's workbook,
  recalculated by LibreOffice as its `open_spreadsheet.py` does, with the golden one.
- DocOps (`external_docops.py`): `--data` and `--grader` are both a checkout of the repository.
- WordEval (`external_wordeval.py`): `--data` is the checkout's `wordeval/` folder; graded
  afterwards on Windows with Word, as that module says.

Neither benchmark nor its data is copied into this repository. The agent session, usage and cost
are the ones `evals.run` records; a task's folder holds `result.json`, `grade.json` and the
workspace, and the run's `summary.json` the score and cost of each task.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from typing import Any

from . import run as base
from .limits import CURRENT, Limit
from .prices import cost

OFFICE_SUFFIXES = (".docx", ".xlsx", ".xlsm", ".pptx", ".pdf")
# The six verifiers that need Word through COM on Windows; the benchmark skips them elsewhere.
OFFICEVAL_COM = frozenset({"001", "021", "023", "024", "025", "039"})
GRADE_TIMEOUT = 600

_OFFICEVAL_BRIEF = (
    "Complete the following Office-suite task using the input files in the workspace:\n\n"
    "{instruction}\n\n"
    "Create or modify every final deliverable requested by the task. Preserve the requested "
    "formats and keep every final deliverable directly in the workspace, not in a subfolder."
)
_SPREADSHEET_BRIEF = (
    "Solve this spreadsheet task on the workbook `{name}` in the workspace.\n\n"
    "### Instruction\n{instruction}\n\n"
    "### Where the answer goes\n"
    "{kind}: {position}. Only change cells inside that range; the rest of the workbook stays "
    "as it is. The cells are what is checked: where the instruction asks for a macro, VBA or a "
    "formula's effect, the workbook must show the result it would produce.\n\n"
    "Save the finished workbook as `output.xlsx` in the workspace, and keep `{name}` unchanged."
)


@dataclass
class ExternalTask:
    name: str
    brief: str
    inputs: list[Path]
    grade: Callable[[Path, Path], dict[str, Any]]


def officeval_tasks(data: Path, grader: Path, wanted: list[str], python: str) -> list[ExternalTask]:
    data, grader = data.resolve(), grader.resolve()
    tasks = []
    for number in wanted:
        spec = json.loads((data / "tasks" / f"officeval_{number}.json").read_text(encoding="utf-8"))
        folder = data / "task_files" / spec["id"]
        inputs = [folder / item["dest"] for item in spec["origin_files"]]
        missing = [str(p) for p in inputs if not p.is_file()]
        if missing:
            raise FileNotFoundError(f"{spec['id']}: not downloaded: {', '.join(missing)}")
        tasks.append(
            ExternalTask(
                name=spec["id"],
                brief=_OFFICEVAL_BRIEF.format(instruction=spec["instruction"]),
                inputs=inputs,
                grade=_officeval_grader(spec["id"], grader, python),
            )
        )
    return tasks


def _officeval_grader(task_id: str, grader: Path, python: str) -> Callable[[Path, Path], Any]:
    def grade(workspace: Path, task_out: Path) -> dict[str, Any]:
        # The checker runs in the grader's folder, where a relative path names nothing.
        workspace, task_out = workspace.resolve(), task_out.resolve()
        originals = json.loads((task_out / "inputs.json").read_text(encoding="utf-8"))
        submission = task_out / "submission" / task_id
        if submission.exists():
            shutil.rmtree(submission)
        submission.mkdir(parents=True)
        for path in changed_files(workspace, originals, OFFICE_SUFFIXES):
            target = submission / path.relative_to(workspace)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        if not any(submission.iterdir()):
            # The benchmark scores a task with no deliverable as nothing, without its verifier.
            return {"submitted": [], "score_fraction": 0.0, "reason": "no Office file written"}
        verifier = grader / "verifiers" / f"{task_id}_verifier.py"
        code = (
            "import importlib.util, json, sys\n"
            "spec = importlib.util.spec_from_file_location('verifier', sys.argv[1])\n"
            "module = importlib.util.module_from_spec(spec)\n"
            "sys.modules['verifier'] = module\n"
            "spec.loader.exec_module(module)\n"
            "print(json.dumps(module.evaluate(sys.argv[2]), ensure_ascii=False, default=str))\n"
        )
        report = _run_json([python, "-c", code, str(verifier), str(submission)], grader)
        report["submitted"] = sorted(str(p.relative_to(submission)) for p in submission.rglob("*"))
        report["score_fraction"] = officeval_fraction(report)
        return report

    return grade


def officeval_fraction(report: dict[str, Any]) -> float | None:
    """The benchmark's completion rate (`core/csv_reporter.py`): nothing when the structural check
    (dimension one) failed, else the points with a negative total counted as none."""
    if report.get("status") != "ok" or "grader_error" in report:
        return None
    if report.get("dim1_pass") is False:
        return 0.0
    total, maximum = report.get("total_score"), report.get("max_score")
    if isinstance(total, bool) or not isinstance(total, int | float):
        return None
    if isinstance(maximum, bool) or not isinstance(maximum, int | float) or maximum <= 0:
        return None
    return max(0.0, float(total)) / float(maximum)


def spreadsheet_tasks(
    data: Path, grader: Path, wanted: list[str], python: str, *, check_files: bool = False
) -> list[ExternalTask]:
    data, grader = data.resolve(), grader.resolve()
    entries = {
        str(e["id"]): e for e in json.loads((data / "dataset.json").read_text(encoding="utf-8"))
    }
    tasks = []
    for task_id in wanted:
        entry = entries[task_id]
        folder = data / entry["spreadsheet_path"]
        source = folder / f"1_{task_id}_init.xlsx"
        golden = folder / f"1_{task_id}_golden.xlsx"
        if not source.is_file() and (folder / "initial.xlsx").is_file():
            # A few tasks of the dataset name their two files without the task's id.
            source, golden = folder / "initial.xlsx", folder / "golden.xlsx"
        if check_files:
            for path in (source, golden):
                if not path.is_file():
                    raise FileNotFoundError(path)
        position = entry["answer_position"]
        if entry.get("answer_sheet") and "!" not in position:
            position = f"'{entry['answer_sheet']}'!{position}"
        tasks.append(
            ExternalTask(
                name=f"sb-{task_id}",
                brief=_SPREADSHEET_BRIEF.format(
                    name=source.name,
                    instruction=entry["instruction"],
                    kind=entry["instruction_type"],
                    position=position,
                ),
                inputs=[source],
                grade=_spreadsheet_grader(entry, golden, grader, python),
            )
        )
    return tasks


def _spreadsheet_grader(
    entry: dict[str, Any], golden: Path, grader: Path, python: str
) -> Callable[[Path, Path], Any]:
    def grade(workspace: Path, task_out: Path) -> dict[str, Any]:
        workspace, task_out = workspace.resolve(), task_out.resolve()
        output = workspace / "output.xlsx"
        if not output.is_file():
            originals = json.loads((task_out / "inputs.json").read_text(encoding="utf-8"))
            changed = changed_files(workspace, originals, (".xlsx",))
            if not changed:
                return {"passed": False, "reason": "no workbook written", "score_fraction": 0.0}
            output = max(changed, key=lambda p: p.stat().st_mtime)
        recalculated = task_out / "graded.xlsx"
        recalculate(output, recalculated)
        code = (
            "import json, sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from evaluation import compare_workbooks\n"
            "ok, message = compare_workbooks(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])\n"
            "print(json.dumps({'passed': bool(ok), 'message': message}))\n"
        )
        report = _run_json(
            [
                python,
                "-c",
                code,
                str(grader / "evaluation"),
                str(golden),
                str(recalculated),
                entry["instruction_type"],
                entry["answer_position"],
            ],
            grader,
        )
        report["graded_file"] = output.name
        # A grader that could not run says nothing about the answer: not graded, not a fail.
        failed = "grader_error" in report
        report["score_fraction"] = None if failed else (1.0 if report.get("passed") else 0.0)
        return report

    return grade


def recalculate(source: Path, target: Path) -> None:
    """Open `source` in LibreOffice and save it as `target`, so the formulas' values are cached
    for a reader of values: the benchmark's own recalculation step."""
    from coscribe.tools import find_libreoffice

    with tempfile.TemporaryDirectory() as folder:
        found = find_libreoffice(Path(folder))
        if found is None:
            raise RuntimeError("LibreOffice is needed to recalculate the workbook")
        soffice = found[0]
        profile = Path(folder) / "profile"
        work = Path(folder) / "in"
        work.mkdir()
        copy = work / "book.xlsx"
        shutil.copyfile(source, copy)
        out = Path(folder) / "out"
        subprocess.run(
            [
                str(soffice),
                f"-env:UserInstallation={profile.as_uri()}",
                "--headless",
                "--calc",
                "--convert-to",
                "xlsx:Calc MS Excel 2007 XML",
                "--outdir",
                str(out),
                str(copy),
            ],
            check=True,
            capture_output=True,
            timeout=GRADE_TIMEOUT,
        )
        shutil.copyfile(out / "book.xlsx", target)


def changed_files(
    workspace: Path, originals: dict[str, str], suffixes: tuple[str, ...]
) -> list[Path]:
    """Files of these kinds the agent made or changed: an input still byte-identical is not one."""
    import hashlib

    found = []
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in suffixes or path.name.startswith("~$"):
            continue
        relative = str(path.relative_to(workspace))
        if originals.get(relative) != hashlib.sha256(path.read_bytes()).hexdigest():
            found.append(path)
    return found


def _run_json(command: list[str], cwd: Path) -> dict[str, Any]:
    try:
        done = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, timeout=GRADE_TIMEOUT, check=False
        )
    except subprocess.TimeoutExpired:
        return {"grader_error": f"no result after {GRADE_TIMEOUT} s"}
    if done.returncode:
        return {"grader_error": done.stderr[-3000:] or f"checker exited with {done.returncode}"}
    lines = done.stdout.strip().splitlines()
    try:
        return dict(json.loads(lines[-1]))
    except (IndexError, ValueError):
        return {"grader_error": (done.stderr or done.stdout)[-3000:]}


def _retry_after(value: str) -> str | None:
    if re.fullmatch(r"[0-9]{1,10}", value):
        return value
    # The date parser tolerates trailing text. Never copy that into a run artifact.
    if len(value) == 29 and value.endswith(" GMT"):
        try:
            date = parsedate_to_datetime(value)
            if format_datetime(date, usegmt=True) == value:
                return value
        except (ValueError, TypeError, OverflowError):
            pass
    return None


def _provider_event(error: BaseException, response: Any) -> dict[str, Any]:
    # Provider bodies and exception strings can echo request data or credentials.
    kind = type(error).__name__
    if kind not in {
        "APIStatusError",
        "HTTPStatusError",
        "OpenAIRateLimitError",
        "RateLimitError",
        "BadRequestError",
        "PermissionDeniedError",
    }:
        kind = "ProviderStatusError"
    event = {
        "utc": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "http_status": response.status_code,
        "error_type": kind,
    }
    retry = _retry_after(response.headers.get("retry-after", ""))
    if retry is not None:
        event["retry_after"] = retry
    for header, field in (
        ("x-opencode-log-id", "x_opencode_log_id"),
        ("x-request-id", "request_id"),
    ):
        value = response.headers.get(header, "")
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value) and not value.lower().startswith(
            ("sk-", "sk_", "bearer", "basic-", "ghp_", "github_pat_")
        ):
            event[field] = value
    # Only keep known machine codes. Unknown values may contain user data.
    try:
        body = response.json()
    except (ValueError, RuntimeError):
        body = None
    if isinstance(body, dict):
        detail = body.get("error", body)
        code = detail.get("code") if isinstance(detail, dict) else None
        if isinstance(code, str) and code.lower() in {
            "rate_limit_exceeded",
            "rate_limit_error",
            "rate_limit",
            "too_many_requests",
            "insufficient_quota",
            "quota_exceeded",
            "exceeded_quota",
            "insufficient_balance",
            "billing_error",
            "payment_required",
            "429",
            "402",
        }:
            event["error_code"] = code
        elif type(code) is int and 0 <= code <= 999999:
            event["error_code"] = code
    return event


class ProviderLimit(Limit):
    """A child publishes the first provider failure before session recovery or grading."""

    def __init__(self, signal: Path) -> None:
        super().__init__(threading.Event())
        self.signal = signal
        self.event: dict[str, Any] | None = None

    def is_stopped(self) -> bool:
        return self.stopped.is_set() or self.signal.exists()

    def observe(self, data: bytes, source: str) -> bool:
        # Session and tool events contain arbitrary workbook and model text.
        return False

    def model_error(self, error: BaseException) -> None:
        import httpx
        from openai import APIConnectionError, APIStatusError

        if isinstance(error, (APIConnectionError, httpx.TransportError)):
            self.stop("transport failure")
            return
        if not isinstance(error, (APIStatusError, httpx.HTTPStatusError)):
            return
        status = error.response.status_code
        code = getattr(error, "code", None)
        if status in (401, 402, 403, 429) or status >= 500:
            reason = f"HTTP {status}"
        elif code in ("insufficient_quota", "insufficient_balance", "billing_hard_limit_reached"):
            reason = code
        else:
            return
        self.stop(reason, error)

    def stop(self, reason: str, error: Any = None) -> None:
        self.stopped.set()
        try:
            with self.signal.open("x", encoding="utf-8") as stream:
                self.warning = f"model: {reason}"
                stream.write(self.warning)
                if error is not None:
                    self.event = _provider_event(error, error.response)
        except FileExistsError:
            pass


def configure_scripts(session: Any, mode: str) -> None:
    if mode == "preapprove":
        return
    session.preapproved_tools = frozenset()
    unattended = base.Recorder()
    approvals = session._approvals
    decide = approvals._decide_gated_request

    async def gated(name: str, args: dict[str, Any], websocket: Any, audit_log: Any) -> Any:
        if name in ("RunPython", "RunNode"):
            # Route directly to the unattended refusal, even if Auto could approve it.
            return await approvals._ask_person_only(
                audit_log, name, args, unattended, "approval_mode"
            )
        return await decide(name, args, websocket, audit_log)

    approvals._decide_gated_request = gated


async def run_one(task: ExternalTask, out: Path, args: argparse.Namespace) -> dict[str, Any]:
    import hashlib

    task_out = out.resolve() / task.name
    task_out.mkdir(parents=True, exist_ok=False)
    workspace = task_out / "workspace"
    workspace.mkdir(parents=True)
    originals = {}
    for source in task.inputs:
        shutil.copyfile(source, workspace / source.name)
        originals[source.name] = hashlib.sha256(source.read_bytes()).hexdigest()
    (task_out / "inputs.json").write_text(json.dumps(originals, ensure_ascii=False), "utf-8")

    usage = base.Usage()
    usage_token = base._CURRENT_USAGE.set(usage)  # noqa: SLF001
    recorder = base.Recorder()
    limit = ProviderLimit(args.stop_file)
    token = CURRENT.set(limit)
    status, error = "ok", None
    started = time.monotonic()
    try:
        session = base._build_session(  # noqa: SLF001
            task_out, workspace, args.model, task.name, args.effort
        )
        configure_scripts(session, args.script_mode)
        recorder.session = session
        await asyncio.wait_for(session.handle_user_message(task.brief, recorder), args.timeout)
        if recorder.errors:
            status, error = "error", "; ".join(recorder.errors)
    except TimeoutError:
        status, error = "timeout", f"no end of turn after {args.timeout:.0f} s"
    except Exception as exc:  # noqa: BLE001 -- one task failing must not stop the run
        status, error = "error", f"{type(exc).__name__}: {exc}"
    finally:
        CURRENT.reset(token)
        base._CURRENT_USAGE.reset(usage_token)  # noqa: SLF001
    if limit.is_stopped():
        status, error = "stopped", limit.warning or "batch stopped by another task"
    wall = time.monotonic() - started
    result = {
        "task": task.name,
        "model": args.model,
        "script_mode": args.script_mode,
        "effort": args.effort,
        "status": status,
        "error": error,
        "wall_seconds": round(wall, 1),
        "model_calls": usage.model_calls,
        "input_tokens": usage.input_tokens,
        "cached_tokens": usage.cached_tokens,
        "output_tokens": usage.output_tokens,
        "reasoning_tokens": usage.reasoning_tokens,
        "cost": cost(args.model, usage.input_tokens, usage.cached_tokens, usage.output_tokens),
        "tool_calls": dict(recorder.tool_calls),
        "tool_errors": recorder.tool_errors,
        "questions_answered_for_the_user": recorder.questions,
        "messages": recorder.messages,
    }
    if limit.event is not None:
        result["provider_error"] = {"task": task.name, **limit.event}
    (task_out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    strict = getattr(args, "bench", None) in ("officeval", "docops")
    if status == "stopped" or (strict and status != "ok"):
        grade = {"score_fraction": None, "reason": error}
    else:
        grade = await asyncio.to_thread(task.grade, workspace, task_out)
        if strict and grade.get("score_fraction") is None:
            result["status"] = "grader_error"
            (task_out / "result.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), "utf-8"
            )
    (task_out / "grade.json").write_text(json.dumps(grade, ensure_ascii=False, indent=2), "utf-8")
    shutil.rmtree(task_out / "state" / "script-env", ignore_errors=True)
    return {**result, "score_fraction": grade.get("score_fraction")}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [r["score_fraction"] for r in rows if r["score_fraction"] is not None]
    costs = [r["cost"] for r in rows if r["cost"] is not None]
    return {
        "tasks": len(rows),
        "graded": len(scores),
        "mean_score": round(sum(scores) / len(scores), 4) if scores else None,
        "total_cost": round(sum(costs), 4),
        "cost_per_task": round(sum(costs) / len(costs), 4) if costs else None,
        "rows": [
            {
                k: r[k]
                for k in ("task", "status", "score_fraction", "cost", "wall_seconds", "model_calls")
            }
            for r in rows
        ],
    }


async def _in_child(task: ExternalTask, task_id: str, argv: list[str]) -> dict[str, Any]:
    """One task in a process of its own. The agent's memory grows by about 1 GB a task and is not
    given back while the run lasts, so a full pass in one process was killed for memory halfway;
    a child ends with its task, and one killed loses only that task."""
    if sys.platform == "linux" and "--stop-file" in argv:
        argv = [*argv, "--supervisor", str(os.getpid())]
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "evals.external", *argv, "--tasks", task_id, "--child",
        stdout=asyncio.subprocess.PIPE,
    )  # fmt: skip
    stdout, _ = await process.communicate()
    lines = stdout.decode("utf-8", "replace").strip().splitlines()
    if process.returncode == 0 and lines:
        return dict(json.loads(lines[-1]))
    return {
        "task": task.name,
        "status": "error",
        "error": f"the task's process exited with {process.returncode}",
        "score_fraction": None,
        "cost": None,
        "wall_seconds": None,
        "model_calls": None,
    }


async def run_all(
    tasks: list[tuple[str, ExternalTask]], args: argparse.Namespace, argv: list[str]
) -> list[dict[str, Any]]:
    """Each task by its id on the command line, in a child process of its own."""
    gate = asyncio.Semaphore(args.jobs)

    async def one(task_id: str, task: ExternalTask) -> dict[str, Any] | None:
        async with gate:
            if getattr(args, "stop_file", None) and args.stop_file.exists():
                return None
            print(f"start {task.name}", flush=True)
            row = await _in_child(task, task_id, argv)
            if (
                getattr(args, "bench", None) in ("officeval", "docops")
                and row["score_fraction"] is None
                and getattr(args, "stop_file", None)
            ):
                try:
                    with args.stop_file.open("x", encoding="utf-8") as signal:
                        signal.write(f"ungraded: {task.name} ({row['status']})")
                except FileExistsError:
                    pass
            print(
                f"done  {task.name}: {row['status']}, score {row['score_fraction']}, "
                f"cost {row['cost']}, {row['wall_seconds']} s",
                flush=True,
            )
            return row

    rows = await asyncio.gather(*(one(i, t) for i, t in tasks))
    return [row for row in rows if row is not None]


def _without_tasks(argv: list[str]) -> list[str]:
    """The run's own arguments, minus `--tasks`, for a child that is given one task."""
    kept: list[str] = []
    skip = False
    for item in argv:
        if skip:
            skip = False
        elif item == "--tasks":
            skip = True
        elif not item.startswith("--tasks="):
            kept.append(item)
    return kept


SPLITS = Path(__file__).with_name("external_splits.json")


def split_tasks(bench: str, tasks: str) -> list[str]:
    """The ids `--tasks` names: a list, or a frozen split. The held split is for the final run of
    a frozen implementation; a task looked into while fixing something moves to dev for good."""
    if tasks in ("dev", "held"):
        return list(json.loads(SPLITS.read_text(encoding="utf-8"))[bench][tasks])
    return [t.strip() for t in tasks.split(",") if t.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--bench",
        choices=("officeval", "spreadsheetbench", "docops", "wordeval"),
        required=True,
    )
    parser.add_argument("--data", type=Path, required=True, help="the benchmark's dataset")
    parser.add_argument("--grader", type=Path, required=True, help="the benchmark's repository")
    parser.add_argument(
        "--tasks", required=True, help='comma-separated task ids, or "dev" or "held" (SPLITS)'
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default=base.DEFAULT_MODEL)
    parser.add_argument("--effort", choices=base.EFFORT_LEVELS, default=base.DEFAULT_EFFORT)
    parser.add_argument("--timeout", type=float, default=base.DEFAULT_TIMEOUT)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument(
        "--grader-python", default=sys.executable, help="the interpreter the checker runs in"
    )
    parser.add_argument("--script-mode", choices=("preapprove", "deny"), default="preapprove")
    parser.add_argument(
        "--check-diagnostic",
        action="store_true",
        help="validate the 12-task SpreadsheetBench configuration offline and exit",
    )
    parser.add_argument("--stop-file", type=Path, help="shared stop marker for related batches")
    parser.add_argument("--supervisor", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(argv)
    if args.child and args.supervisor and sys.platform == "linux":
        import ctypes
        import signal

        # PR_SET_PDEATHSIG. Also cover death between fork and registration.
        if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != args.supervisor:
            parser.error("lost evaluation supervisor")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    wanted = split_tasks(args.bench, args.tasks)
    if args.child and args.stop_file is None:
        parser.error("child requires a batch stop file")
    if args.check_diagnostic:
        if args.bench != "spreadsheetbench" or args.script_mode != "deny" or args.jobs != 1:
            parser.error("use --bench spreadsheetbench --script-mode deny --jobs 1")
        dev = split_tasks(args.bench, "dev")
        if len(wanted) != 12 or len(set(wanted)) != 12 or not set(wanted).issubset(dev):
            parser.error("provide 12 distinct SpreadsheetBench dev IDs")
        if not (args.grader / "evaluation/evaluation.py").is_file():
            parser.error("missing SpreadsheetBench evaluation/evaluation.py")
        if args.out.exists():
            parser.error("use a fresh output path")
    if args.bench == "officeval":
        skipped = sorted(OFFICEVAL_COM.intersection(wanted))
        if skipped and sys.platform != "win32":
            print(f"skip {', '.join(skipped)}: the checker needs Word on Windows", flush=True)
        wanted = [t for t in wanted if t not in OFFICEVAL_COM or sys.platform == "win32"]
        tasks = officeval_tasks(args.data, args.grader, wanted, args.grader_python)
    elif args.bench == "wordeval":
        from .external_wordeval import wordeval_tasks

        tasks = wordeval_tasks(args.data, wanted)
    elif args.bench == "docops":
        from .external_docops import docops_tasks

        tasks = docops_tasks(args.data, wanted, args.grader_python)
    else:
        try:
            tasks = spreadsheet_tasks(
                args.data,
                args.grader,
                wanted,
                args.grader_python,
                check_files=args.check_diagnostic,
            )
        except (KeyError, FileNotFoundError) as exc:
            parser.error(f"missing SpreadsheetBench data: {exc}")
    if args.check_diagnostic:
        print(
            json.dumps(
                dict(
                    tasks=wanted,
                    model=args.model,
                    effort=args.effort,
                    jobs=args.jobs,
                    script_mode=args.script_mode,
                    grader_python=args.grader_python,
                )
            )
        )
        return 0
    args.out.mkdir(parents=True, exist_ok=True)
    if args.child:
        if args.stop_file.exists():
            return 1
        with base.measured_models():
            (row,) = (asyncio.run(run_one(task, args.out, args)) for task in tasks)
        print(json.dumps(row, ensure_ascii=False))
        return 0
    if len({t.name for t in tasks}) != len(tasks):
        parser.error("duplicate task names")
    if (args.out / "summary.json").exists() or any((args.out / t.name).exists() for t in tasks):
        parser.error("first attempt exists, use a fresh output directory")
    with tempfile.TemporaryDirectory() as directory:
        args.stop_file = args.stop_file or Path(directory) / "stop"
        args.stop_file.parent.mkdir(parents=True, exist_ok=True)
        child_args = [*_without_tasks(argv), "--stop-file", str(args.stop_file)]
        rows = asyncio.run(run_all(list(zip(wanted, tasks, strict=True)), args, child_args))
        reason = args.stop_file.read_text("utf-8") if args.stop_file.exists() else None
    summary = summarize(rows)
    for row in rows:
        if "provider_error" in row:
            summary["provider_error"] = row["provider_error"]
            break
    summary.update(
        model=args.model,
        effort=args.effort,
        script_mode=args.script_mode,
        stop_reason=reason,
        not_run=len(tasks) - len(rows),
    )
    with (args.out / "summary.json").open("x", encoding="utf-8") as output:
        json.dump(summary, output, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, ensure_ascii=False))
    return int(reason is not None)


if __name__ == "__main__":
    raise SystemExit(main())
