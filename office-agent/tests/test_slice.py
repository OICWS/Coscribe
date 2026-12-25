"""`scripts/slice.py` applies the component map to one path: the card, the interface, the tests."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "slice.py"
spec = importlib.util.spec_from_file_location("slice_script", SCRIPT)
assert spec and spec.loader
slice_script = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = slice_script
spec.loader.exec_module(slice_script)


def test_a_file_resolves_to_its_most_specific_component() -> None:
    items = slice_script.components()
    path = "office-agent/src/coscribe/tools/office/docx/tools.py"
    assert slice_script.owning_component(path, items)["name"] == "tools.office.docx"
    other = "office-agent/src/coscribe/tools/files.py"
    assert slice_script.owning_component(other, items)["name"] == "tools"
    assert slice_script.owning_component("README.md", items) is None


def test_the_slice_of_a_docx_file_names_its_card_interface_and_tests(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = slice_script.main(["office-agent/src/coscribe/tools/office/docx/tools.py"])
    out = capsys.readouterr().out
    assert code == 0
    assert "component: tools.office.docx" in out
    assert "tools/office/docx/AGENTS.md" in out
    assert "build_docx_tools" in out
    assert "tests/test_docx_review_tool.py" in out


def test_a_frontend_file_lists_its_sibling_unit_test(capsys: pytest.CaptureFixture[str]) -> None:
    slice_script.main(["office-agent/frontend/src/lib/dockLayout.ts"])
    out = capsys.readouterr().out
    assert "frontend/src/lib/dockLayout.test.ts" in out
    command = next(
        line for line in out.splitlines() if "cd office-agent/frontend && npm test" in line
    )
    assert "src/lib/dockLayout.test.ts" in command.split()
    assert "test_wire_ts.py" not in out


def test_direct_imports_find_differently_named_tests_without_app_dependencies(
    tmp_path: Path,
) -> None:
    out = subprocess.check_output(
        [
            sys.executable,
            "-I",
            "-S",
            str(SCRIPT),
            "frontend/src/components/chatlog/compareReport.ts",
        ],
        cwd=tmp_path,
        text=True,
    )
    assert "npm test -- src/components/chatlog/CompareChanges.test.tsx" in out
    assert "direct importer: office-agent/frontend/src/components/chatlog/CompareChanges.tsx" in out


def test_the_wire_contract_keeps_its_python_test(capsys: pytest.CaptureFixture[str]) -> None:
    slice_script.main(["office-agent/frontend/src/types/wire.gen.ts"])
    assert "python -m pytest -q tests/test_wire_ts.py" in capsys.readouterr().out


def test_a_path_outside_every_component_is_reported(capsys: pytest.CaptureFixture[str]) -> None:
    assert slice_script.main(["README.md"]) == 1
    assert "not in any component" in capsys.readouterr().out


def test_a_packages_interface_leaves_out_what_its_sub_components_export() -> None:
    items = slice_script.components()
    tools = next(item for item in items if item["name"] == "tools")

    own, reexported = slice_script.public_names(tools)

    assert "build_file_tools" in own
    assert "RunPython" not in own
    assert reexported > len(own)


@pytest.mark.parametrize(
    ("path", "expect"),
    [
        (
            "office-agent/frontend/src/components/slides/SlideEditor.tsx",
            [
                "frontend.slides",
                "frontend/AGENTS.md",
                "slides/index.ts",
                "ViewerPanel.tsx",
                "slides-foreign.spec.ts",
                "cd office-agent/frontend && npm run test:e2e --",
                "COSCRIBE_E2E_WORKSPACE",
            ],
        ),
        (
            "office-agent-desktop/src/main/mainWindow.ts",
            [
                "desktop/README.md",
                "preload/index.ts",
                "sessionActivity.ts",
                "cd office-agent-desktop && npm run typecheck",
                "node scripts/smoke.mjs",
                "COSCRIBE_SERVER_BIN",
            ],
        ),
        (
            "office-agent/packages/coscribe-pdf/src/coscribe_pdf/text.py",
            [
                "layer engine",
                "coscribe-pdf/README.md",
                "coscribe_pdf/__init__.py",
                "pdf/toolkit.py",
                "coscribe_mcp/pdf.py",
                "tests/test_text.py",
                "coscribe-mcp/tests/test_server.py",
                "--with-editable ./packages/coscribe-mcp",
                "cd office-agent && uv run",
            ],
        ),
        (
            "office-agent/packages/coscribe-mcp/src/coscribe_mcp/server.py",
            [
                "layer adapter",
                "coscribe-mcp/README.md",
                "coscribe_mcp/server.py",
                "check_wheel.py",
                "tests/test_server.py",
                "--with-editable ./packages/coscribe-mcp",
                "mcp-wheel.yml",
            ],
        ),
    ],
)
def test_a_path_gives_a_contract_consumers_and_runnable_checks(
    path: str, expect: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    code = slice_script.main([path])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "owner @" in out and "gap:" not in out
    for part in expect:
        assert part in out, out


def test_reading_budget_does_not_trim_checks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(slice_script, "BUDGET_FILES", 1)
    assert slice_script.main(["frontend/src/components/slides/SlideEditor.tsx"]) == 3
    out = capsys.readouterr().out
    for test in (SCRIPT.parents[1] / "frontend/tests/e2e").glob("slides*.spec.ts"):
        assert test.name in out
    assert "npm run test:e2e" in out


@pytest.mark.parametrize("target", ["not-a-test.*", "../outside.py", "/unmapped"])
def test_a_missing_argument_cannot_print_a_broader_command(target: str) -> None:
    item = {
        "name": "example",
        "checks": [{"cwd": "office-agent", "run": "pytest", "tests": [target], "requires": "venv"}],
    }
    tests, commands, gaps = slice_script.checks_for(item, [item], "example")
    assert gaps and not commands and not tests


def test_a_missing_check_directory_or_file_is_an_explicit_gap(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    items = slice_script.components()
    item = next(c for c in items if c["name"] == "frontend.slides")
    item["checks"][0]["cwd"] = "missing-directory"
    item["consumers"] = ["does-not-exist.tsx"]
    monkeypatch.setattr(slice_script, "components", lambda: items)
    monkeypatch.setattr(slice_script, "typescript_users", lambda _path: ([], []))
    slice_script.main(["office-agent/frontend/src/components/slides/SlideEditor.tsx"])
    text = capsys.readouterr().out
    assert "gap: missing reference: does-not-exist.tsx" in text
    assert "gap: missing check directory" in text
    assert "gap: no focused test" in text and "check: " not in text
    assert slice_script.main(["office-agent/frontend/src/absent.ts"]) == 1
    assert "does not exist" in capsys.readouterr().out


def test_consumer_lookup_is_one_hop_and_deduplicates_cycles() -> None:
    engine = {"path": "engine", "name": "engine", "consumers": ["client/a", "client/b"]}
    client = {
        "path": "client",
        "name": "client",
        "consumers": ["engine", "other"],
        "checks": [{"cwd": "office-agent", "run": "sample", "requires": "example"}],
    }
    other = {"path": "other", "name": "other", "checks": client["checks"]}
    _, commands, gaps = slice_script.checks_for(engine, [engine, client, other], "engine")
    assert not gaps and len(commands) == 1
