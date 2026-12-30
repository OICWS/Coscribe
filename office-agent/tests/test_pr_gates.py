"""scripts/pr_gates.py: changed-line coverage, fails-before and the independent review."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from scripts import pr_gates as gates


@pytest.mark.parametrize(
    ("lines", "percent", "ok"),
    [(4, 0.0, True), (5, 79.9, False), (5, 80.0, True), (200, 100.0, True), (0, None, True)],
)
def test_changed_lines_are_80_percent_covered_from_5_lines(
    lines: int, percent: float | None, ok: bool
) -> None:
    report = {"total_num_lines": lines, "total_percent_covered": percent}
    assert gates.coverage(report)[0] is ok


def test_a_reason_line_in_the_description_names_why_a_rule_does_not_apply() -> None:
    body = "## Not verified\nFails before: a pure move of the routes.\n"
    assert gates.exemption("Fails before", body) == "a pure move of the routes."
    assert gates.exemption("Changed-line coverage", body) is None
    assert gates.exemption("Fails before", "Fails before:\n") is None


def test_code_without_a_changed_test_fails_and_docs_or_tests_alone_pass() -> None:
    assert gates.fails_before("base", ["docs/plan.md", "office-agent/tests/test_x.py"])[0]
    ok, message = gates.fails_before("base", ["office-agent/src/coscribe/cli.py"])
    assert not ok and "no test file did" in message


def test_failing_and_erroring_tests_are_counted_from_the_junit_report(tmp_path: Path) -> None:
    junit = tmp_path / "junit.xml"
    junit.write_text(
        "<testsuites><testsuite>"
        '<testcase classname="tests.test_a" name="one"><failure/></testcase>'
        '<testcase classname="tests.test_a" name="two"><error/></testcase>'
        '<testcase classname="tests.test_a" name="three"/>'
        "</testsuite></testsuites>",
        encoding="utf-8",
    )
    assert gates.failures(junit) == 2


HEAD = "7cda4da24a420fac7878aee1de8c79dba0be740e"
CODEX = {"login": "chatgpt-codex-connector[bot]", "type": "Bot"}


def _summary(sha: str, unresolved: bool, status: str = "completed") -> str:
    state = {
        "code_review": {
            "commit_sha": sha,
            "has_any_findings": unresolved,
            "has_unresolved_findings": unresolved,
            "status": status,
        }
    }
    return (
        "<!-- codex-pull-request-review-summary -->\n"
        f"<!-- codex-review-state:v1 {json.dumps(state)} -->\n"
        "<details>Codex Review Summary</details>"
    )


def _receipt(short: str) -> str:
    return (
        "<!-- codex-review-receipt:v1 -->\n\nCodex Review: Didn't find any major issues. "
        f"Delightful!\n\n**Reviewed commit:** `{short}`\n"
    )


def test_codex_passes_the_head_commit_only_without_unresolved_findings() -> None:
    clean = [{"user": CODEX, "body": _summary(HEAD, False)}]
    assert gates.codex_review(clean, HEAD)
    assert not gates.codex_review(clean, "a099377fe3ec107187d313250cfd2a47676ca578")  # older
    assert not gates.codex_review([{"user": CODEX, "body": _summary(HEAD, True)}], HEAD)
    assert not gates.codex_review([{"user": CODEX, "body": _summary(HEAD, False, "running")}], HEAD)
    # Only the bot counts: anyone can paste its comment.
    person = {"login": "someone", "type": "User"}
    assert not gates.codex_review([{"user": person, "body": _summary(HEAD, False)}], HEAD)
    assert not gates.codex_review([{"user": person, "body": _receipt(HEAD[:10])}], HEAD)


def test_the_newest_codex_summary_for_the_head_decides() -> None:
    old = "2026-12-08T10:00:00Z"
    new = "2026-12-08T11:00:00Z"
    clean_then_findings = [
        {"user": CODEX, "body": _summary(HEAD, False), "updated_at": old},
        {"user": CODEX, "body": _summary(HEAD, True), "updated_at": new},
    ]
    assert not gates.codex_review(clean_then_findings, HEAD)
    findings_then_clean = [
        {"user": CODEX, "body": _summary(HEAD, True), "updated_at": old},
        {"user": CODEX, "body": _summary(HEAD, False), "updated_at": new},
    ]
    assert gates.codex_review(findings_then_clean, HEAD)


def test_a_clean_codex_receipt_counts_unless_the_summary_has_findings() -> None:
    receipt = {"user": CODEX, "body": _receipt(HEAD[:10])}
    assert gates.codex_review([receipt], HEAD)
    assert not gates.codex_review([{"user": CODEX, "body": _receipt("a099377fe3")}], HEAD)
    findings = {"user": CODEX, "body": _summary(HEAD, True)}
    assert not gates.codex_review([findings, receipt], HEAD)


@pytest.mark.parametrize(
    "path",
    [
        "office-agent/src/coscribe/cli.py",
        "office-agent/src/coscribe/coordinator.py",
        "office-agent/frontend/src/App.tsx",
        "office-agent/packages/coscribe-mcp/src/adapter.py",
        "office-agent/tests/test_x.py",
        ".github/workflows/pr-text.yml",
        "office-agent/src/coscribe/tools/a/SKILL.md",
    ],
)
def test_code_requires_clean_codex_review_of_this_head(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setattr(gates, "changed", lambda *a, **kw: ["docs/plan.md", path])
    monkeypatch.setenv("PR_BODY", "https://github.com/OICWS/Coscribe/pull/12#pullrequestreview-345")
    comments: list[dict[str, object]] = []

    def github(endpoint: str) -> object:
        if endpoint == "pulls/12/reviews/345":
            return {"id": 345}
        assert endpoint.startswith("issues/12/comments?")
        return comments if endpoint.endswith("page=1") else []

    monkeypatch.setattr(gates, "_github", github)
    args = ["review", "--base", "base", "--head", HEAD, "--pr", "12"]
    assert gates.main(args) == 1
    comments.append({"user": CODEX, "body": _summary("a" * 40, False)})
    assert gates.main(args) == 1
    comments[0]["body"] = _summary(HEAD, True)
    assert gates.main(args) == 1
    comments[0]["body"] = _summary(HEAD, False)
    assert gates.main(args) == 0


def test_docs_only_needs_no_review_but_removing_code_does(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(gates, "REPO", tmp_path)
    monkeypatch.setattr(gates, "_github", lambda endpoint: pytest.fail(endpoint))

    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    def commit() -> str:
        git("add", "-A")
        git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-m", "test")
        return git("rev-parse", "HEAD")

    git("init", "-q")
    code = tmp_path / "app.py"
    code.write_text("pass\n", encoding="utf-8")
    base = commit()
    (tmp_path / "README.md").write_text("Intro", encoding="utf-8")
    docs = commit()
    args = ["review", "--base", base, "--pr", "12", "--head"]
    assert gates.main([*args, docs]) == 0

    monkeypatch.setattr(gates, "_github", lambda endpoint: [])
    (tmp_path / "docs").mkdir()
    code.rename(tmp_path / "docs" / "example.py")
    moved = commit()
    assert gates.main([*args, moved]) == 1
    (tmp_path / "docs" / "example.py").unlink()
    assert gates.main([*args, commit()]) == 1


def test_later_page_can_block_an_earlier_clean_receipt(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = iter(
        [
            [{"user": CODEX, "body": _receipt(HEAD[:10])}] + [{}] * 99,
            [{"user": CODEX, "body": _summary(HEAD, True)}],
        ]
    )
    monkeypatch.setattr(gates, "_github", lambda endpoint: next(pages))
    assert not gates.review(["app.py"], 12, HEAD)[0]
