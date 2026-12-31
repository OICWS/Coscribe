"""Report quick job transitions only. No candidate, review or merge decisions."""

import json
import os
import re
import subprocess
from pathlib import Path

REPO = "OICWS/Coscribe"
JOBS = {
    ".github/workflows/office-agent-ci.yml": {"test"},
    ".github/workflows/pr-text.yml": {"signature-lines", "loosened", "independent-review"},
    ".github/workflows/pr-tests.yml": {"fails-before"},
}
CONTEXTS = {"full-checks"}.union(*JOBS.values())


def api(path, body=None):
    # Never forward API errors, response bodies or event strings to the runner log.
    args = ["gh", "api", "--hostname", "github.com", f"repos/{REPO}/{path}"]
    if body:
        args.extend(["--method", "POST", "--input", "-"])
    result = subprocess.run(
        args,
        capture_output=True,
        timeout=20,
        check=True,
        input=json.dumps({"body": body}).encode() if body else None,
    )
    return None if body else json.loads(result.stdout)


def associated(run, number, sha, branch, repo_id):
    links = run["pull_requests"]
    if len(links) != 1:
        return False
    link = links[0]
    return (
        run["event"] == "pull_request"
        and run["head_repository"]["id"] == repo_id
        and run["head_branch"] == branch
        and run["head_sha"] == sha
        and link["number"] == number
        and link["head"]["sha"] == sha
        and link["head"]["ref"] == branch
        and link["base"]["ref"] == "main"
        and link["head"]["repo"]["id"] == link["base"]["repo"]["id"] == repo_id
    )


def eligible(pr, number, sha, branch):
    return (
        pr["number"] == number
        and pr["state"] == "open"
        and pr["draft"] is False
        and pr["user"]["login"] == "OICWS"
        and pr["user"]["type"] == "User"
        and pr["head"]["repo"]["full_name"] == pr["base"]["repo"]["full_name"] == REPO
        and pr["head"]["sha"] == sha
        and pr["head"]["ref"] == branch
        and pr["base"]["ref"] == "main"
        and not any(
            label["name"].lower() in {"hold", "needs-maintainer", "parked"}
            for label in pr["labels"]
        )
    )


def known_rules(rules):
    checks = [
        check
        for rule in rules
        if rule["type"] == "required_status_checks"
        for check in rule["parameters"]["required_status_checks"]
    ]
    return (
        len(rules) < 100
        and len(checks) == len(CONTEXTS)
        and {(item["context"], item["integration_id"]) for item in checks}
        == {(name, 15368) for name in CONTEXTS}
    )


def latest(number, sha, branch, repo_id):
    page = api(f"actions/runs?event=pull_request&head_sha={sha}&per_page=100")
    runs = page["workflow_runs"]
    if len(runs) != page["total_count"] or len(runs) >= 100:
        return None
    selected = {}
    for path in JOBS:
        matches = [r for r in runs if r["path"] == path]
        if not matches or not all(associated(r, number, sha, branch, repo_id) for r in matches):
            return None
        # Concurrent label events can cancel the higher-numbered run. As in
        # codex-review-rerun.yml, keep pending runs ahead of older successes.
        matches = [
            r
            for r in matches
            if not (r["status"] == "completed" and r["conclusion"] == "cancelled")
        ]
        if not matches:
            return None
        run = max(matches, key=lambda r: r["run_number"])
        if (
            sum(r["run_number"] == run["run_number"] for r in matches) != 1
            or run["status"] != "completed"
            or run["conclusion"] not in {"success", "failure"}
        ):
            return None
        selected[path] = (int(run["id"]), run["run_attempt"], run["conclusion"])
    return selected


def outcome(selected, sha):
    evidence = {}
    for path, (run_id, attempt, conclusion) in selected.items():
        page = api(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
        jobs = page["jobs"]
        if len(jobs) != page["total_count"] or len(jobs) >= 100:
            return None
        for name in JOBS[path]:
            matches = [job for job in jobs if job["name"] == name]
            if len(matches) != 1:
                return None
            job = matches[0]
            if (
                job["head_sha"] != sha
                or job["run_id"] != run_id
                or job["run_attempt"] != attempt
                or job["status"] != "completed"
                or job["conclusion"] not in {"success", "failure"}
            ):
                return None
            if job["conclusion"] == "failure" and conclusion != "failure":
                return None
            evidence[name] = (job["id"], job["conclusion"])
    if any(result == "failure" for _, result in evidence.values()):
        return "failed", evidence
    if all(run[2] == "success" for run in selected.values()):
        return "passed", evidence
    return None


def message(sha, state):
    return (
        f"[CI] Quick checks changed to {state} on {sha}. "
        "No release readiness or owner acceptance implied.\n"
        f"<!-- quick-notice:v1:{sha}:{state} -->"
    )


def main(event):
    repo = event["repository"]
    run = event["workflow_run"]
    if (
        event["action"] != "completed"
        or repo["full_name"] != REPO
        or repo["default_branch"] != "main"
        or run["path"] not in JOBS
        or run["status"] != "completed"
        or len(run["pull_requests"]) != 1
    ):
        return
    number = run["pull_requests"][0]["number"]
    sha, branch = run["head_sha"], run["head_branch"]
    key = (number, sha, branch, repo["id"])
    if (
        type(number) is not int
        or number <= 0
        or not re.fullmatch("[0-9a-f]{40}", sha)
        or not associated(run, *key)
    ):
        return
    pull = f"pulls/{number}"
    pr = api(pull)
    if not eligible(pr, number, sha, branch):
        return
    path = f"issues/{number}/comments"
    first = snapshot(key, path, pr["comments"])
    if first is None:
        return
    state, markers = first[:2]
    if (markers and markers[-1][1] == state) or (not markers and state == "failed"):
        return
    # An edit can change the marker without changing the comment count.
    if snapshot(key, path, pr["comments"]) != first:
        return
    current = api(pull)
    if (
        eligible(current, number, sha, branch)
        and current["comments"] == pr["comments"]
        and current["base"]["sha"] == pr["base"]["sha"]
    ):
        api(path, message(sha, state))


def snapshot(key, path, count):
    sha = key[1]
    rules = api("rules/branches/main?per_page=100")
    if not known_rules(rules):
        return None
    selected = latest(*key)
    result = outcome(selected, sha) if selected else None
    if not result:
        return None
    comments = api(f"{path}?per_page=100")
    if len(comments) >= 100 or len(comments) != count:
        return None
    markers = []
    expected = {message(sha, state): state for state in ("passed", "failed")}
    for comment in comments:
        author = comment["user"]
        if author["login"] != "github-actions[bot]" or author["type"] != "Bot":
            continue
        if comment["body"] in expected:
            markers.append((comment["id"], expected[comment["body"]], author["id"]))
        elif f"quick-notice:v1:{sha}:" in comment["body"]:
            return None
    state, evidence = result
    return state, markers, rules, selected, evidence


if __name__ == "__main__":
    try:
        main(json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        raise SystemExit("Quick check notice could not verify metadata or delivery.") from None
