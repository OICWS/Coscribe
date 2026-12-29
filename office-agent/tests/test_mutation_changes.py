"""scripts/mutation.py's pull request run: which functions a diff changed, in mutmut's names."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mutation.py"


@pytest.fixture(scope="module")
def mutation() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mutation", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["mutation"] = module
    spec.loader.exec_module(module)
    return module


def test_the_new_side_lines_of_each_hunk_are_the_changed_ones(mutation: ModuleType) -> None:
    diff = (
        "--- a/x.py\n+++ b/x.py\n"
        "@@ -3 +3 @@ def a():\n-    return 1\n+    return 2\n"
        "@@ -10,0 +11,2 @@\n+x = 1\n+y = 2\n"
        "@@ -20,3 +22,0 @@\n-gone\n-gone\n-gone\n"
    )
    assert mutation.changed_lines(diff) == {3, 11, 12, 22, 23}


def test_a_function_that_only_lost_lines_is_still_mutated(mutation: ModuleType) -> None:
    before = "def check(value):\n    if value < 0:\n        raise ValueError\n    return value\n"
    after = "def check(value):\n    return value\n"
    diff = "@@ -2,2 +1,0 @@\n-    if value < 0:\n-        raise ValueError\n"
    assert before != after
    assert mutation.mutant_prefixes(after, mutation.changed_lines(diff)) == ["x_check__mutmut_"]


SOURCE = """\
def untouched():
    return 1


def changed(value):
    def inner():
        return value
    return inner()


class Box:
    size = 1

    def kept(self):
        return 1

    async def grown(self):
        return 2
"""


def test_a_changed_line_names_its_function_or_method_as_mutmut_does(
    mutation: ModuleType,
) -> None:
    # Line 7 is inside the nested `inner`: mutmut mutates it as part of `changed`.
    # Line 12 is a class attribute, in no function.
    assert mutation.mutant_prefixes(SOURCE, {7, 12, 18}) == [
        "x_changed__mutmut_",
        "xǁBoxǁgrown__mutmut_",
    ]
    assert mutation.mutant_prefixes(SOURCE, set()) == []


def test_a_decorated_function_is_not_asked_for_since_mutmut_leaves_it_alone(
    mutation: ModuleType,
) -> None:
    source = (
        "@cache\ndef cached():\n    return 1\n\n\n"
        "class Box:\n"
        "    @recorded\n    async def turn(self):\n        return 2\n\n"
        "    @staticmethod\n    def make():\n        return 3\n"
    )

    assert mutation.mutant_prefixes(source, {3, 9, 13}) == ["xǁBoxǁmake__mutmut_"]


def test_protocol_method_declarations_have_no_mutants(mutation: ModuleType) -> None:
    source = "class Host(Protocol):\n    async def deliver(self) -> None: ...\n"
    assert mutation.mutant_prefixes(source, {2}) == []


def test_an_attribute_annotation_alone_does_not_mutate_a_method(mutation: ModuleType) -> None:
    before = "class Session:\n    def __init__(self):\n        self.items: list[str] = []\n"
    after = before.replace("list[str]", "list[Note]")
    assert mutation.mutant_prefixes(after, {3}, before) == []
    changed = after.replace("= []", "= [Note()]")
    assert mutation.mutant_prefixes(changed, {3}, before) == ["xǁSessionǁ__init____mutmut_"]


def test_mutmut_runs_its_tests_in_the_same_order_every_time(
    mutation: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: dict[str, object] = {}

    def run(command: list[str], **kwargs: object) -> object:
        seen.update(kwargs)
        return None

    monkeypatch.setenv("PYTHONHASHSEED", "random")
    monkeypatch.setattr(mutation.subprocess, "run", run)
    mutation._mutmut(tmp_path, "run")
    env = seen["env"]
    assert isinstance(env, dict) and env["PYTHONHASHSEED"] == "0"
    assert env["PATH"] == mutation.os.environ["PATH"]


def test_the_tests_picked_are_the_nearest_ring_that_has_one(mutation: ModuleType) -> None:
    # A tool module imported only by its toolkit: the toolkit's tests, not every test that
    # reaches the toolkit through the app.
    class Scope:
        PREFIX = "office-agent/"
        ALWAYS = ("tests/test_ratchet.py",)
        DOCS_TESTS = ()

        @staticmethod
        def module_of(path: str) -> str:
            return path.removeprefix("office-agent/").removesuffix(".py").replace("/", ".")

    class Graph:
        imports = {
            "coscribe.tools.files": {"coscribe.tools._search"},
            "coscribe.web.app": {"coscribe.tools.files"},
            "tests.test_files": {"coscribe.tools.files", "conftest:coscribe.tools._search"},
            "tests.test_app": {"coscribe.web.app"},
            "tests.test_ratchet": {"coscribe.tools._search"},
        }
        files = {name: "office-agent/" + name.replace(".", "/") + ".py" for name in imports}

    picked = mutation._own_tests(Graph, Scope, "office-agent/coscribe/tools/_search.py")
    assert picked == ["tests/test_files.py"]


@pytest.mark.skipif(sys.platform == "win32", reason="mutmut forks: the job runs on Linux")
def test_a_mutmut_run_past_its_budget_is_stopped_with_its_workers(
    mutation: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    script = tmp_path / "slow.py"
    script.write_text(
        "import os, time\nif os.fork() == 0:\n    time.sleep(60)\ntime.sleep(60)\n",
        encoding="utf-8",
    )
    real_popen = mutation.subprocess.Popen

    def popen(command: list[str], **kwargs: object) -> object:
        return real_popen([sys.executable, str(script)], **kwargs)

    monkeypatch.setattr(mutation.subprocess, "Popen", popen)
    started = time.monotonic()
    result = mutation._mutmut(tmp_path, "run", timeout=0.5)
    # The forked worker holds the output pipe: had it lived, this would wait for its sleep.
    assert result.returncode is None and time.monotonic() - started < 30


def test_mcp_child_can_resolve_the_adapter_in_the_mutant_tree(
    mutation: ModuleType, tmp_path: Path
) -> None:
    import tomllib

    mutation._prepare_module(
        tmp_path, "tools/office/pptx/engine/panel_revision.py", ["tests/test_local_deck_publish.py"]
    )
    config = tomllib.loads((tmp_path / "pyproject.toml").read_text(encoding="utf-8"))
    assert "packages" in config["tool"]["mutmut"]["also_copy"]
    assert (tmp_path / "packages/coscribe-mcp/src/coscribe_mcp/decks.py").is_file()
    # tests/test_openxml_schema.py reads its budget there.
    assert "quality" in config["tool"]["mutmut"]["also_copy"]
    assert (tmp_path / "quality/budgets.json").is_file()


def test_a_mutant_can_read_the_command_sandboxs_codex_tag(
    mutation: ModuleType, tmp_path: Path
) -> None:
    mutation._prepare_module(tmp_path, "code_runtime/launch.py", ["tests/test_command_sandbox.py"])
    # tests/test_command_sandbox.py reads it two folders above itself, in mutants/tests/.
    copied = tmp_path / "mutants" / "tests" / "x.py"
    tag = copied.parents[2] / "office-agent-sandbox" / "CODEX_TAG"
    assert tag.read_text(encoding="utf-8") == (
        mutation.ROOT.parent / "office-agent-sandbox" / "CODEX_TAG"
    ).read_text(encoding="utf-8")


def test_a_mutant_can_read_the_desktop_version_build_script(
    mutation: ModuleType, tmp_path: Path
) -> None:
    mutation._prepare_module(
        tmp_path, "web/routes/settings/version.py", ["tests/test_desktop_version.py"]
    )
    copied = tmp_path / "mutants" / "tests" / "test_desktop_version.py"
    relative = Path("office-agent-desktop/scripts/build_version.py")
    assert (copied.parents[2] / relative).read_bytes() == (
        mutation.ROOT.parent / relative
    ).read_bytes()


def test_a_mutmut_table_already_in_the_project_is_replaced(
    mutation: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tomllib

    # The runner's own tests run inside a scratch copy whose pyproject.toml already has one.
    root = tmp_path / "root"
    for folder in ("src", "tests"):
        (root / folder).mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "x"\n\n'
        '[tool.mutmut]\nsource_paths = ["src/coscribe/old.py"]\n\n'
        "[tool.mutmut.extra]\nkept = false\n\n"
        "[tool.ruff]\nline-length = 100\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(mutation, "ROOT", root)
    work = tmp_path / "work"
    mutation._prepare_module(work, "web/app.py", ["tests/test_web_routes.py"])
    config = tomllib.loads((work / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["tool"]["mutmut"]["source_paths"] == ["src/coscribe/web/app.py"]
    assert "extra" not in config["tool"]["mutmut"]
    assert config["tool"]["ruff"] == {"line-length": 100}
    assert config["project"]["name"] == "x"


def test_a_harness_only_change_runs_the_runners_tests_in_its_own_copy(
    mutation: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def git(*args: str) -> str:
        return "scripts/mutation.py\n" if "--name-only" in args else ""

    monkeypatch.setattr(mutation, "_git", git)
    # The import graph of the scratch copy this may run in is not the repository's.
    monkeypatch.setattr(mutation, "_own_tests", lambda graph, ci_scope, path: [path])
    picked = {module: tests for module, _, tests in mutation._changed_modules("base")}
    assert "tools/office/pptx/engine/panel_revision.py" in picked
    assert picked["web/app.py"] == ["office-agent/src/coscribe/web/app.py"]


def test_only_scripts_splits_mutants_by_sorted_full_id(mutation: ModuleType) -> None:
    module = "tools/exec/scripts.py"
    jobs = mutation.jobs_for(module)
    assert jobs == [f"{module}:{i}" for i in range(1, 5)]
    ids = [
        f"coscribe.tools.exec.scripts.x_{name}__mutmut_{i}"
        for name in ("write", "read")
        for i in (3, 2, 10, 1, 4)
    ]
    assert [mutation.shard_ids(ids, job) for job in jobs] == [sorted(ids)[i::4] for i in range(4)]
    assert mutation.jobs_for("web/app.py") == ["web/app.py"]
    assert mutation.shard_ids(sorted(ids), "web/app.py") == sorted(ids)


@pytest.mark.parametrize(
    "module, canonical",
    [
        ("web/routes/settings/__init__.py", "coscribe.web.routes.settings"),
        ("web/routes/settings/version.py", "coscribe.web.routes.settings.version"),
    ],
)
def test_worker_selects_and_reports_every_canonical_router_mutant(
    mutation: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    module: str,
    canonical: str,
) -> None:
    import subprocess

    prefix = f"{canonical}.x_router__mutmut_"
    ids = [prefix + str(i) for i in range(1, 4)]
    tests = ["tests/test_desktop_version.py"]

    def run(work: Path, command: str, *args: str, **kwargs: int) -> subprocess.CompletedProcess:
        if command == "run":
            assert args == (prefix + "*",)
            assert kwargs["timeout"] == mutation.CHANGED_BUDGET_S
            stats = work / "mutants" / "mutmut-stats.json"
            stats.parent.mkdir()
            stats.write_text(
                json.dumps({"duration_by_test": {"demo::test_router": 1.0}}),
                encoding="utf-8",
            )
            return subprocess.CompletedProcess([], 0, "", "")
        assert command == "results"
        listing = "\n".join(f"{name}: killed" for name in ids)
        listing += f"\n{canonical}.x_other__mutmut_1: not checked"
        return subprocess.CompletedProcess([], 0, listing, "")

    monkeypatch.setattr(
        mutation, "_changed_modules", lambda base: [(module, ["x_router__mutmut_"], tests)]
    )
    monkeypatch.setattr(mutation, "_prepare_module", lambda *args: None)
    monkeypatch.setattr(mutation, "_mutmut", run)
    assert mutation.changed("base", tmp_path, module) == 0
    report = next(tmp_path.glob("*.json"))
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["module"] == f"src/coscribe/{module}"
    assert data["ids"] == ids
    assert data["results"] == [[name, "killed"] for name in ids]
    assert data["tests"] == tests
    assert data["collected"] == ["demo::test_router"]
    assert "**Job complete**" in mutation.summary(tmp_path, job=module)
    assert "**Complete**" in mutation.summary(tmp_path, [module])

    # A package's canonical name is a prefix of its children, but the
    # manifest must not accept another module's mutant as a router result.
    foreign = f"{canonical}.child.x_router__mutmut_1"
    data["ids"][0] = foreign
    data["results"][0][0] = foreign
    report.write_text(json.dumps(data), encoding="utf-8")
    summary = mutation.summary(tmp_path, job=module)
    assert "**Incomplete**" in summary
    assert "results for another module" in summary
    assert "**Incomplete**" in mutation.summary(tmp_path, [module])


@pytest.mark.parametrize(
    "problem",
    [
        None,
        "missing shard",
        "duplicate",
        "overlap",
        "job timeout",
        "cancelled matrix",
        "mutant timeout",
        "missing result",
        "missing ids",
        "changed manifest",
        "false empty shard",
        "changed tests",
        "changed collection",
        "unknown state",
    ],
)
def test_complete_requires_one_result_per_mutant_and_the_same_test_suite(
    mutation: ModuleType, tmp_path: Path, problem: str | None
) -> None:
    jobs = mutation.jobs_for(mutation.SCRIPT_MODULE)
    ids = [f"coscribe.tools.exec.scripts.x_run__mutmut_{i}" for i in range(1, 3)]
    # Two jobs legitimately have nothing to run but must still report their manifests.
    for i, job in enumerate(jobs):
        if i == 3 and problem == "missing shard":
            continue
        results = [[name, "killed"] for name in ids[i::4]]
        report = {
            "module": "src/coscribe/tools/exec/scripts.py",
            "job": job,
            "ids": ids,
            "results": results,
            "timed_out": False,
            "tests": ["tests/test_scripts.py"],
            "collected": ["tests/test_scripts.py::test_run"] if results else [],
        }
        if i == 0:
            if problem == "duplicate":
                results.append(results[0])
            elif problem == "overlap":
                # Aggregate counts still match, but one mutant was never run.
                results[0][0] = ids[1]
            elif problem == "job timeout":
                report["timed_out"] = True
            elif problem == "mutant timeout":
                results[0][1] = "timeout"
            elif problem == "missing result":
                results.clear()
            elif problem == "missing ids":
                del report["ids"]
            elif problem == "changed manifest":
                report["ids"] = ids[:1]
            elif problem == "changed tests":
                report["tests"] = ["tests/test_other.py"]
            elif problem == "changed collection":
                report["collected"] = ["tests/test_scripts.py::test_other"]
            elif problem == "unknown state":
                results[0][1] = "unknown"
        if i == 1 and problem == "false empty shard":
            report["ids"] = ids[:1]
            report["collected"] = []
            results.clear()
        report.update(
            mutants=len(results),
            killed=sum(state == "killed" for _, state in results),
            survived=0,
            timeout=sum(state == "timeout" for _, state in results),
            no_tests=0,
        )
        folder = tmp_path / f"shard-{i}"
        folder.mkdir()
        (folder / "report.json").write_text(json.dumps(report), encoding="utf-8")

    matrix_result = "cancelled" if problem == "cancelled matrix" else "success"
    summary = mutation.summary(tmp_path, expected=jobs, matrix_result=matrix_result)
    assert ("**Incomplete**" if problem else "**Complete**") in summary
    if not problem:
        assert "| **Total** | 2 / 2 | 2 | 0 | 0 | 0 |" in summary


@pytest.mark.parametrize("timeout", [False, True])
def test_worker_preserves_wildcard_clean_run_and_reports_only_assigned_ids(
    mutation: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, timeout: bool
) -> None:
    import subprocess

    module = mutation.SCRIPT_MODULE
    job = mutation.jobs_for(module)[0]
    prefix = "coscribe.tools.exec.scripts.x_check__mutmut_"
    ids = [prefix + str(i) for i in range(1, 6)]
    tests = ["tests/test_scripts_tool.py"]
    calls = []

    def run(work: Path, command: str, *args: str, **kwargs: int) -> subprocess.CompletedProcess:
        calls.append((command, args))
        if command == "run":
            assert kwargs["timeout"] == mutation.CHANGED_BUDGET_S
            stats = work / "mutants" / "mutmut-stats.json"
            stats.parent.mkdir()
            stats.write_text(
                "{" if timeout else json.dumps({"duration_by_test": {"demo::test_add": 1.0}}),
                encoding="utf-8",
            )
            return subprocess.CompletedProcess([], None if timeout else 0, "", "")
        assert command == "results"
        listing = "\n".join(
            f"{name}: {'killed' if name in ids[::4] else 'not checked'}" for name in ids
        )
        return subprocess.CompletedProcess([], 1 if timeout else 0, listing, "")

    monkeypatch.setattr(
        mutation, "_changed_modules", lambda base: [(module, ["x_check__mutmut_"], tests)]
    )
    monkeypatch.setattr(mutation, "_prepare_module", lambda *args: None)
    monkeypatch.setattr(mutation, "_script_ids", lambda work, stems: ids)
    monkeypatch.setattr(mutation, "_mutmut", run)
    assert mutation.changed("base", tmp_path, job) == 0
    assert calls[0] == ("run", ("*.x_check__mutmut_1", "*.x_check__mutmut_5"))
    assert "**Incomplete**" in mutation.summary(tmp_path, [job])
    if timeout:
        assert "stopped after" in mutation.summary(tmp_path, job=job)
    else:
        assert "**Job complete**" in mutation.summary(tmp_path, job=job)
        data = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
        assert data["results"] == [[name, "killed"] for name in ids[::4]]
        assert data["tests"] == tests
        assert data["collected"] == ["demo::test_add"]
