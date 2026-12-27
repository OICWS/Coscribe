"""Exercise the dormant entry without GitHub, credentials or a real CI dispatch."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

from scripts import prefix_ci as ci

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load((ROOT / ci.WORKFLOW).read_bytes())
git = ci.git


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str, list[str]]:
    local = tmp_path / "checkout"
    local.mkdir()
    monkeypatch.chdir(local)
    git("init", "--quiet")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("remote", "add", "origin", str(local))
    for source in ci.INPUTS:
        file = Path(source)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source, encoding="utf-8")
        git("add", source)
    git("commit", "-m", "base")
    base = git("rev-parse", "HEAD")
    git("switch", "--detach", base)
    git("update-ref", "refs/heads/main", base)

    heads = []
    for n in ("9", "1"):
        git("switch", "--detach", base)
        path = Path(f"office-agent/src/coscribe/n{n}.py")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(f"value = {n}\n", encoding="utf-8")
        git("add", path.as_posix())
        git("commit", "-qm", n)
        sha = git("rev-parse", "HEAD")
        git("update-ref", f"refs/pull/{n}/head", sha)
        heads.append(f"{n}:{sha}")
    git("switch", "--detach", base)
    ordered = " ".join(heads)
    _, plans = ci.plans(base, ordered, "7")
    event = tmp_path / "event"
    event.write_text(
        json.dumps({"inputs": {"pulls": "9 1", "full_prefix": "true", "separately": "true"}}),
        encoding="utf-8",
    )
    values = {
        "GITHUB_REPOSITORY": ci.REPO,
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_SHA": base,
        "GITHUB_JOB": "test",
        "GITHUB_WORKFLOW_REF": ci.CALLER,
        "GITHUB_WORKFLOW_SHA": base,
        "GITHUB_EVENT_PATH": str(event),
        "GITHUB_RUN_ID": "7",
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_OUTPUT": str(tmp_path / "outputs"),
        "RUNNER_TEMP": str(tmp_path),
        "PREFIX_HEADS": ordered,
        "PREFIX_THROUGH": "1",
        "PREFIX_PLAN": plans[-1],
        "PREFIX_JOB": json.dumps(
            dict(
                workflow_repository=ci.REPO,
                workflow_sha=base,
                workflow_file_path=ci.WORKFLOW,
                check_run_id=42,
            )
        ),
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return base, ordered, plans


def test_preparation_uses_the_pinned_chain_before_switching(
    checkout: tuple[str, str, list[str]],
    tmp_path: Path,
) -> None:
    base, heads, plans = checkout
    subprocess.run([sys.executable, "-I", "-B", str(Path(ci.__file__))], check=True)
    result = dict(i.split("=") for i in (tmp_path / "outputs").read_text().splitlines())
    tip = result["commit"]
    assert git("rev-parse", "HEAD") == base
    assert json.loads(plans[1])["trees"] == [
        git("rev-parse", base + "^{tree}"),
        git("rev-parse", tip + "^^{tree}"),
        result["tree"],
    ]
    assert git("rev-parse", tip + "^{tree}") == result["tree"]
    assert json.loads(plans[1])["inputs"] == {
        path: git("rev-parse", f"{base}:{path}") for path in ci.INPUTS
    }
    assert git("diff", "--name-only", base, tip).splitlines() == [
        "office-agent/src/coscribe/n1.py",
        "office-agent/src/coscribe/n9.py",
    ]
    assert (tmp_path / "prefix.json").read_bytes() == ci.receipt(plans[1], "test", 42)
    assert json.loads(plans[0])["heads"] == heads.split()[0]


def test_misbound_checkout_fails_before_result(
    checkout: tuple[str, str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    base, heads, plans = checkout
    row = json.loads(plans[1])
    for key, value in (
        ("GITHUB_RUN_ATTEMPT", "2"),
        ("GITHUB_WORKFLOW_REF", "foreign"),
        ("GITHUB_WORKFLOW_SHA", "1" * 40),
        ("GITHUB_SHA", "2" * 40),
        ("GITHUB_RUN_ID", "8"),
        ("GITHUB_EVENT_NAME", "pull_request"),
        ("GITHUB_JOB", "unknown"),
        ("PREFIX_HEADS", " ".join(reversed(heads.split()))),
        ("PREFIX_THROUGH", "9"),
        ("PREFIX_PLAN", ci.encode(dict(row, inputs={}))),
        ("PREFIX_PLAN", ci.encode(dict(row, trees=["0" * 40, *row["trees"][1:]]))),
        ("PREFIX_PLAN", ci.encode(dict(row, trees=[row["trees"][0], "0" * 40, row["trees"][2]]))),
        ("PREFIX_PLAN", ci.encode(dict(row, trees=[*row["trees"][:-1], "0" * 40]))),
        ("PREFIX_JOB", json.dumps(dict(workflow_sha=base, workflow_file_path="other.yml"))),
    ):
        with monkeypatch.context() as m, pytest.raises(ValueError):
            m.setenv(key, value)
            ci.prepare()
    event = tmp_path / "event"
    original = event.read_bytes()
    for change in (dict(full_prefix="false"), dict(separately="false"), dict(pulls="1 9")):
        event.write_text(
            json.dumps({"inputs": {**json.loads(original)["inputs"], **change}}), encoding="utf-8"
        )
        with pytest.raises(ValueError, match="dispatch order"):
            ci.prepare()
    event.write_bytes(original)
    git("update-ref", "refs/heads/main", heads.split()[0].split(":")[1])
    with pytest.raises(ValueError, match="moved"):
        ci.prepare()
    git("update-ref", "refs/pull/1/head", base)
    with pytest.raises(ValueError, match="changed"):
        ci.prepare()
    assert not (tmp_path / "prefix.json").exists() and not (tmp_path / "outputs").exists()


def test_control_path_even_if_later_reverted(checkout: tuple[str, str, list[str]]) -> None:
    base, _, _ = checkout
    file = Path(".github/actions/openxml-check/action.yml")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("edited", encoding="utf-8")
    git("add", file.as_posix())
    git("commit", "-qm", "change action")
    first = git("rev-parse", "HEAD")
    git("revert", "--no-edit", first)
    second = git("rev-parse", "HEAD")
    assert git("rev-parse", second + "^{tree}") == git("rev-parse", base + "^{tree}")
    with pytest.raises(ValueError, match="unsupported"):
        ci.plans(base, f"9:{first} 1:{second}", "7")


@pytest.mark.parametrize(
    "path",
    [
        "office-agent/src/.gitattributes",
        "office-agent/frontend/src/package.json",
        "office-agent/scripts/check.sh",
        "office-agent/tests/test_selection_audit.py",
        "office-agent/tests/test_prefix_ci.py",
        "office-agent/tests/test_unclassified.py",
        "office-agent/uv.lock",
    ],
)
def test_policy_inputs_are_never_taken_from_a_prefix(
    path: str, checkout: tuple[str, str, list[str]]
) -> None:
    base, _, _ = checkout
    file = Path(path)
    file.parent.mkdir(exist_ok=True, parents=True)
    file.write_text("edited", encoding="utf-8")
    git("add", path)
    with pytest.raises(ValueError, match="unsupported"):
        ci.check_changes(base, git("write-tree"))


@pytest.mark.parametrize(
    "path",
    [
        "test_mutation_changes.py",
        "test_flaky_policy.py",
        "test_mcp_release_version.py",
        "test_locked_installs.py",
        "test_linux_shards.py",
        "test_merge_train.py",
        "test_merge_hold.py",
        "test_workflow_concurrency.py",
        "test_screenshots.py",
        "test_strip_footer.py",
        "test_wire_ts.py",
        "test_pptx_boundary.py",
        "test_edit_check_mutations.py",
        "test_tool_schema_snapshot.py",
        "test_loosened.py",
        "web/test_future_policy.py",
        "unclassified/test_example.py",
    ],
)
def test_a_preexisting_control_test_cannot_be_changed_in_a_prefix(
    path: str, checkout: tuple[str, str, list[str]]
) -> None:
    file = Path("office-agent/tests") / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("before", encoding="utf-8")
    git("add", file.as_posix())
    parent = git("write-tree")
    file.write_text("after", encoding="utf-8")
    git("add", file.as_posix())
    with pytest.raises(ValueError, match="unsupported"):
        ci.check_changes(parent, git("write-tree"))


def test_existing_product_test_edits_remain_eligible_but_deletions_do_not(
    checkout: tuple[str, str, list[str]],
) -> None:
    base, _, _ = checkout
    file = Path("office-agent/tests/test_xlsx_patch.py")
    file.parent.mkdir(parents=True)
    file.write_text("before", encoding="utf-8")
    git("add", file.as_posix())
    parent = git("write-tree")
    file.write_text("after", encoding="utf-8")
    git("add", file.as_posix())
    ci.check_changes(parent, git("write-tree"))
    with pytest.raises(ValueError, match="unsupported"):
        ci.check_changes(parent, base)


def _archive(raw: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("prefix.json", raw)
    return out.getvalue()


def test_each_predecessor_and_lane_requires_its_own_authenticated_evidence(
    checkout: tuple[str, str, list[str]],
) -> None:
    base, heads, plans = checkout
    run = dict(
        id=7,
        repository={"full_name": ci.REPO},
        head_sha=base,
        head_branch="main",
        event="workflow_dispatch",
        status="completed",
        conclusion="success",
        run_attempt=1,
        path=".github/workflows/merge-candidate.yml",
    )
    evidence = []
    for n, plan in zip(["9", "1"], plans, strict=True):
        for lane, commands in ci.LANES.items():
            check = len(evidence) + 1
            blob = _archive(ci.receipt(plan, lane, check))
            steps = [
                dict(name=s, conclusion="success")
                for s in (
                    "Require the main candidate caller",
                    "Verify cumulative trees on trusted main",
                    "Check out the verified prefix",
                    "Save the prefix checkout identity",
                    *commands,
                )
            ]
            job = dict(
                run_id=7,
                head_sha=base,
                run_attempt=1,
                status="completed",
                conclusion="success",
                check_run_url=f"https://api.github.com/repos/OICWS/Coscribe/check-runs/{check}",
                steps=steps,
            )
            artifact = dict(
                name=f"prefix-7-1-{n}-{lane}",
                workflow_run=run,
                id=check + 100,
                expired=False,
                digest="sha256:" + hashlib.sha256(blob).hexdigest(),
            )
            evidence.append((job, artifact, blob))
    assert ci.verify_batch(base, heads, 7, run, list(reversed(evidence))) is None
    with pytest.raises(ValueError, match="wrong candidate"):
        ci.verify_batch(base, heads, 8, run, evidence)
    job, artifact, blob = evidence[0]
    altered = _archive(ci.receipt(plans[1], "test", 1))
    faults = [
        evidence[1:],
        evidence[3:],
        evidence[:-1],
        evidence + evidence[:1],
        [(job, artifact, blob + b"extra"), *evidence[1:]],
        [
            (job, dict(artifact, digest="sha256:" + hashlib.sha256(altered).hexdigest()), altered),
            *evidence[1:],
        ],
        [(job, dict(artifact, expired=True), blob), *evidence[1:]],
        [(job, dict(artifact, id=102), blob), *evidence[1:]],
        [(dict(job, steps=job["steps"][:-1]), artifact, blob), *evidence[1:]],
        [(dict(job, steps=job["steps"] * 2), artifact, blob), *evidence[1:]],
        [(dict(job, steps=job["steps"][::-1]), artifact, blob), *evidence[1:]],
        [(dict(job, run_attempt=2), artifact, blob), *evidence[1:]],
        [(dict(job, run_id=8), artifact, blob), *evidence[1:]],
    ]
    for value in ("failure", "cancelled", "skipped", "unknown"):
        faults.append([(dict(job, conclusion=value), artifact, blob), *evidence[1:]])
    for fault in faults:
        with pytest.raises(ValueError):
            ci.verify_batch(base, heads, 7, run, fault)
    for change in (dict(path=ci.WORKFLOW), dict(conclusion="cancelled"), dict(run_attempt=2)):
        with pytest.raises(ValueError, match="wrong candidate"):
            ci.verify_batch(base, heads, 7, dict(run, **change), evidence)
    git("update-ref", "refs/pull/9/head", base)
    with pytest.raises(ValueError, match="moved"):
        ci.verify_batch(base, heads, 7, run, evidence)


def test_only_the_dormant_entry_needs_a_plan_and_isolates_shared_caches() -> None:
    assert set(WORKFLOW["on"]) == {"workflow_call", "pull_request", "schedule", "push"}
    assert WORKFLOW["on"]["workflow_call"]["inputs"] == {
        k: {"type": "string", "required": True} for k in ("plan", "through", "heads")
    }
    assert set(WORKFLOW["jobs"]) == set(ci.LANES)
    assert "inputs.through" in WORKFLOW["concurrency"]["group"]
    assert "github.run_attempt" in WORKFLOW["concurrency"]["group"]
    for job in WORKFLOW["jobs"].values():
        assert set(job.get("permissions", WORKFLOW["permissions"]).values()) == {"read"}
        caller, checkout, prepare, switch, receipt, *rest = job["steps"]
        assert "GITHUB_WORKFLOW_REF" in caller["run"]
        assert caller["if"] in " ".join(WORKFLOW["concurrency"]["group"].split())
        assert (
            checkout["with"]["persist-credentials"]
            == "${{ github.event_name != 'workflow_dispatch' }}"
        )
        assert (
            prepare["if"]
            == switch["if"]
            == receipt["if"]
            == "github.event_name == 'workflow_dispatch'"
        )
        assert "-I -B office-agent/scripts/prefix_ci.py" in prepare["run"]
        assert "GH_TOKEN" in prepare["env"] and "GH_TOKEN" not in str([switch, receipt])
        assert "git switch --detach" in switch["run"]
        assert receipt["uses"] == "actions/upload-artifact@v4"
        for step in rest:
            params = step.get("with", {})
            if "cache" in params:
                assert "github.event_name != 'workflow_dispatch'" in params["cache"]
            if "setup-uv@" in step.get("uses", ""):
                assert "&& 'false' || 'auto'" in params["enable-cache"]
    action = yaml.safe_load((ROOT / ".github/actions/openxml-check/action.yml").read_bytes())
    assert action["inputs"]["cache"]["default"] == "true"
    assert action["runs"]["steps"][-1]["if"] == "inputs.cache == 'true'"


def test_only_one_native_draft_event_can_expand_the_test_lane() -> None:
    """A skipped extra job would still change the authenticated prefix job inventory."""
    jobs = WORKFLOW["jobs"]
    assert set(jobs) == set(ci.LANES)
    assert all("strategy" not in job for name, job in jobs.items() if name != "test")
    test = jobs["test"]
    assert test["name"] == "${{ matrix.lane }}"
    assert test["strategy"]["fail-fast"] is False
    assert set(test["strategy"]["matrix"]) == {"lane"}
    expression = " ".join(test["strategy"]["matrix"]["lane"].split())
    prefix = "${{ fromJSON( "
    suffix = """ && '["test","r-0","r-1","r-2"]' || '["test"]') }}"""
    assert expression.startswith(prefix) and expression.endswith(suffix)
    condition = expression.removeprefix(prefix).removesuffix(suffix)
    steps = {s["name"]: s for s in test["steps"] if "name" in s}
    bind = steps["Bind the comparison to the reviewed checkout"]
    pins = bind["env"]
    assert len(pins["PREVIOUS"]) == len(pins["BASE"]) == 40
    assert condition == (
        "github.repository == 'OICWS/Coscribe' && "
        "github.event_name == 'pull_request' && github.event.action == 'synchronize' && "
        "github.event.pull_request.number == 2023 && github.run_attempt == '1' && "
        "github.event.pull_request.head.repo.full_name == github.repository && "
        "github.event.pull_request.head.ref == 'ci/linux-pytest-pilot' && "
        "github.event.pull_request.base.ref == 'main' && "
        "github.workflow_ref == 'OICWS/Coscribe/.github/workflows/"
        "office-agent-ci.yml@refs/pull/2023/merge' && "
        f"github.event.before == '{pins['PREVIOUS']}' && "
        f"github.event.pull_request.base.sha == '{pins['BASE']}'"
    )
    for step in jobs["pdf-without-langgraph"]["steps"][-3:]:
        assert " ".join(step["if"].split()) == condition
    assert jobs["pdf-without-langgraph"]["needs"] == "test"
    assert bind["if"] == "strategy.job-total == 4"
    assert steps["Checks"]["run"] == "bash scripts/check.sh"
    assert steps["Checks"]["if"] == "matrix.lane == 'test' && steps.scope.outputs.scope != 'docs'"
    assert steps["Run the assigned diagnostic tests"]["if"] == "matrix.lane != 'test'"


def test_the_diagnostic_checks_the_union_after_the_normal_pdf_job() -> None:
    pdf = WORKFLOW["jobs"]["pdf-without-langgraph"]
    ordinary, download, combine, upload = pdf["steps"][-4:]
    assert ordinary["name"] == "Run the fixed PDF job without a graph executor"
    assert download["with"]["pattern"] == "linux-1-*"
    assert "continue-on-error" not in combine
    commands = [line.strip() for line in combine["run"].splitlines()]
    for command in (
        "python -m scripts.linux_shards combine",
        "python -m coverage report",
        "python -m coverage xml",
        "python scripts/pr_gates.py coverage diff-coverage.json",
    ):
        assert command in commands
    assert 'diff-cover coverage.xml --compare-branch="$BASE"' in combine["run"]
    assert upload["with"]["name"] == "combined-1"
    assert upload["with"]["if-no-files-found"] == "error"
