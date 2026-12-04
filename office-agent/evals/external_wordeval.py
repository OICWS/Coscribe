"""WordEval (https://github.com/microsoft/WordEval, code MIT, data CDLA-Permissive-2.0): 642 Word
edits, 546 atomic and 96 compositional, each graded by opening the agent's `pred.docx` in Word and
reading the properties the edit should have changed.

The agent runs anywhere; the grading needs desktop Word on Windows, so it is a second step. A
run here keeps each task's `pred.docx`, and `collect` lays a run out as the benchmark's
`{track}/{case_id}/pred.docx` for its own evaluator:

    python -m evals.external --bench wordeval --data <repo>/wordeval --grader <repo> \\
        --tasks dev --out evals/runs/wordeval
    python -m evals.external_wordeval collect evals/runs/wordeval <predictions>
    # on Windows, in the WordEval checkout:
    python scripts/evaluate_wordeval.py --wordeval wordeval --predictions <predictions> \\
        --release-manifest version.json --output results.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

TRACKS = ("atomic", "compositional")
PREDICTION = "pred.docx"

_BRIEF = (
    "Edit the Word document `{input}` as asked below and save the result as `{output}` in the "
    "workspace. Keep everything the request does not mention as it was.\n\n{instruction}"
)


def wordeval_cases(data: Path) -> dict[str, tuple[str, dict[str, Any]]]:
    """Every case by id, with its track."""
    cases = {}
    for track in TRACKS:
        for line in (data / track / "cases.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                cases[row["case_id"]] = (track, row)
    return cases


def wordeval_tasks(data: Path, wanted: list[str]) -> list[Any]:
    from .external import ExternalTask

    data = data.resolve()
    cases = wordeval_cases(data)
    tasks = []
    for case_id in wanted:
        if case_id not in cases:
            raise KeyError(f"{case_id}: not a case of {data}")
        track, row = cases[case_id]
        source = data / track / row["input_document"]
        tasks.append(
            ExternalTask(
                name=f"wordeval-{case_id}",
                brief=_BRIEF.format(
                    input=source.name, output=PREDICTION, instruction=row["instruction"]
                ),
                inputs=[source],
                grade=_keep_prediction(track),
            )
        )
    return tasks


def _keep_prediction(track: str) -> Callable[[Path, Path], dict[str, Any]]:
    def grade(workspace: Path, task_out: Path) -> dict[str, Any]:
        made = workspace / PREDICTION
        if made.is_file():
            shutil.copyfile(made, task_out / PREDICTION)
        return {
            "track": track,
            "made": made.is_file(),
            "score_fraction": None,
            "graded_by": "WordEval's evaluator in Word on Windows (`collect`, then its script)",
        }

    return grade


def collect(run: Path, predictions: Path) -> int:
    """Lay a run out as WordEval's submission; a task without `pred.docx` is left out, and the
    evaluator counts it as missing. The folder must be new or empty: an answer left there from
    another run would be graded as this run's."""
    if predictions.exists() and any(predictions.iterdir()):
        raise ValueError(f"{predictions} is not empty; collect into a new folder")
    count = 0
    for task_out in sorted(run.glob("wordeval-*")):
        made = task_out / PREDICTION
        grade_file = task_out / "grade.json"
        if not made.is_file() or not grade_file.is_file():
            continue
        track = json.loads(grade_file.read_text(encoding="utf-8"))["track"]
        target = predictions / track / task_out.name.removeprefix("wordeval-") / PREDICTION
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made, target)
        count += 1
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    gather = commands.add_parser("collect", help="lay a run out as WordEval's submission")
    gather.add_argument("run", type=Path)
    gather.add_argument("predictions", type=Path)
    args = parser.parse_args(argv)
    print(f"{collect(args.run, args.predictions)} predictions in {args.predictions}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
