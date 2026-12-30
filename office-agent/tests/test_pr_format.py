"""scripts/pr_format.py: a pull request's title, branch and description follow one format."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "office-agent" / "scripts" / "pr_format.py"

GOOD = """## What and why

The menu keeps its place.

## Issue

Closes #12

## Area

frontend

## How it was checked

- [x] `bash scripts/check.sh` passes

## Independent review

Not needed.

## Follow-ups

none

## Not verified

A real Windows machine.

## Screenshots

Screenshots: none (no visible change)
"""


@pytest.fixture(scope="module")
def fmt() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pr_format", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["pr_format"] = module
    spec.loader.exec_module(module)
    return module


def _run(
    fmt: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    body: str = GOOD,
    title: str = "[frontend] Keep the menu open",
    branch: str = "frontend/keep-menu",
    author: str = "OICWS",
) -> int:
    monkeypatch.setenv("PR_BODY", body)
    return int(fmt.main(["--title", title, "--branch", branch, "--author", author]))


def _drop(body: str, heading: str) -> str:
    return re.sub(rf"## {re.escape(heading)}\n.*?(?=\n## |\Z)", "", body, flags=re.DOTALL)


def test_a_pull_request_in_the_format_passes(
    fmt: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _run(fmt, monkeypatch) == 0


@pytest.mark.parametrize(
    "heading", ["What and why", "Issue", "Area", "How it was checked", "Follow-ups", "Not verified"]
)
def test_each_missing_section_is_named(
    fmt: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    heading: str,
) -> None:
    assert _run(fmt, monkeypatch, body=_drop(GOOD, heading)) == 1
    out = capsys.readouterr().out
    assert f"`## {heading}` is missing" in out
    assert ".github/PULL_REQUEST_TEMPLATE.md" in out


def test_screenshots_and_independent_review_are_left_to_their_own_checks(
    fmt: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = _drop(_drop(GOOD, "Screenshots"), "Independent review")
    assert _run(fmt, monkeypatch, body=body) == 0


def test_a_section_with_only_the_template_in_it_counts_as_empty(
    fmt: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    template = (REPO / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
    assert _run(fmt, monkeypatch, body=template) == 1
    out = capsys.readouterr().out
    for heading in ("What and why", "Issue", "Area", "How it was checked", "Not verified"):
        assert f"`## {heading}` has nothing beyond the template" in out


def test_the_issue_section_needs_a_link_or_a_reason(
    fmt: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for issue in ("Part of #1341", "closes OICWS/Coscribe#7", "none: a two-line typo fix"):
        assert _run(fmt, monkeypatch, body=GOOD.replace("Closes #12", issue)) == 0
    for issue in ("See the plan", "none:", "#12"):
        assert _run(fmt, monkeypatch, body=GOOD.replace("Closes #12", issue)) == 1
    assert "`## Issue` holds none of" in capsys.readouterr().out


@pytest.mark.parametrize(
    "title",
    ["Keep the menu open", "[ui] Keep the menu open", "[frontend]", "frontend: keep the menu"],
)
def test_a_bad_title_fails(
    fmt: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], title: str
) -> None:
    assert _run(fmt, monkeypatch, title=title) == 1
    assert "The title is not `[area] goal`" in capsys.readouterr().out


@pytest.mark.parametrize("branch", ["claude/thread-1ppcf1", "keep-menu", "frontend/", "ui/x"])
def test_a_bad_branch_fails(
    fmt: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    branch: str,
) -> None:
    assert _run(fmt, monkeypatch, branch=branch) == 1
    assert f"The branch `{branch}` is not `<area>/<slug>`" in capsys.readouterr().out


def test_every_area_is_accepted_in_the_title_and_the_branch(
    fmt: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    for area in fmt.AREAS:
        assert _run(fmt, monkeypatch, title=f"[{area}] Do it", branch=f"{area}/do-it") == 0


def test_dependabot_is_exempt(fmt: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    assert (
        _run(
            fmt,
            monkeypatch,
            body="Bumps the group.",
            title="build(deps): bump the group",
            branch="dependabot/uv/office-agent/x",
            author="dependabot[bot]",
        )
        == 0
    )


def test_the_documents_name_the_same_areas(fmt: ModuleType) -> None:
    claude = (REPO / "office-agent" / "CLAUDE.md").read_text(encoding="utf-8")
    listed = re.search(r"areas: ([^)]*)\)", claude)
    assert listed is not None
    assert tuple(a.strip() for a in re.sub(r"\s+", " ", listed.group(1)).split(",")) == fmt.AREAS


def test_catalog_refresh_generates_a_valid_pull_request(
    fmt: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts import update_model_catalog as refresh

    output = tmp_path / "body.md"
    monkeypatch.setattr(refresh, "CATALOG_PATH", tmp_path / "catalog.json")
    monkeypatch.setattr(refresh, "fetch", lambda: {"provider": {"models": {"new": {}}}})
    monkeypatch.setattr(sys, "argv", ["update_model_catalog.py", "--pr-body", str(output)])
    assert refresh.main() == 0
    body = output.read_text(encoding="utf-8")
    assert "### Added (1)\n- `provider/new`" in body
    assert _run(
        fmt,
        monkeypatch,
        body,
        title="[runtime] Refresh the model catalog from models.dev",
        branch="runtime/model-catalog-update",
        author="github-actions[bot]",
    ) == 0
