"""Normal Linux CI must account for every selected test before accepting coverage."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml
from coverage import CoverageData

from scripts import linux_shards as linux
from scripts.ci_scope import DOCS_TESTS

WORKFLOW = Path(__file__).parents[2] / ".github/workflows/office-agent-ci.yml"


def test_only_full_and_long_selected_runs_split() -> None:
    files = [f"tests/test_{i}.py" for i in range(200)]
    assert linux.route("docs", list(DOCS_TESTS)) == "docs"
    assert linux.route("selected", files[:-1]) == "short"
    assert linux.route("selected", files) == linux.route("full", []) == "long"
    for scope, tests in (("selected", []), ("full", files), ("docs", files), ("", [])):
        with pytest.raises(ValueError):
            linux.route(scope, tests)


def test_timings_only_change_ownership_and_missing_history_uses_node_counts(tmp_path: Path) -> None:
    files = [f"tests/test_{i}.py" for i in range(5)]
    nodes = [f"{f}::{n}" for i, f in enumerate(files) for n in range(i + 1)]
    fallback = linux.split(nodes, tmp_path)
    assert sorted(sum(fallback, [])) == files
    assert fallback[0] == [files[4]]
    report = tmp_path / "windows-junit.xml"
    report.write_text(
        '<testsuite><testcase classname="tests.test_0.C" time="40"/>'
        '<testcase classname="tests.test_4" time="5"/>'
        '<testcase classname="tests.test_3" time="4"/></testsuite>',
        encoding="utf-8",
    )
    actual = linux.split(nodes, tmp_path)
    assert actual == linux.split(nodes[::-1], tmp_path)
    assert actual[0] == [files[0]] and sorted(sum(actual, [])) == files
    report.write_text("<bad", encoding="utf-8")
    assert linux.split(nodes, tmp_path) == fallback
    with pytest.raises(ValueError):
        linux.split(nodes + nodes[:1], tmp_path)
    with pytest.raises(ValueError):
        linux.split(nodes[:2], tmp_path)


def test_the_required_job_rejects_incomplete_runs() -> None:
    jobs = yaml.safe_load(WORKFLOW.read_bytes())["jobs"]
    # Keep the existing shared caller and receipts intact during the offline trial.
    assert set(jobs) == {"test", "pdf-without-langgraph", "desktop"}
    commands = [step.get("run", "") for step in jobs["test"]["steps"]]
    assert "bash scripts/check.sh" in commands
    assert any("python scripts/pr_gates.py coverage" in cmd for cmd in commands)

    def green(**changes: str) -> bool:
        statuses = "REPORT DIFF CHECKS CHECK DOCS CHANGED SHARDS".split()
        env = dict(GITHUB_EVENT_NAME="pull_request", SCOPE="full", MODE="long")
        env.update(dict.fromkeys(statuses, "success"))
        try:
            linux.require_complete(env | changes)
        except ValueError:
            return False
        return True

    assert not green(GITHUB_EVENT_NAME="workflow_dispatch")
    short = dict(SCOPE="selected", MODE="short", SHARDS="skipped")
    docs = dict(SCOPE="docs", MODE="docs", SHARDS="skipped")
    assert green() and green(SCOPE="selected") and green(**short) and green(**docs)
    assert not green(SCOPE="") and not green(MODE="short") and not green(SCOPE="docs")
    assert green(GITHUB_EVENT_NAME="push", DIFF="skipped")
    for result in ("", "skipped", "failure", "cancelled"):
        assert not green(REPORT=result) and not green(DIFF=result)
        assert not green(SHARDS=result) and not green(CHECKS=result)
        assert not green(CHECK=result) and not green(**short, CHANGED=result)
        assert not green(**docs, DOCS=result)


@pytest.mark.parametrize("file", sorted(linux.REQUIRED))
def test_a_missing_dependency_cannot_turn_a_required_test_into_a_skip(file: str) -> None:
    node = f"{file}::test"
    with pytest.raises(ValueError, match="skipped"):
        linux.validate({"groups": [[file]], "nodes": [node]}, 0, {node: "skipped"})


def test_only_this_attempts_complete_raw_branch_data_can_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "head\ntree")
    for name, value in dict(
        GITHUB_SHA="head",
        BASE="base",
        GITHUB_RUN_ID="42",
        GITHUB_RUN_ATTEMPT="1",
        SCOPE="full",
        COSCRIBE_TESTS="",
    ).items():
        monkeypatch.setenv(name, value)
    source = tmp_path / "src/coscribe/example.py"
    source.parent.mkdir(parents=True)
    source.touch()
    root = tmp_path / "inputs"
    folder = root / "linux-1-plan"
    static = folder / "static"
    static.mkdir(parents=True)
    (static / "index.html").write_text("page", encoding="utf-8")
    (static / "app.js").write_text("app", encoding="utf-8")
    nodes = [f"{name}::case" for name in sorted(linux.REQUIRED)]
    plan = dict(
        identity=linux.identity(),
        assets=linux.assets(static),
        nodes=nodes,
        groups=linux.split(nodes, tmp_path),
    )
    manifest = folder / "plan.json"
    manifest.write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setenv("PLAN", linux.digest(manifest))
    for i, node in enumerate(nodes):
        part = root / f"linux-1-{i}"
        part.mkdir()
        data = part / "coverage.data"
        cov = CoverageData(basename=str(data))
        cov.add_arcs({str(source): [(1, i + 2)]})
        cov.write()
        receipt = dict(
            plan=linux.digest(manifest),
            shard=i,
            coverage=linux.digest(data),
            nodes={node: "passed"},
        )
        record = part / "result.json"
        record.write_text(json.dumps(receipt), encoding="utf-8")
    linux.combine(root)
    union = CoverageData()
    union.read()
    assert sorted(union.arcs(str(source)) or []) == [(1, 2), (1, 3), (1, 4)]
    for field in ("BASE", "GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "COSCRIBE_TESTS"):
        with monkeypatch.context() as stale, pytest.raises(ValueError):
            stale.setenv(field, "other")
            linux.combine(root)
    invalid: list[dict[str, object]] = [
        dict(shard=1),
        dict(plan="old"),
        dict(coverage="wrong"),
        dict(nodes={}),
        dict(nodes={nodes[2]: "failed"}),
        dict(nodes={nodes[0]: "passed"}),
    ]
    for bad in invalid:
        record.write_text(json.dumps(receipt | bad), encoding="utf-8")
        with pytest.raises(ValueError):
            linux.combine(root)
    record.write_text(json.dumps(receipt), encoding="utf-8")
    data.write_bytes(b"")
    with pytest.raises(ValueError):
        linux.combine(root)
    record.write_text(json.dumps(receipt | dict(coverage=linux.digest(data))), encoding="utf-8")
    with pytest.raises(ValueError, match="branch"):
        linux.combine(root)
    part.rename(tmp_path / "missing")
    with pytest.raises(ValueError, match="three shards"):
        linux.combine(root)
    (static / "app.js").write_text("altered", encoding="utf-8")
    with pytest.raises(ValueError, match="frontend"):
        linux.read_plan(folder)


def test_plan_cannot_omit_required_files_or_assign_one_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COSCRIBE_TESTS", "")
    files = sorted(linux.REQUIRED)
    ids = [f"{f}::case" for f in files]
    groups = [[f] for f in files]
    linux.check_inventory(dict(nodes=ids, groups=groups))
    for nodes, partitions in (
        (ids + ids[:1], groups),
        (ids, groups + groups[:1]),
        (ids, [files[:2], files[1:2], files[2:]]),
        (ids[1:], [[], *groups[1:]]),
        (["other.py::case", *ids[1:]], [["other.py"], *groups[1:]]),
    ):
        with pytest.raises(ValueError):
            linux.check_inventory(dict(nodes=nodes, groups=partitions))
    monkeypatch.setenv("COSCRIBE_TESTS", " ".join(files + ["tests/test_other.py"]))
    with pytest.raises(ValueError, match="Selection"):
        linux.check_inventory(dict(nodes=ids, groups=groups))


def test_all_four_workers_must_collect_the_exact_tests() -> None:
    seen = linux.Outcomes()
    seen.nodes = {"one": "passed", "two": "skipped"}
    seen.collections = {f"gw{i}": list(seen.nodes) for i in range(4)}
    seen.check_workers()
    for changed in ([], ["two", "one"], ["one"], ["one", "two", "two"]):
        seen.collections["gw3"] = changed
        with pytest.raises(ValueError, match="worker"):
            seen.check_workers()
    del seen.collections["gw3"]
    with pytest.raises(ValueError, match="worker"):
        seen.check_workers()


def test_receipts_reject_duplicate_keys(tmp_path: Path) -> None:
    data = tmp_path / "receipt.json"
    data.write_text('{"nodes": {"case": "failed", "case": "passed"}}', encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        linux.read_json(data)
