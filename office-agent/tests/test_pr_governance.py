"""Replay mutable GitHub inputs without credentials or network access."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts import pr_governance as gov
from scripts.pr_governance import Record

ROOT = Path(__file__).resolve().parents[2]
REPO = "org/example"


def page(*rows: Record) -> Record:
    return {"nodes": list(rows), "totalCount": len(rows)}


def tags(*names: str) -> Record:
    return page(*({"name": name} for name in names))


def task(n: int, owner: str = "codex", children: int = 0) -> Record:
    return dict(
        number=n,
        repository={"nameWithOwner": REPO},
        state="OPEN",
        labels=tags(owner),
        subIssuesSummary=dict(total=children, completed=0),
    )


@pytest.fixture
def pr(monkeypatch: pytest.MonkeyPatch) -> Record:
    current = dict(
        state="OPEN",
        author={"__typename": "User"},
        baseRefName="main",
        headRefOid="h",
        baseRefOid="b",
        baseRef={"target": {"oid": "b"}},
        body="## Issue\nCloses #1\nPart of #2\n## Area\nci\nOwner: Example",
        files=page({"path": "src/x.py"}),
        labels=tags("bug", "python"),
        closingIssuesReferences=page(task(1)),
        reviews=page(),
    )

    def api(
        cmd: list[str], *, input: bytes, **kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        request = json.loads(input)
        assert cmd == ["gh", "api", "graphql", "--input", "-"]
        assert request["variables"] == {"owner": "org", "name": "example", "pr": 9}
        assert request["query"].strip().startswith("query(")
        repo: Record = dict(
            nameWithOwner=REPO, defaultBranchRef={"name": "main"}, pullRequest=current
        )
        errors = []
        for key in re.findall(r"(i\d+): issueOrPullRequest", request["query"]):
            repo[key] = {"__typename": "Issue", "state": "CLOSED" if key == "i4" else "OPEN"}
            if key == "i3":
                repo[key] = {"__typename": "PullRequest"}
            if key == "i5":
                errors.append({"type": "NOT_FOUND", "path": ["repository", key]})
                repo[key] = None
        out = json.dumps({"data": {"repository": repo}, "errors": errors}).encode()
        return subprocess.CompletedProcess(cmd, int(bool(errors)), out)

    monkeypatch.setattr(subprocess, "run", api)
    return current


def rules(**kwargs: str) -> set[str]:
    return {f["rule"] for f in gov.report(REPO, 9, **kwargs)["findings"]}


def test_correction_keeps_the_umbrella_open(pr: Record) -> None:
    pr["closingIssuesReferences"] = page(task(2, "duet", 1))
    assert rules() == {"PARENT", "LINK", "EXTRA"}
    pr["closingIssuesReferences"] = page(task(1))
    report = gov.report(REPO, 9)
    assert report["status"] == "observed"
    assert report["declared"] == report["closing"] == [1]
    assert report["related"] == [2]


@pytest.mark.parametrize(
    ("issue", "expected"),
    [
        ("<!-- Closes #1 --> See #1", {"ISSUE"}),
        ("none: typo only", set()),
        ("none: small\nCloses #2", {"ISSUE", "LINK"}),
        ("Part of #2", {"PARTIAL"}),
        ("Part of org/EXAMPLE#2. Integration remains.", set()),
        ("Closes #2", {"LINK"}),
        ("Closes #3", {"TARGET", "LINK"}),
        ("Part of #4. More later.", {"TARGET"}),
        ("Closes #5", {"UNKNOWN"}),
        ("\n".join(f"Closes #{n}" for n in range(1, 17)), {"UNKNOWN"}),
        ("Closes #2147483648", {"TARGET"}),
        ("Closes elsewhere/repo#1", {"SCOPE"}),
    ],
)
def test_declarations(pr: Record, issue: str, expected: set[str]) -> None:
    pr.update(
        body="## Issue\n" + issue + "\n## Area\nOwner: Example",
        closingIssuesReferences=page(),
    )
    assert rules() == expected


def test_owner_comes_from_task_or_description_not_labels(pr: Record) -> None:
    for identity in ((), ("codex",), ("dots", "duet", "planner"), ("unregistered",)):
        pr["labels"] = tags("bug", "python", *identity)
        assert rules() == set()
        assert gov.report(REPO, 9)["contributor"] == "agent"
    pr["body"] = "## Issue\nCloses #1\nPart of #2\nTask: 49-3\n## Area\nci"
    assert rules() == set()
    pr["body"] = pr["body"].replace("Task: 49-3", "Task: M4")
    assert rules() == set()
    pr["body"] = pr["body"].replace("Task: M4\n", "")
    pr["labels"] = tags("bug", "python", "codex")
    assert rules() == {"OWNER"}
    pr["body"] += "\n<!-- Owner: hidden -->"
    assert rules() == {"OWNER"}
    pr["body"] += "\nOwner: Example"
    assert not rules()
    pr["body"] = pr["body"].replace("Owner: Example", "Fixes bug 17 in #2065")
    assert rules() == {"OWNER"}


def test_other_labels_and_policy_digest_remain_observed(
    pr: Record, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pr["labels"] = tags("codex", "duet")
    assert rules() == {"KIND", "TOPIC"}
    pr["labels"] = tags("third", "python")
    assert rules() == {"KIND"}
    before = gov.report(REPO, 9)
    registry = tmp_path / "pr_labels.toml"
    policy = gov.POLICY.read_text(encoding="utf-8").replace("kinds = [", 'kinds = ["third", ')
    registry.write_text(policy, encoding="utf-8")
    monkeypatch.setattr(gov, "POLICY", registry)
    after = gov.report(REPO, 9)
    assert not after["findings"] and after["policy"] != before["policy"]


def test_humans_and_bots_are_still_checked_for_parent_closures(pr: Record) -> None:
    pr["labels"] = tags("bug", "python")
    pr["body"] += "\r\nContributor: human\r\n"
    assert not rules()
    pr.update(
        author={"__typename": "Bot"},
        body="Bump",
        labels=tags(),
        closingIssuesReferences=page(task(2, children=1)),
    )
    assert rules() == {"PARENT", "EXTRA"}


def test_evidence_tracks_later_changes(pr: Record) -> None:
    def snapshot() -> str:
        return str(gov.report(REPO, 9)["metadata"])

    snapshots = {snapshot()}
    pr["body"] += "\nextra"
    snapshots.add(snapshot())
    pr["labels"] = tags("bug")
    snapshots.add(snapshot())
    pr["reviews"] = page({"id": "review", "state": "APPROVED"})
    snapshots.add(snapshot())
    pr["closingIssuesReferences"]["nodes"][0]["state"] = "CLOSED"
    assert len(snapshots | {snapshot()}) == 5
    pr["baseRef"]["target"]["oid"] = "new"
    assert rules(head="old", base="b") == {"STALE", "BASE", "TARGET", "TOPIC"}


def test_incomplete_or_mixed_reads_are_unknown(pr: Record, monkeypatch: pytest.MonkeyPatch) -> None:
    pr["closingIssuesReferences"] = page(task(1, children=1))
    for key in ("reviews", "files"):
        pr[key]["totalCount"] = 101
        assert rules() == {"UNKNOWN", "PARENT"}
        pr[key]["totalCount"] = len(pr[key]["nodes"])
    read = gov.github

    def changed(repo: str, number: int, targets: set[int]) -> Record:
        data = read(repo, number, targets)
        data["pullRequest"] = dict(pr, headRefOid="new" if targets else "old")
        return data

    monkeypatch.setattr(gov, "github", changed)
    assert rules() == {"STALE"}


def test_read_only_request_and_missing_access(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def denied(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(cmd, 1, b'{"errors":[{"type":"FORBIDDEN"}]}', b"private")

    monkeypatch.setattr(subprocess, "run", denied)
    monkeypatch.setattr(sys, "argv", ["report", "9", "--json"])
    gov.main()
    out = capsys.readouterr().out
    assert "private" not in out and json.loads(out)["status"] == "unknown"


def test_summary_redacts_inputs_and_scopes_foreign_links(
    pr: Record, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["report", "9", "--repo", REPO])
    pr["body"] += "\n::error::private title"
    gov.main()
    text = capsys.readouterr().out
    assert "observed" in text and "private" not in text
    pr["closingIssuesReferences"]["nodes"][0]["repository"]["nameWithOwner"] = "elsewhere/repo"
    pr["baseRefName"] = "next"
    gov.main()
    text = capsys.readouterr().out
    assert "unknown" in text and "**SCOPE**" in text and "**LINK**" in text
    pr["author"] = None
    assert "UNKNOWN" in rules()


def test_advisory_job_uses_only_base_code() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/pr-text.yml").read_bytes())
    job = workflow["jobs"]["governance"]
    assert job["continue-on-error"] and set(job["permissions"].values()) == {"read"}
    checkout, _, step = job["steps"]
    assert checkout["with"]["ref"] == "${{ github.event.pull_request.base.sha }}"
    assert checkout["with"]["persist-credentials"] is False
    assert "python -m scripts.pr_governance" in step["run"]
    assert "pull_request_target" not in workflow["on"]
