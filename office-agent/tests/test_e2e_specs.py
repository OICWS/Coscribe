"""scripts/e2e_specs.py: which browser specs of the frontend run before a merge is read from the
tree under test."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "office-agent" / "scripts" / "e2e_specs.py"


@pytest.fixture(scope="module")
def specs() -> ModuleType:
    spec = importlib.util.spec_from_file_location("e2e_specs", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _folder(root: Path, files: str, run: list[str], left_out: dict[str, Any]) -> Path:
    for name in files.split():
        (root / f"{name}.spec.ts").write_text("")
    (root / "specs.json").write_text(json.dumps({"run": run, "left_out": left_out}))
    return root


def test_every_spec_file_is_listed_and_exists() -> None:
    folder = ROOT / "office-agent" / "frontend" / "tests" / "e2e"
    command = [sys.executable, "-I", str(SCRIPT), str(folder)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    run = json.loads((folder / "specs.json").read_text(encoding="utf-8"))["run"]
    assert result.stdout.splitlines() == [f"tests/e2e/{name}.spec.ts" for name in run]


@pytest.mark.parametrize(
    "files, run, left_out, problem",
    [
        ("a b new", ["a"], {"b": "why"}, "new.spec.ts is in neither list"),
        ("a", ["a", "gone"], {}, "gone.spec.ts does not exist"),
        ("a", ["a"], {"gone": "why"}, "gone.spec.ts does not exist"),
        ("a b", ["a", "a", "b"], {}, "a.spec.ts is listed twice"),
        ("a b", ["a", "b"], {"b": "why"}, "b.spec.ts is in both lists"),
        ("a b", ["a"], {"b": " "}, "b.spec.ts is left out without a reason"),
        ("a b", ["a"], {"b": None}, "b.spec.ts is left out without a reason"),
        ("a b", ["a"], {"b": ["why"]}, "b.spec.ts is left out without a reason"),
        ("a", [], {"a": "why"}, "no spec runs"),
    ],
)
def test_a_list_that_does_not_match_the_files_is_refused(
    specs: ModuleType,
    tmp_path: Path,
    files: str,
    run: list[str],
    left_out: dict[str, Any],
    problem: str,
) -> None:
    folder = _folder(tmp_path, files, run, left_out)

    with pytest.raises(ValueError) as refused:
        specs.selected(folder)

    assert str(refused.value) == problem


def test_the_browser_tests_read_the_list_after_the_merged_tree_is_checked_out() -> None:
    workflow: Any = yaml.safe_load((ROOT / ".github/workflows/e2e.yml").read_text("utf-8"))
    # A name kept in the workflow would come from main and miss the specs a pull request adds.
    assert "env" not in workflow
    steps = workflow["jobs"]["playwright"]["steps"]
    merged = next(i for i, s in enumerate(steps) if s.get("uses") == "./.github/actions/candidate")
    runs = next(i for i, s in enumerate(steps) if "npx playwright test" in s.get("run", ""))
    script = steps[runs]["run"]
    assert merged < runs
    # Its reader comes from main, so a pull request can't change it to skip a listed spec.
    assert 'git show "$GITHUB_SHA:office-agent/scripts/e2e_specs.py"' in script
    assert "../scripts/e2e_specs.py" not in script
    assert script.index("e2e_specs.py") < script.index('npx playwright test "${files[@]}"')
