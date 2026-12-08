"""scripts/strip_footer.py: the footer a cloud session appends to a description is removed."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "strip_footer.py"

HEADER = (
    '<!-- claude-projects-attribution: {"github_login":"OICWS"} -->\n'
    "_Requested by **Collins** · [project thread](https://claude.ai/code/project/chan_1?thread=c)_\n"
)
FOOTER = (
    "\n\n---\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n\n"
    "https://claude.ai/code/session_01SE1G8SsdA2zUnbnj8L1pUe\n"
)
BODY = HEADER + "\n## What and why\nA change.\n\n## Not verified\n- On Windows."


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("strip_footer", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_footer_goes_and_the_header_stays(script: ModuleType) -> None:
    assert script.strip(BODY + FOOTER) == BODY


def test_stacked_footers_from_repeated_writes_all_go(script: ModuleType) -> None:
    assert script.strip(BODY + FOOTER + FOOTER.lstrip("\n")) == BODY


def test_a_body_edited_in_the_browser_keeps_its_crlf(script: ModuleType) -> None:
    crlf = BODY.replace("\n", "\r\n")
    assert script.strip(crlf + FOOTER.replace("\n", "\r\n")) == crlf


def test_a_footer_without_the_rule_or_link_goes(script: ModuleType) -> None:
    assert (
        script.strip(BODY + "\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)")
        == BODY
    )
    assert script.strip(BODY + "\n\nhttps://claude.ai/code/session_abc\n") == BODY


@pytest.mark.parametrize(
    "body",
    [
        BODY,
        BODY + "\n\n---\n\nFollow-ups below the rule.",
        BODY + "\n\nhttps://claude.ai/code/session_abc in a sentence stays.",
        "",
    ],
)
def test_a_body_without_a_trailing_footer_is_unchanged(script: ModuleType, body: str) -> None:
    assert script.strip(body) == body


def test_a_footer_mid_body_is_left_for_the_check(script: ModuleType) -> None:
    body = HEADER + FOOTER + "\n## What and why\nA change."
    assert script.strip(body) == body
