"""The advisory job tests each prefix of the requested squash merges on the recorded base."""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts import merge_candidate as job

from . import test_prefix_ci

prefix_checkout = test_prefix_ci.checkout
WORKFLOWS = Path(__file__).parents[2] / ".github/workflows"
FRONTEND = "office-agent/frontend/src/App.tsx"


def _load(name: str) -> dict[str, Any]:
    workflow: dict[str, Any] = yaml.safe_load((WORKFLOWS / name).read_bytes())
    return workflow


def test_plan_pins_ordered_heads(monkeypatch: pytest.MonkeyPatch) -> None:
    def get_pr(args: list[str]) -> bytes:
        number, _, listing = args[-1].split("/pulls/")[1].partition("/")
        if listing:
            name = FRONTEND if number == "1" else "docs/plan.md"
            return json.dumps([{"filename": name}]).encode()
        pr = {"state": "open", "base": {"ref": "main"}, "changed_files": 1}
        return json.dumps({**pr, "head": {"sha": f"{int(number):040x}"}}).encode()

    monkeypatch.setattr(subprocess, "check_output", get_pr)
    batch = job.plan("3 1 4", separately=True)
    assert [entry["through"] for entry in batch] == ["3", "1", "4"]
    # 4 changes no page, but it is tested on top of 1, which does.
    assert [entry["e2e"] for entry in batch] == [False, True, True]
    for i, stage in enumerate(batch, 1):
        assert stage["heads"].split() == [f"{n}:{n:040x}" for n in [3, 1, 4][:i]]
    assert [entry["report"] for entry in batch] == [f"{n:040x}" for n in (3, 1, 4)]
    # Together: only the last tree is tested, and its result stands for every pull request in it.
    group = job.plan("3 1 4")
    assert group == [{**batch[-1], "report": " ".join(f"{n:040x}" for n in (3, 1, 4))}]
    for bad in ("", "1 1", "1 --help"):
        with pytest.raises(ValueError):
            job.plan(bad)


def test_second_candidate_includes_first_change_and_records_parent_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    job.git("init", "--quiet")
    job.git("config", "user.name", "Test")
    job.git("config", "user.email", "test@example.invalid")
    job.git("remote", "add", "origin", str(tmp_path))
    job.git("commit", "--allow-empty", "-m", "base")
    base = job.git("rev-parse", "HEAD")

    def change(n: int, path: str) -> str:
        job.git("switch", "--detach", base)
        Path(path).write_text("yes", encoding="utf-8")
        job.git("add", path)
        job.git("commit", "-m", path)
        tip = job.git("rev-parse", "HEAD")
        job.git("update-ref", f"refs/pull/{n}/head", tip)
        return tip

    feature = change(1, "upload")
    dependency = change(2, "binary")
    output, summary = tmp_path / "output", tmp_path / "summary"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    job.prepare(base, f"1:{feature} 2:{dependency}")
    tip = output.read_text(encoding="utf-8").strip().removeprefix("commit=")
    assert job.git("ls-tree", "--name-only", tip).splitlines() == ["binary", "upload"]
    evidence = summary.read_text(encoding="utf-8")
    assert base in evidence and feature in evidence and dependency in evidence
    assert job.git("rev-parse", f"{feature}^{{tree}}") in evidence
    assert job.git("rev-parse", f"{tip}^{{tree}}") in evidence
    first = job.git("rev-parse", f"{tip}^1^{{tree}}")
    assert f"- Candidate #1: `{first}`\n- Candidate #2: `" in evidence
    assert job.git("rev-parse", "HEAD") == dependency
    with pytest.raises(ValueError, match="changed"):
        job.prepare(base, f"1:{dependency}")


@pytest.mark.parametrize(
    ("files", "changed", "needed"),
    [
        ([{"filename": "office-agent/src/coscribe/web/routes/files.py"}], 1, True),
        ([{"filename": "docs/a.md", "previous_filename": FRONTEND}], 1, True),
        ([{"filename": "office-agent/packages/coscribe-pdf/src/x.py"}], 1, False),
        ([{"filename": "docs/a.md"}], 3001, True),
    ],
)
def test_browser_tests_run_for_what_they_cover_and_for_what_cannot_be_listed(
    files: list[dict[str, str]], changed: int, needed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "check_output", lambda args: json.dumps(files).encode())
    assert job.needs_e2e(7, changed) is needed


def test_full_prefix_is_opt_in_and_never_replaces_the_selected_checks() -> None:
    caller, callee = _load("merge-candidate.yml"), _load("candidate.yml")
    dispatch = caller["on"]["workflow_dispatch"]["inputs"]
    assert set(dispatch) == {"pulls", "separately", "full_prefix"}
    for name in ("separately", "full_prefix"):
        assert dispatch[name]["type"] == "boolean" and dispatch[name]["default"] is False
    inputs = callee["on"]["workflow_call"]["inputs"]
    assert inputs["full_prefix"] == {"type": "boolean", "default": False}
    assert inputs["plan"] == {"type": "string", "default": ""}

    assert set(caller["jobs"]) == {"plan", "candidate"}
    plan, candidate = caller["jobs"]["plan"], caller["jobs"]["candidate"]
    assert plan["steps"][-1]["if"] == "inputs.full_prefix"
    assert plan["outputs"]["batch"] == "${{ steps.plan.outputs.batch }}"
    assert plan["outputs"]["plans"] == "${{ steps.prefixes.outputs.plans }}"
    assert candidate["needs"] == "plan" and "if" not in candidate
    assert candidate["uses"] == "./.github/workflows/candidate.yml"
    assert candidate["strategy"] == {
        "fail-fast": False,
        "matrix": {"include": "${{ fromJSON(needs.plan.outputs.batch) }}"},
    }
    assert candidate["with"] == {
        "through": "${{ matrix.through }}",
        "heads": "${{ matrix.heads }}",
        "e2e": "${{ matrix.e2e }}",
        "report": "${{ matrix.report }}",
        "full_prefix": "${{ inputs.full_prefix }}",
        "plan": (
            "${{ inputs.full_prefix && fromJSON(needs.plan.outputs.plans)[matrix.through] || '' }}"
        ),
    }

    jobs = callee["jobs"]
    assert set(jobs) == {"linux", "windows", "e2e", "full", "report"}
    assert all(
        "if" not in jobs[name] and "needs" not in jobs[name] for name in ("linux", "windows")
    )
    assert jobs["linux"]["timeout-minutes"] == 30 and jobs["report"]["timeout-minutes"] == 5
    assert jobs["e2e"]["if"] == "inputs.e2e" and "needs" not in jobs["e2e"]
    assert all(
        set(jobs[name].get("permissions", callee["permissions"]).values()) == {"read"}
        for name in ("linux", "windows", "e2e")
    )
    pins = {"through": "${{ inputs.through }}", "heads": "${{ inputs.heads }}"}
    for name in ("windows", "e2e"):
        assert jobs[name]["uses"] == f"./.github/workflows/{name}.yml"
        assert jobs[name]["with"] == pins
    assert jobs["full"] == {
        "if": "inputs.full_prefix",
        "uses": "./.github/workflows/office-agent-ci.yml",
        "permissions": {"actions": "read", "contents": "read", "pull-requests": "read"},
        "with": {**pins, "plan": "${{ inputs.plan }}"},
    }
    assert jobs["report"]["needs"] == ["linux", "windows", "e2e", "full"]
    assert jobs["report"]["permissions"] == {"statuses": "write"}
    # Guard both the root dispatch and its forwarded flag. An omitted plan or
    # any non-success result must reach the existing reporter as a failure.
    env = jobs["report"]["steps"][0]["env"]
    assert " ".join(env["LINUX"].split()) == (
        "${{ (inputs.full_prefix || github.event.inputs.full_prefix == 'true') "
        "&& (!inputs.full_prefix || !inputs.plan || needs.full.result != 'success') "
        "&& 'failure' || needs.linux.result }}"
    )
    assert env["WINDOWS"] == "${{ needs.windows.result }}"
    assert env["E2E"] == "${{ needs.e2e.result }}" and env["E2E_NEEDED"] == "${{ inputs.e2e }}"


def test_dispatch_only_emits_complete_ordered_main_plans(
    prefix_checkout: tuple[str, str, list[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Run the workflow's actual Python on local refs. Stub only the PR API."""
    base, heads, plans = prefix_checkout
    step = _load("merge-candidate.yml")["jobs"]["plan"]["steps"][-1]
    assert step["id"] == "prefixes" and step["env"]["BATCH"] == "${{ steps.plan.outputs.batch }}"
    command, source = step["run"].split("\n", 1)
    assert command == """python3 -I -B - >> "$GITHUB_OUTPUT" <<'PY'"""
    script = tmp_path / "plan.py"
    script.write_text(source.removesuffix("PY\n"), encoding="utf-8")
    pins = dict(pair.split(":") for pair in heads.split())
    batch = [
        {"through": n, "heads": " ".join(heads.split()[:i]), "report": pins[n]}
        for i, n in enumerate(pins, 1)
    ]
    original = subprocess.check_output

    def local(args: list[str], **kwargs: Any) -> bytes | str:
        if args[0] != "gh":
            return original(args, **kwargs)
        n = args[-1].rsplit("/", 1)[1]
        assert args == ["gh", "api", f"repos/OICWS/Coscribe/pulls/{n}"]
        head = {"sha": pins[n], "repo": {"full_name": "OICWS/Coscribe"}}
        return json.dumps(
            {"number": int(n), "state": "open", "base": {"ref": "main"}, "head": head}
        ).encode()

    monkeypatch.setattr(subprocess, "check_output", local)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setenv("BATCH", json.dumps(batch))
    runpy.run_path(str(script))
    key, _, output = capsys.readouterr().out.partition("=")
    assert key == "plans" and json.loads(output) == dict(zip(pins, plans, strict=True))

    for key, value in (
        ("GITHUB_RUN_ATTEMPT", "2"),
        ("GITHUB_WORKFLOW_REF", "other"),
        ("GITHUB_WORKFLOW_SHA", "0" * 40),
        ("BATCH", json.dumps(batch[1:])),
        ("BATCH", json.dumps(batch[::-1])),
        ("BATCH", json.dumps([dict(batch[0], heads=heads), batch[1]])),
        ("BATCH", json.dumps([dict(batch[0], report=base), batch[1]])),
    ):
        with monkeypatch.context() as m, pytest.raises(ValueError):
            m.setenv(key, value)
            runpy.run_path(str(script))
    event = Path(os.environ["GITHUB_EVENT_PATH"])
    inputs = json.loads(event.read_bytes())["inputs"]
    for change in (dict(separately="false"), dict(full_prefix="false"), dict(pulls="1 9")):
        event.write_text(json.dumps({"inputs": {**inputs, **change}}), encoding="utf-8")
        with pytest.raises(ValueError):
            runpy.run_path(str(script))
    event.write_text(json.dumps({"inputs": inputs}), encoding="utf-8")
    pins["1"] = base
    with pytest.raises(ValueError, match="changed"):
        runpy.run_path(str(script))
    assert capsys.readouterr().out == ""


def test_pull_request_code_never_runs_with_a_token_that_can_write() -> None:
    caller = _load("merge-candidate.yml")
    assert list(caller["on"]) == ["workflow_dispatch"]
    assert caller["jobs"]["plan"]["if"] == "github.ref == 'refs/heads/main'"
    assert set(caller["permissions"].values()) == {"read"}
    jobs = _load("candidate.yml")["jobs"]
    writers = [
        name for name, body in jobs.items() if "write" in body.get("permissions", {}).values()
    ]
    assert writers == ["report"]
    assert all("uses" not in step for step in jobs["report"]["steps"])
    text = (WORKFLOWS / "candidate.yml").read_text(encoding="utf-8")
    assert text.count("persist-credentials: false") == text.count("actions/checkout@")
    checks = text.split("Select tests for the entire prefix", 1)[1].split("  windows:", 1)[0]
    assert "GH_TOKEN" not in checks and "github.token" not in checks
    assert "scripts/ci_scope.py --tests" in checks and "bash scripts/check.sh" in checks


def _report(tmp_path: Path, **results: str) -> tuple[int, str]:
    """Run the report step with a `gh` that writes down what it was asked to post."""
    step = _load("candidate.yml")["jobs"]["report"]["steps"][0]["run"]
    done = subprocess.run(
        ["bash", "-c", 'gh() { printf "%s\\n" "$@"; }\n' + step],
        env={"PATH": "/usr/bin:/bin", "REPORT": "aaa bbb", "GITHUB_SHA": "c" * 40, **results},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout


@pytest.mark.skipif(not Path("/bin/bash").exists(), reason="the step runs on a Linux runner")
@pytest.mark.parametrize(
    ("needed", "linux", "windows", "e2e", "passed"),
    [
        ("true", "success", "success", "success", True),
        ("false", "success", "success", "skipped", True),
        ("true", "success", "success", "skipped", False),
        ("true", "success", "success", "failure", False),
        ("false", "success", "skipped", "skipped", False),
        ("false", "failure", "success", "skipped", False),
        ("false", "", "success", "skipped", False),
        ("false", "skipped", "success", "skipped", False),
        ("false", "cancelled", "success", "skipped", False),
        ("false", "unknown", "success", "skipped", False),
        ("false", "success", "cancelled", "skipped", False),
    ],
)
def test_only_a_complete_run_reports_success_on_every_head(
    needed: str, linux: str, windows: str, e2e: str, passed: bool, tmp_path: Path
) -> None:
    code, posted = _report(tmp_path, E2E_NEEDED=needed, LINUX=linux, WINDOWS=windows, E2E=e2e)
    assert (code == 0) is passed
    assert f"state={'success' if passed else 'failure'}\n" in posted
    assert "context=full-checks\n" in posted and "/statuses/aaa\n" in posted
    assert "/statuses/bbb\n" in posted


def test_a_cancelled_candidate_reports_nothing() -> None:
    assert _load("candidate.yml")["jobs"]["report"]["if"] == "${{ !cancelled() }}"


@pytest.mark.parametrize("name", ["windows.yml", "e2e.yml"])
def test_the_slow_checks_test_the_candidate_and_save_no_cache_from_it(name: str) -> None:
    workflow = _load(name)
    assert "inputs.through" in workflow["concurrency"]["group"]
    for body in workflow["jobs"].values():
        # A group without `through` would let one candidate of a batch cancel another's job.
        assert "concurrency" not in body
        steps = body["steps"]
        if not any("actions/checkout@" in step.get("uses", "") for step in steps):
            continue
        assert any(step.get("uses") == "./.github/actions/candidate" for step in steps)
        for step in steps:
            assert "!inputs.heads" in step.get("with", {}).get("cache", "!inputs.heads")
            if "setup-uv@" in step.get("uses", ""):
                assert step["with"]["enable-cache"] == "${{ !inputs.heads }}"


@pytest.mark.parametrize("name", ["windows.yml", "e2e.yml"])
def test_a_push_does_not_start_the_slow_checks(name: str) -> None:
    assert "pull_request" not in _load(name)["on"]
