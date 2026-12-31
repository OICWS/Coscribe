"""Run the script entry point with a local, allowlisted gh substitute."""

import json
import runpy
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
REPO = "OICWS/Coscribe"
JOBS = {
    "office-agent-ci": ["test"],
    "pr-text": ["loosened", "signature-lines", "independent-review"],
    "pr-tests": ["fails-before"],
}
PULL = "pulls/17"
COMMENTS = "issues/17/comments?per_page=100"
RUNS = f"actions/runs?event=pull_request&head_sha={SHA}&per_page=100"
RULES = "rules/branches/main?per_page=100"
BOT = {"id": 42, "login": "github-actions[bot]", "type": "Bot"}


def jobs(i):
    return f"actions/runs/{i}/jobs?filter=latest&per_page=100"


@pytest.fixture
def sample():
    repo = {"id": 2, "full_name": REPO, "default_branch": "main"}
    head = {"repo": repo, "sha": SHA, "ref": "ci/private-topic"}
    base = {"repo": repo, "sha": "b" * 40, "ref": "main"}
    link = {"head": head, "base": base, "number": 17}
    pr = dict(
        link,
        state="open",
        draft=False,
        user={"type": "User", "login": "OICWS"},
        labels=[],
        comments=0,
    )
    names = ["full-checks", *sum(JOBS.values(), [])]
    rules = [{"context": n, "integration_id": 15368} for n in names]
    data = {
        PULL: pr,
        COMMENTS: [],
        RULES: [
            {"type": "required_status_checks", "parameters": {"required_status_checks": rules}}
        ],
    }
    runs = []
    for i, (path, checks) in enumerate(JOBS.items(), 1):
        done = dict(status="completed", conclusion="success", run_attempt=1, head_sha=SHA)
        runs.append(
            dict(
                done,
                id=i,
                run_number=5,
                event="pull_request",
                head_repository=repo,
                head_branch=head["ref"],
                pull_requests=[link],
                path=f".github/workflows/{path}.yml",
            )
        )
        data[jobs(i)] = {
            "total_count": len(checks),
            "jobs": [
                dict(done, id=i * 10 + j, run_id=i, name=name) for j, name in enumerate(checks)
            ],
        }
    data[RUNS] = {"total_count": 3, "workflow_runs": runs}
    event = dict(action="completed", repository=repo, workflow_run=runs[0])
    return json.loads(json.dumps([event, data]))


@pytest.fixture
def invoke(tmp_path, sample, monkeypatch, capsys):
    event, data = sample
    source = tmp_path / "event"
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(source))

    def run(refresh=None, **late):
        writes = []
        seen = set()

        def gh(args, *, capture_output, timeout, check, input):
            assert capture_output and check and timeout > 0
            assert args[:4] == ["gh", "api", "--hostname", "github.com"]
            assert args[4].startswith(f"repos/{REPO}/")
            path = args[4].removeprefix(f"repos/{REPO}/")
            if len(args) > 5:
                assert path == "issues/17/comments"
                assert args[5:] == ["--method", "POST", "--input", "-"]
                writes.append(json.loads(input))
                return subprocess.CompletedProcess(args, 0)
            assert input is None
            result = data[path]
            if path in seen:
                if path == PULL:
                    result = dict(result, **late)
                elif refresh:
                    result = refresh.get(path, result)
            seen.add(path)
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(result).encode())

        source.write_text(json.dumps(event), encoding="utf-8")
        monkeypatch.setattr(subprocess, "run", gh)
        runpy.run_path(str(ROOT / "office-agent/scripts/quick_notice.py"), run_name="__main__")
        assert capsys.readouterr() == ("", "")
        for record in writes:
            data[COMMENTS].append({"id": len(data[COMMENTS]) + 1, "user": BOT, **record})
            data[PULL]["comments"] += 1
        return writes

    return run


def expected(state):
    return [
        {
            "body": f"[CI] Quick checks changed to {state} on {SHA}. "
            "No release readiness or owner acceptance implied.\n"
            f"<!-- quick-notice:v1:{SHA}:{state} -->"
        }
    ]


def test_transitions(sample, invoke):
    event, data = sample
    runs = data[RUNS]["workflow_runs"]
    review = data[jobs(2)]["jobs"][-1]
    review["conclusion"] = runs[1]["conclusion"] = "failure"
    assert invoke() == []
    review["conclusion"] = runs[1]["conclusion"] = "success"
    data[COMMENTS].append({"user": data[PULL]["user"], **expected("passed")[0]})
    data[PULL]["comments"] = 1
    assert invoke() == expected("passed")
    for run in runs:
        event["workflow_run"] = run
        assert invoke() == []
    review["conclusion"] = runs[1]["conclusion"] = "failure"
    assert invoke() == expected("failed")
    assert invoke() == []
    review["conclusion"] = runs[1]["conclusion"] = "success"
    assert invoke() == expected("passed")


@pytest.mark.parametrize(
    "change",
    [
        {"draft": True},
        {"state": "closed"},
        {"labels": [{"name": "hold"}]},
        {"labels": [{"name": "needs-maintainer"}]},
        {"labels": [{"name": "parked"}]},
        {"user": BOT},
        {"user": {"type": "User", "login": "external"}},
        {"head": {"repo": {"full_name": "fork/repo"}}},
    ],
)
def test_ineligible(sample, invoke, change):
    sample[1][PULL].update(change)
    assert invoke() == []


@pytest.mark.parametrize(
    "change",
    [
        {"pull_requests": []},
        {"event": "push"},
        {"event": "workflow_run"},
        {"path": ".github/workflows/quick-notice.yml"},
        {"head_sha": "f" * 40},
        {"head_repository": {"id": 7}},
    ],
)
def test_ignored_event(sample, invoke, change):
    sample[0]["workflow_run"].update(change)
    assert invoke() == []


def test_incomplete_or_changed(sample, invoke):
    _, data = sample
    assert invoke(labels=[{"name": "hold"}]) == []
    assert invoke(head=dict(data[PULL]["head"], sha="c" * 40)) == []
    assert invoke(base=dict(data[PULL]["base"], ref="other")) == []
    job = data[jobs(1)]["jobs"][0]
    job["conclusion"] = "skipped"
    assert invoke() == []
    job["conclusion"] = "success"
    page = data[RUNS]
    runs = page["workflow_runs"]
    runs.append(dict(runs[0], run_number=6, status="queued"))
    assert invoke() == []
    page["total_count"] = 4
    assert invoke() == []
    runs[-1].update(run_number=4, conclusion="cancelled", status="completed")
    runs[1]["pull_requests"] *= 2
    assert invoke() == []
    runs[1]["pull_requests"].pop()
    data[RULES][0]["parameters"]["required_status_checks"].pop()
    assert invoke() == []


def test_refresh_rules_and_jobs(sample, invoke):
    _, data = sample
    assert invoke(refresh={RULES: []}) == []
    assert invoke(refresh={RULES: [dict(data[RULES][0], ruleset_id=9)]}) == []
    job = data[jobs(1)]["jobs"][0]
    for change in ({"id": 55}, {"status": "queued"}, {"conclusion": "failure"}):
        assert invoke(refresh={jobs(1): {"total_count": 1, "jobs": [dict(job, **change)]}}) == []


def test_refresh_marker_and_hold(sample, invoke):
    _, data = sample
    previous = {"id": 7, "user": BOT, **expected("failed")[0]}
    data[COMMENTS] = [previous]
    data[PULL]["comments"] = 1
    for change in (expected("passed")[0], {"user": dict(BOT, id=22)}, {"id": 8}, {"body": ""}):
        assert invoke(refresh={COMMENTS: [dict(previous, **change)]}) == []
    for label in ("HOLD", "parked", "needs-maintainer"):
        assert invoke(labels=[{"name": label}]) == []
    assert invoke(draft=True) == []
    assert invoke(state="closed") == []
    assert invoke() == expected("passed")
    assert invoke() == []


def test_trigger_and_authority():
    directory = ROOT / ".github/workflows"
    workflow = yaml.safe_load((directory / "quick-notice.yml").read_bytes())
    names = [yaml.safe_load((directory / f"{slug}.yml").read_bytes())["name"] for slug in JOBS]
    assert workflow["on"] == {"workflow_run": {"workflows": names, "types": ["completed"]}}
    assert workflow["permissions"] == {}
    (job,) = workflow["jobs"].values()
    assert job["permissions"] == {"contents": "read", "actions": "read", "pull-requests": "write"}
    assert job["concurrency"]["cancel-in-progress"] is False
    checkout, step = job["steps"]
    assert checkout["with"]["ref"] == "${{ github.sha }}"
    assert checkout["with"]["persist-credentials"] is False
    assert step == {
        "run": "python3 -I office-agent/scripts/quick_notice.py",
        "env": {"GH_TOKEN": "${{ github.token }}"},
    }


@pytest.mark.parametrize(
    ("status", "conclusion"),
    [
        ("completed", "cancelled"),
        ("queued", None),
        ("in_progress", None),
        ("completed", "failure"),
        ("completed", None),
    ],
)
def test_higher_number_pr_text_run(sample, invoke, status, conclusion):
    event, data = sample
    page = data[RUNS]
    survivor = page["workflow_runs"][1]
    newer = dict(survivor, id=4, run_number=6, status=status, conclusion=conclusion)
    page["workflow_runs"].insert(0, newer)
    page["total_count"] += 1
    event["workflow_run"] = survivor
    if conclusion == "failure":
        failed = [dict(job, id=job["id"] + 20, run_id=4) for job in data[jobs(2)]["jobs"]]
        failed[0]["conclusion"] = "failure"
        data[jobs(4)] = {"total_count": len(failed), "jobs": failed}
    if conclusion == "cancelled":
        assert invoke() == expected("passed")
        event["workflow_run"] = newer
        assert invoke() == []
    else:
        assert invoke() == []


@pytest.mark.parametrize("ambiguous", [True, False])
def test_cancelled_without_proven_survivor(sample, invoke, ambiguous):
    page = sample[1][RUNS]
    run = page["workflow_runs"][1]
    if ambiguous:
        duplicate = dict(run, id=4, run_number=6, conclusion="cancelled", pull_requests=[])
        page["workflow_runs"].append(duplicate)
        page["total_count"] += 1
    else:
        run["conclusion"] = "cancelled"
    assert invoke() == []
