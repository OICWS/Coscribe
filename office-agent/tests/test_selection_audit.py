"""scripts/selection_audit.py: how a module is broken for the audit of decision 0059."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "selection_audit.py"


@pytest.fixture(scope="module")
def audit() -> ModuleType:
    spec = importlib.util.spec_from_file_location("selection_audit", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["selection_audit"] = module
    spec.loader.exec_module(module)
    return module


SOURCE = '''
def tool(x):
    """The docstring a tool schema is read from."""
    return x


class Box:
    async def open(self):
        return 1

    def close(self):
        def inner():
            return 2
        return inner()
'''


def test_every_function_raises_and_keeps_its_docstring(audit: ModuleType) -> None:
    text, count = audit.broken(SOURCE)
    assert count == 4
    namespace: dict[str, object] = {}
    exec(compile(text, "<audit>", "exec"), namespace)
    tool = namespace["tool"]
    assert tool.__doc__ == "The docstring a tool schema is read from."
    with pytest.raises(RuntimeError, match="selection audit"):
        tool(1)
    box = namespace["Box"]()
    with pytest.raises(RuntimeError, match="selection audit"):
        box.close()


def test_a_failing_test_file_is_read_from_the_junit_report(
    audit: ModuleType, tmp_path: Path
) -> None:
    junit = tmp_path / "junit.xml"
    junit.write_text(
        "<testsuites><testsuite>"
        '<testcase classname="tests.test_ci_scope" name="a"><failure/></testcase>'
        '<testcase classname="tests.test_ci_scope" name="b"/>'
        '<testcase classname="tests.test_ratchet" name="c"/>'
        "</testsuite></testsuites>",
        encoding="utf-8",
    )
    assert audit.failing_tests(junit) == {"tests/test_ci_scope.py"}


def test_the_candidates_leave_vendored_code_alone(audit: ModuleType) -> None:
    found = audit.candidates()
    assert "packages/coscribe-pdf/src/coscribe_pdf/text.py" in found
    assert not any("_native_" in path for path in found)


@pytest.fixture
def toy(audit: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("PYTHONPATH", str(SCRIPT.parents[1]))
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "imports_cleanly", lambda rel: True)
    monkeypatch.setattr(audit.ci_scope, "plan", lambda paths: ("selected", ["test_toy.py"]))
    source = tmp_path / "toy.py"
    source.write_text("def f(): return 7\n", encoding="utf-8")
    return source


@pytest.mark.parametrize(
    ("tests", "args", "expected"),
    [
        ("def test_ok(): pass", "", 0),
        ("def test_selected(): f()", "", 0),
        ("def test_a(): f()\ndef test_b(): pass", "-x", 1),
        ("raise ValueError()", "", 1),
        ("", "", 1),
        ("def test_ok(): pass", "--invalid-option", 1),
    ],
)
def test_round_completion(
    audit: ModuleType, toy: Path, tests: str, args: str, expected: int
) -> None:
    original = toy.read_bytes()
    toy.with_name("test_toy.py").write_text("from toy import f\n" + tests, encoding="utf-8")
    assert audit.main(["toy.py", "--pytest-args=" + args]) == expected
    assert toy.read_bytes() == original


def test_parallel_collection_error_is_not_a_selected_failure(
    audit: ModuleType, toy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A class collection error maps to the selected file in JUnit. All workers
    # still agree on the one runnable item, so completion counts alone match.
    toy.with_name("test_toy.py").write_text(
        """import os
import pytest
from pathlib import Path

if os.environ["PYTEST_XDIST_WORKER"] == "gw0":
    class TestBroken:
        @pytest.mark.parametrize("unused", [1])
        def test_bad(self): pass

def test_ok(): Path("finished").touch()
""",
        encoding="utf-8",
    )
    status = audit.main(["toy.py", "--pytest-args=-p xdist.plugin -n 4"])
    assert toy.with_name("finished").exists()
    assert status == 1
    assert "incomplete: collection failed" in capsys.readouterr().out


def test_parallel_failure_and_teardown_error_are_a_complete_run(
    audit: ModuleType,
    toy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    toy.with_name("test_skip.py").write_text(
        "import pytest\npytest.skip(allow_module_level=True)", encoding="utf-8"
    )
    toy.with_name("test_toy.py").write_text(
        """import pytest
from toy import f

@pytest.fixture
def cleanup():
    yield
    f()

def test_both(cleanup): f()
def test_teardown(cleanup): pass
@pytest.mark.skip
def test_skip(): pass
def test_pass(): pass
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(audit.ci_scope, "plan", lambda paths: ("selected", []))
    assert audit.main(["toy.py", "--pytest-args=-p xdist.plugin -n 4"]) == 1
    assert "breaks test_toy.py" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("status", "counts", "xml"),
    [
        (3, None, None),
        (1, "2 2 1 0 0 0", None),
        (1, "2 2 1 0 0 0", "<"),
        (1, None, "<testsuites/>"),
        (1, "2 2 1 0 0 0", '<testcase classname="test_toy"><failure/></testcase>'),
        (1, "2 2 1 0 0 0", '<testcase classname="missing"><failure/></testcase><testcase/>'),
        (1, "2 2 1 0 0 0", "<testcase/><testcase/>"),
        (0, "2 2 1 0 0 0", '<testcase classname="test_toy"><failure/></testcase><testcase/>'),
    ],
)
def test_invalid_evidence_cannot_clear_an_audit(
    audit: ModuleType,
    toy: Path,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    counts: str | None,
    xml: str | None,
) -> None:
    from unittest.mock import MagicMock

    junit = toy.with_name("junit.xml")
    if counts:
        junit.with_suffix(".counts").write_text(counts, encoding="ascii")
    if xml:
        if xml.startswith("<testcase"):
            xml = (
                '<testsuites><testsuite tests="2" failures="1" errors="0" skipped="0">'
                + xml
                + "</testsuite></testsuites>"
            )
        junit.write_text(xml, encoding="utf-8")
    process = MagicMock()
    process.return_value.__enter__.return_value.wait.return_value = status
    monkeypatch.setattr(audit.subprocess, "Popen", process)
    with pytest.raises(audit.IncompleteAudit):
        audit._run_suite(junit, [])


def test_progress_waits_for_the_same_process(
    audit: ModuleType,
    toy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import subprocess
    from unittest.mock import MagicMock

    junit = toy.with_name("junit.xml")
    junit.with_suffix(".progress").write_text('[1001,"reports",0,[]]', encoding="ascii")
    process = MagicMock()
    process.return_value.__enter__.return_value.wait.side_effect = [
        subprocess.TimeoutExpired("pytest", 120),
        3,
    ]
    monkeypatch.setattr(audit.subprocess, "Popen", process)
    with pytest.raises(audit.IncompleteAudit, match="abnormal pytest exit"):
        audit._run_suite(junit, [])
    process.assert_called_once()
    assert "finished=1001 stage=reports" in capsys.readouterr().out


def test_double_failure_can_count_once_in_junit(audit: ModuleType, toy: Path) -> None:
    # pytest 9.0.3 emits two rows for this item but counts it once.
    toy.with_name("test_toy.py").touch()
    junit = toy.with_name("junit.xml")
    junit.with_suffix(".counts").write_text("1 1 2 0 1 1", encoding="ascii")
    junit.with_suffix(".digest").write_text(
        audit._digest([audit._row("test_toy.py::both", tag) for tag in ("failure", "error")]),
        encoding="ascii",
    )
    xml = (
        '<testsuites><testsuite tests="1" failures="1" errors="1" skipped="0">'
        '<testcase classname="test_toy" name="both"><failure/></testcase>'
        '<testcase classname="test_toy" name="both"><error/></testcase>'
        "</testsuite></testsuites>"
    )
    junit.write_text(xml, encoding="utf-8")
    assert audit.failing_tests(junit, pytest.ExitCode.TESTS_FAILED) == {"test_toy.py"}
    junit.write_text(xml.replace('name="both"', 'name="other"', 1), encoding="utf-8")
    with pytest.raises(audit.IncompleteAudit, match="identity"):
        audit.failing_tests(junit, pytest.ExitCode.TESTS_FAILED)
    # Two rows for one failure cannot stand in for another completed item.
    junit.with_suffix(".counts").write_text("2 2 2 0 1 1", encoding="ascii")
    junit.write_text(xml.replace('tests="1"', 'tests="2"'), encoding="utf-8")
    with pytest.raises(audit.IncompleteAudit, match="test count"):
        audit.failing_tests(junit, pytest.ExitCode.TESTS_FAILED)


def test_repeated_failure_cannot_hide_a_missing_file(audit: ModuleType, toy: Path) -> None:
    import xml.etree.ElementTree as ET

    for name in ("test_toy.py", "test_missed.py"):
        toy.with_name(name).write_text("def test_same(): assert False", encoding="utf-8")
    junit = toy.with_name("junit.xml")
    failed = audit._run_suite(junit, ["-p", "xdist.plugin", "-n", "4"])
    assert failed - {"test_toy.py"} == {"test_missed.py"}
    progress = audit._progress(junit)
    assert progress.startswith("finished=2 stage=sessionfinish-entered")
    assert progress.count("=down age_at_snapshot=") == 4
    report = ET.parse(junit)
    suite = report.getroot()[0]
    selected = suite.find("testcase[@classname='test_toy']")
    assert selected is not None
    suite[:] = [selected, selected]
    report.write(junit)
    with pytest.raises(audit.IncompleteAudit, match="identity"):
        audit.failing_tests(junit, pytest.ExitCode.TESTS_FAILED)


def test_progress_tracks_controller_reports(
    audit: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    junit = tmp_path / "junit.xml"
    controller = audit._Completion(junit)
    clock = 100.0
    monkeypatch.setattr(audit, "monotonic", lambda: clock)
    node = SimpleNamespace(gateway=SimpleNamespace(id="private-worker"))
    controller.pytest_xdist_node_collection_finished(node, ["private-case"] * 11002)
    controller.finished = 11000
    controller._observe("other", "call")
    report = SimpleNamespace(
        worker_id=node.gateway.id, nodeid="private-case", failed=False, skipped=False
    )
    for n in (1, 2):
        for phase in ("setup", "call", "teardown"):
            if phase == "teardown":
                clock += 120
            report.when = phase
            controller.pytest_runtest_logreport(report)
        stage = "reports" if n == 1 else "expected-count-reached"
        assert audit._progress(junit) == (
            f"finished={11000 + n} stage={stage} snapshot_age=0s "
            f"w0_last=teardown age_at_snapshot=0s w1_last=call age_at_snapshot={120 * n}s"
        )
    controller.pytest_testnodedown(node, None)
    assert "w0_last=down age_at_snapshot=0s" in audit._progress(junit)
    assert "private" not in junit.with_suffix(".progress").read_text(encoding="ascii")
    junit.with_suffix(".progress").write_text("partial", encoding="ascii")
    assert audit._progress(junit) == "progress unavailable"


def test_progress_writes_are_bounded_by_time_and_milestones(
    audit: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    clock = 0.0
    monkeypatch.setattr(audit, "monotonic", lambda: clock)
    writes = 0
    original = Path.write_text

    def record(path: Path, data: str, *, encoding: str) -> int:
        nonlocal writes
        if path.suffix == ".next":
            writes += 1
        return original(path, data, encoding=encoding)

    monkeypatch.setattr(Path, "write_text", record)
    junit = tmp_path / "junit.xml"
    controller = audit._Completion(junit)
    node = SimpleNamespace(gateway=SimpleNamespace(id="worker"))
    controller.pytest_testnodeready(node)
    controller.pytest_xdist_node_collection_finished(node, ["case"] * 4001)
    report = SimpleNamespace(worker_id="worker", nodeid="case", failed=False, skipped=False)
    for _ in range(4000):
        for phase in ("setup", "call", "teardown"):
            report.when = phase
            controller.pytest_runtest_logreport(report)
    assert controller.finished == 4000
    assert writes == 2  # ready and collected, no writes from 12,000 phase reports
    clock = 120.0
    report.when = "setup"
    controller.pytest_runtest_logreport(report)
    assert writes == 3
    assert (
        audit._progress(junit)
        == "finished=4000 stage=reports snapshot_age=0s w0_last=setup age_at_snapshot=0s"
    )
    clock += 300
    assert "snapshot_age=300s w0_last=setup age_at_snapshot=0s" in audit._progress(junit)
    assert writes == 3
    for phase in ("call", "teardown"):
        report.when = phase
        controller.pytest_runtest_logreport(report)
    assert "finished=4001 stage=expected-count-reached" in audit._progress(junit)
    controller.pytest_testnodedown(node, None)
    controller.pytest_sessionfinish(SimpleNamespace(testscollected=4001, testsfailed=0))
    assert "stage=sessionfinish-entered" in audit._progress(junit)
    assert writes == 7  # two periodic samples and five lifecycle transitions


def test_progress_never_certifies_the_inventory(audit: ModuleType, tmp_path: Path) -> None:
    from types import SimpleNamespace

    junit = tmp_path / "junit.xml"
    controller = audit._Completion(junit)
    report = SimpleNamespace(nodeid="same", when="teardown", failed=False, skipped=False)
    controller.pytest_runtest_logreport(report)
    assert "finished=0 stage=reports" in audit._progress(junit)
    assert "w0_last=teardown" in audit._progress(junit)
    assert not controller.completed and not controller.rows
    node = SimpleNamespace(gateway=SimpleNamespace(id="worker"))
    controller.pytest_xdist_node_collection_finished(node, ["same", "missing"])
    for _ in range(2):
        for phase in ("setup", "call", "teardown"):
            report.when = phase
            controller.pytest_runtest_logreport(report)
    assert "finished=2 stage=expected-count-reached" in audit._progress(junit)
    controller.pytest_sessionfinish(SimpleNamespace(testscollected=2, testsfailed=0))
    assert "stage=sessionfinish-entered" in audit._progress(junit)
    assert not junit.with_suffix(".digest").exists()


@pytest.mark.parametrize(
    "workers", ["{}", '[{"setup":0,"call":1}]', '[["setup"]]', '[["call",{}]]']
)
def test_malformed_progress_is_optional(audit: ModuleType, tmp_path: Path, workers: str) -> None:
    junit = tmp_path / "junit.xml"
    junit.with_suffix(".progress").write_text(f'[1,"reports",2,{workers}]', encoding="ascii")
    assert audit._progress(junit) == "progress unavailable"
