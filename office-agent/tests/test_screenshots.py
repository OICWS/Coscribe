"""scripts/screenshots.py: a frontend change shows screenshots or says why there are none."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "screenshots.py"
UI = "office-agent/frontend/src/components/Chat.tsx"

TEMPLATE_TAIL = (
    "## Screenshots\n\n<!-- Required: ![before](url) <img src=x> Screenshots: none (why) -->\n"
)


@pytest.fixture(scope="module")
def shots() -> ModuleType:
    spec = importlib.util.spec_from_file_location("screenshots", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["screenshots"] = module
    spec.loader.exec_module(module)
    return module


def _run(shots: ModuleType, monkeypatch: pytest.MonkeyPatch, paths: list[str], body: str) -> int:
    monkeypatch.setattr(shots, "changed_paths", lambda base, head: paths)
    monkeypatch.setenv("PR_BODY", body)
    return int(shots.main(["--base", "a", "--head", "b"]))


def test_a_frontend_change_with_an_image_passes(
    shots: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    for image in ("![after](https://x/a.png)", "[after](https://x/a.png)", '<img src="a.png">'):
        body = f"## What and why\n\nx\n\n## Screenshots\n\n{image}\n"
        assert _run(shots, monkeypatch, [UI], body) == 0


def test_a_frontend_change_with_the_none_line_passes(
    shots: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = "## Screenshots\n\nScreenshots: none (types only)\n"
    assert _run(shots, monkeypatch, [UI], body) == 0


def test_a_frontend_change_with_neither_fails(
    shots: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(shots, monkeypatch, [UI], "## What and why\n\nx\n") == 1
    assert "Screenshots: none" in capsys.readouterr().out


def test_the_untouched_template_and_an_empty_none_do_not_count(
    shots: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _run(shots, monkeypatch, [UI], TEMPLATE_TAIL) == 1
    assert _run(shots, monkeypatch, [UI], "## Screenshots\n\nScreenshots: none ()\n") == 1


def test_an_image_outside_the_screenshots_section_does_not_count(
    shots: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = "## What and why\n\n![x](https://x/a.png)\n\n## Screenshots\n\nnothing\n"
    assert _run(shots, monkeypatch, [UI], body) == 1


def test_a_change_outside_the_frontend_or_in_its_tests_is_not_checked(
    shots: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    only = [
        "office-agent/src/coscribe/tools/files.py",
        "office-agent/frontend/src/components/Chat.test.tsx",
        "office-agent/frontend/src/lib/__tests__/x.ts",
        "office-agent/frontend/tests/e2e/chat.spec.ts",
    ]
    assert _run(shots, monkeypatch, only, "") == 0
