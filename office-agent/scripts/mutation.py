#!/usr/bin/env python3
"""Mutation testing of the modules where a silent mistake is a security or data problem.

    python scripts/mutation.py list                       the module keys, one per line
    python scripts/mutation.py run KEY --out DIR          mutate one module, write DIR/KEY.json
                                                          and DIR/KEY-survivors.txt
    python scripts/mutation.py summary DIR [--expected JOBS_JSON | --job JOB]
                                                          a markdown table of the results
    python scripts/mutation.py changed-list --base SHA    the matrix jobs, as JSON
    python scripts/mutation.py changed --base SHA --out DIR [--module PATH]
                                                          mutate only the functions a pull request
                                                          changed, with the tests that reach them

mutmut changes the code (a `<` to `<=`, a deleted line) and runs the tests; a change no
test notices is a survivor. It reads one `[tool.mutmut]` section from the pyproject.toml
in the current directory, so each run happens in a scratch copy of `src/` and `tests/`
whose pyproject.toml gets a section naming that one module and the tests that own it.
Running the whole suite is wrong here: mutmut wraps every function in a trampoline, and
`tests/test_tool_deferral.py` reads tool schemas from function signatures.

`changed` is the pull request's run (`.github/workflows/mutation-changes.yml`): for each
module under `src/coscribe` whose functions the pull request changed (at most `CHANGED_MODULES`),
it picks the nearest tests in `ci_scope`'s import graph and runs only the mutants of the changed
functions, so the report is about the lines the pull request wrote. A module whose run passes
`CHANGED_BUDGET_S` is stopped and listed in the notes.

mutmut forks, so this runs on Linux only (the product is not affected). It is a report:
a survivor is a gap to turn into an issue, not a failure, and the exit code is 0 unless
mutmut itself broke.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "src/coscribe"

# key -> (module under src/coscribe, the pytest arguments that select its own tests)
MODULES: dict[str, tuple[str, list[str]]] = {
    "secret_store": (
        "runtime/secret_store.py",
        ["tests/test_secret_store.py", "tests/test_secret_redaction_properties.py"],
    ),
    "secrets": (
        "runtime/secrets.py",
        ["tests/test_secrets.py", "tests/test_secret_redaction_properties.py"],
    ),
    "exec_policy": ("runtime_lg/exec_policy.py", ["tests/test_exec_policy.py"]),
    "code_permissions": (
        "code_runtime/permissions.py",
        [
            "tests/web/test_settings.py",
            "tests/test_code_agent.py",
            "tests/test_code_permissions.py",
            "-k",
            "code_permissions or always_allowing",
        ],
    ),
    "script_guard": ("tools/exec/script_guard.py", ["tests/test_script_guard.py"]),
    "workflow_spec": ("workflow_spec/spec.py", ["tests/test_workflow_spec.py"]),
    "xlsx_calc": ("tools/office/xlsx/calc.py", ["tests/test_xlsx_calc.py"]),
}


CHANGED_MODULES = 5  # a pull request's run stays inside one job's time limit
# A changed module's mutmut run stops here, inside the job's `timeout-minutes` (60), so a slow
# one still ends with a note in the table instead of a killed job with no output.
CHANGED_BUDGET_S = 40 * 60
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.M)


def changed_lines(diff: str) -> set[int]:
    """The new-side line numbers a unified diff with `-U0` adds or changes.

    A hunk that only deletes has no new-side line; the lines on either side of
    the gap stand for it, so a function that only lost statements is still mutated."""
    lines: set[int] = set()
    for match in _HUNK.finditer(diff):
        start, count = int(match.group(1)), int(match.group(2) or 1)
        if count == 0:
            lines.update({start, start + 1} - {0})
        else:
            lines.update(range(start, start + count))
    return lines


def _functions(source: str) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    functions = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            functions[f"x_{node.name}__mutmut_"] = node
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                    functions[f"x\u01c1{node.name}\u01c1{item.name}__mutmut_"] = item
    return functions


def _without_local_attribute_annotations(
    function: ast.FunctionDef | ast.AsyncFunctionDef,
) -> str:
    # Python does not evaluate or store attribute annotations inside a function.
    executable = copy.copy(function)
    executable.body = [
        ast.Assign(targets=[statement.target], value=statement.value)
        if isinstance(statement, ast.AnnAssign)
        and isinstance(statement.target, ast.Attribute)
        and statement.value is not None
        else statement
        for statement in function.body
    ]
    return ast.dump(executable)


def mutant_prefixes(source: str, lines: set[int], before: str = "") -> list[str]:
    """Find mutmut's name prefixes for functions with executable changes.

    A nested definition is part of its parent. Mutmut leaves decorated functions alone
    except for lone static and class methods.
    """
    previous = _functions(before)
    prefixes = []
    for prefix, node in _functions(source).items():
        if not any(node.lineno <= line <= (node.end_lineno or node.lineno) for line in lines):
            continue
        if len(node.body) == 1:
            statement = node.body[0]
            if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
                if statement.value.value is Ellipsis:
                    continue
        decorators = [d.id for d in node.decorator_list if isinstance(d, ast.Name)]
        lone = len(node.decorator_list) == 1 and decorators in (["staticmethod"], ["classmethod"])
        if node.decorator_list and not lone:
            continue
        old = previous.get(prefix)
        if old and _without_local_attribute_annotations(
            old
        ) == _without_local_attribute_annotations(node):
            continue
        prefixes.append(prefix)
    return prefixes


def _toml_list(items: list[str]) -> str:
    return "[" + ", ".join(json.dumps(item) for item in items) + "]"


_TABLE_HEADER = re.compile(r"^\[\[?\s*([^\]]+?)\s*\]\]?\s*(?:#.*)?$")


def _without_mutmut_tables(config: str) -> str:
    """Drop every `[tool.mutmut]` table (and its subtables) from a pyproject.toml.

    The runner's own tests run inside a scratch copy whose pyproject.toml already holds the
    section this script wrote, and TOML refuses a table declared twice.
    """
    kept: list[str] = []
    skipping = False
    for line in config.splitlines(keepends=True):
        header = _TABLE_HEADER.match(line)
        if header:
            name = header.group(1).replace(" ", "")
            skipping = name == "tool.mutmut" or name.startswith("tool.mutmut.")
        if not skipping:
            kept.append(line)
    return "".join(kept)


def _prepare(work: Path, key: str) -> None:
    _prepare_module(work, *MODULES[key])


def _prepare_module(work: Path, module: str, pytest_args: list[str]) -> None:
    shutil.copytree(
        ROOT / "src",
        work / "src",
        ignore=shutil.ignore_patterns("__pycache__", "node_modules"),
    )
    shutil.copytree(ROOT / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    # A child process resolves the standalone adapter relative to its test file.
    for source in (ROOT / "packages").glob("*/src"):
        shutil.copytree(
            source, work / source.relative_to(ROOT), ignore=shutil.ignore_patterns("__pycache__")
        )
    # Some tests import the evaluations or a script, directly or through a helper, or read a budget.
    for folder in ("evals", "scripts", "quality"):
        if (ROOT / folder).is_dir():
            shutil.copytree(
                ROOT / folder, work / folder, ignore=shutil.ignore_patterns("__pycache__")
            )
    # The command sandbox's Codex tag, which a test compares with the code module's version. A
    # mutant's tests sit two folders below `work`, as office-agent's sit below the repository.
    tag = ROOT.parent / "office-agent-sandbox" / "CODEX_TAG"
    if tag.is_file():
        (work / tag.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy(tag, work / tag.parent.name / tag.name)
    # The desktop version tests execute the real cross-package build script.
    version_script = Path("office-agent-desktop/scripts/build_version.py")
    source = ROOT.parent / version_script
    if source.is_file():
        destination = work / version_script
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, destination)
    # test_install_from_repository reads the two marketplace indexes and the
    # plugin folders one level above the mutated checkout.
    for relative in ("plugins", ".agents/plugins", ".claude-plugin"):
        if (ROOT.parent / relative).is_dir():
            shutil.copytree(ROOT.parent / relative, work / relative)
    # Some tests read the frontend's sources (a connector's icon, a slide's script).
    if (ROOT / "frontend" / "src").is_dir():
        shutil.copytree(ROOT / "frontend" / "src", work / "frontend" / "src")
    # Tests that build the app need web/static/, a build output this job does not make.
    static = work / PACKAGE / "web" / "static"
    if not static.exists():
        static.mkdir(parents=True)
        (static / "index.html").write_text(
            "<!doctype html><html><head></head><body></body></html>\n",
            encoding="utf-8",
        )
    extras = ("evals", "scripts", "quality", "frontend", "packages")
    copied = [
        "src",
        *(folder for folder in extras if (work / folder).is_dir()),
    ]
    config = _without_mutmut_tables((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    # `also_copy = ["src"]` puts the whole package next to the mutated file; without it the
    # package would hold only that file and every other import would fail.
    config += (
        "\n[tool.mutmut]\n"
        f"source_paths = {_toml_list([f'{PACKAGE}/{module}'])}\n"
        f"also_copy = {_toml_list(copied)}\n"
        f"pytest_add_cli_args_test_selection = {_toml_list(pytest_args)}\n"
    )
    (work / "pyproject.toml").write_text(config, encoding="utf-8")
    readme = ROOT / "README.md"
    if readme.exists():
        shutil.copy(readme, work / "README.md")


def _mutmut(
    work: Path, *args: str, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Run mutmut in `work`; past `timeout` seconds its whole process group is killed (mutmut
    forks a worker per CPU) and the result's return code is None."""
    # mutmut hands pytest its tests as a set of strings, so their order follows the string
    # hash. A fixed seed runs them in the same order on every run, so a test that leaks state
    # into the next fails every time and the same command reproduces it.
    command = [sys.executable, "-m", "mutmut", *args]
    env = {**os.environ, "PYTHONHASHSEED": "0"}
    if timeout is None:
        return subprocess.run(
            command, cwd=work, env=env, text=True, capture_output=True, check=False
        )
    with subprocess.Popen(
        command,
        cwd=work,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
            code: int | None = process.returncode
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate()
            code = None
    return subprocess.CompletedProcess(command, code, stdout, stderr)


def run(key: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"mutation-{key}-") as tmp:
        work = Path(tmp)
        _prepare(work, key)
        result = _mutmut(work, "run")
        sys.stdout.write(result.stdout[-4000:])
        sys.stderr.write(result.stderr[-4000:])
        if _mutmut(work, "export-cicd-stats").returncode != 0:
            print(f"mutmut produced no results for {key}", file=sys.stderr)
            return 1
        stats = json.loads(
            (work / "mutants" / "mutmut-cicd-stats.json").read_text(encoding="utf-8")
        )
        listing = _mutmut(work, "results", "--all", "true").stdout
        survivors = [
            line.strip().rsplit(":", 1)[0]
            for line in listing.splitlines()
            if line.strip().endswith((": survived", ": no tests"))
        ]
        # mutmut exits 0 even when the tests fail before any mutation ("failed to collect
        # stats", a failing clean run), so the output and the counts decide.
        decided = sum(
            stats[field]
            for field in (
                "killed",
                "survived",
                "timeout",
                "no_tests",
                "suspicious",
                "skipped",
                "segfault",
            )
        )
        broken = "failed to" in (result.stdout + result.stderr) or decided != stats["total"]
        counts = {
            "module": f"{PACKAGE}/{MODULES[key][0]}",
            "mutants": stats["total"],
            "killed": stats["killed"],
            "survived": stats["survived"],
            "timeout": stats["timeout"],
            "no_tests": stats["no_tests"],
            "other": stats["suspicious"] + stats["segfault"] + stats["skipped"],
        }
        # The counts go out before the per-survivor diffs, which take a process each.
        if not broken and counts["mutants"]:
            (out / f"{key}.json").write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
        blocks: list[str] = []
        for name in survivors:
            shown = _mutmut(work, "show", name).stdout.strip()
            blocks.append(shown or f"# {name}")
    (out / f"{key}-survivors.txt").write_text(
        "\n\n".join(blocks) + ("\n" if blocks else ""), encoding="utf-8"
    )
    print(json.dumps(counts))
    # A run that tested nothing or stopped early means the setup broke, not that the tests
    # are perfect; no JSON is written, so the summary lists the module as missing.
    return 1 if broken or not counts["mutants"] else 0


def _own_tests(graph: Any, ci_scope: Any, path: str) -> list[str]:
    """The tests nearest the module in the import graph: those that import it, or else those
    that import a module that imports it, and so on outwards, stopping at the first ring that
    has a test.

    mutmut first runs every test it is given once, with tracing, in one process. Every test
    that reaches a module only through a long chain (a hundred files for a tool module, with
    the web app's) ran that step past the runner's memory and time, so the job died with no
    result; the nearest tests are the ones that call the changed functions. The tests that
    read the whole tree (`ALWAYS`) can't run in the scratch copy."""
    start = ci_scope.module_of(path)
    always = {
        ci_scope.module_of(ci_scope.PREFIX + t) for t in (*ci_scope.ALWAYS, *ci_scope.DOCS_TESTS)
    }
    users: dict[str, set[str]] = {}
    for module, edges in graph.imports.items():
        for name in edges:
            if not name.startswith("conftest:"):
                users.setdefault(name, set()).add(module)
    seen, ring = {start}, {start}
    while ring:
        ring = {user for name in ring for user in users.get(name, ()) if user not in seen}
        seen |= ring
        tests = sorted(
            graph.files[module][len(ci_scope.PREFIX) :]
            for module in ring
            if module.startswith("tests.")
            and module.rpartition(".")[2].startswith("test_")
            and module not in always
            and module in graph.files
        )
        if tests:
            return tests
    return []


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True
    ).stdout


def _changed_modules(base: str) -> list[tuple[str, list[str], list[str]]]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ci_scope

    changes = _git("diff", "--name-status", "--diff-filter=AM", base, "--", PACKAGE).splitlines()
    paths = sorted((path, status) for status, path in (line.split("\t", 1) for line in changes))
    graph = ci_scope.Graph.build(ROOT)
    picked = []
    for path, status in paths:
        if not path.endswith(".py"):
            continue
        rel = path.removeprefix("office-agent/")
        lines = changed_lines(_git("diff", "-U0", base, "--", rel))
        before = _git("show", f"{base}:{path}") if status == "M" else ""
        prefixes = mutant_prefixes((ROOT / rel).read_text(encoding="utf-8"), lines, before)
        tests = _own_tests(graph, ci_scope, path)
        if prefixes and tests:
            picked.append((rel.removeprefix(PACKAGE + "/"), prefixes, tests))
    if not picked and _git("diff", "--name-only", base, "--", "scripts/mutation.py").strip():
        # Exercise the runner itself on a real subprocess baseline when only the harness changes.
        picked.append(
            (
                "tools/office/pptx/engine/panel_revision.py",
                ["x_deck_version__mutmut_"],
                ["tests/test_local_deck_publish.py"],
            )
        )
        # web/app.py's own tests include this script's tests, which then run inside the
        # scratch copy this script made.
        app = f"office-agent/{PACKAGE}/web/app.py"
        picked.append(
            (
                "web/app.py",
                ["x__configured_models__mutmut_"],
                _own_tests(graph, ci_scope, app),
            )
        )
    return picked


SCRIPT_MODULE = "tools/exec/scripts.py"
SCRIPT_SHARDS = 4


def jobs_for(module: str) -> list[str]:
    if module == SCRIPT_MODULE:
        return [f"{module}:{i + 1}" for i in range(SCRIPT_SHARDS)]
    return [module]


def shard_ids(ids: list[str], job: str) -> list[str]:
    module, _, index = job.partition(":")
    if not index:
        return sorted(ids)
    return sorted(ids)[jobs_for(module).index(job) :: SCRIPT_SHARDS]


def _mutant_module_name(module: str) -> str:
    """Mutmut names functions in __init__.py after the package itself."""
    dotted = "coscribe." + module.removesuffix(".py").replace("/", ".")
    return dotted.removesuffix(".__init__")


# Run in the prepared project so mutmut reads the very same config as its CLI.
# 3.8.1 has no list-before-run command. Use its own generator and name formatter.
_LIST_IDS = """
import json, sys
from pathlib import Path
from mutmut.mutation.file_mutation import mutate_file_contents
from mutmut.utils.format_utils import get_mutant_name

path = Path(sys.argv[1])
names = mutate_file_contents(str(path), path.read_text(encoding="utf-8")).mutant_names
print(json.dumps([get_mutant_name(path, name) for name in names]))
"""


def _script_ids(work: Path, prefixes: tuple[str, ...]) -> list[str]:
    raw = subprocess.check_output(
        [sys.executable, "-c", _LIST_IDS, f"{PACKAGE}/{SCRIPT_MODULE}"], cwd=work, text=True
    )
    ids = sorted(name for name in json.loads(raw) if name.startswith(prefixes))
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Empty or duplicate scripts.py mutant IDs")
    return ids


def changed(base: str, out: Path, only_module: str | None = None) -> int:
    out.mkdir(parents=True, exist_ok=True)
    picked = _changed_modules(base)
    selected = picked[:CHANGED_MODULES]
    if only_module is not None:
        selected = [item for item in selected if item[0] == only_module.partition(":")[0]]
        if not selected:
            print(f"Module is outside the selected changes: {only_module}", file=sys.stderr)
            return 1
    notes = [f"Changed modules with changed functions: {len(picked)}"]
    if len(picked) > CHANGED_MODULES:
        notes.append(f"Only the first {CHANGED_MODULES} were mutated.")
    status = 0
    for module, prefixes, tests in selected:
        job = only_module or module
        key = module.removesuffix(".py").replace("/", ".") + job[len(module) :].replace(":", ".")
        dotted = _mutant_module_name(module)
        stems = tuple(f"{dotted}.{prefix}" for prefix in prefixes)
        with tempfile.TemporaryDirectory(prefix="mutation-changed-") as tmp:
            work = Path(tmp)
            _prepare_module(work, module, tests)
            split = job != module
            ids = _script_ids(work, stems) if split else []
            assigned = shard_ids(ids, job)
            # The work tree has a single mutation target. A wildcard on the module only
            # keeps mutmut's clean run on the full test selection, as with prefix filters.
            selectors = (
                ["*." + name.rsplit(".", 1)[1] for name in assigned]
                if split
                else [stem + "*" for stem in stems]
            )
            states: list[list[str]] = []
            collected: list[str] = []
            timed_out = False
            # An empty selector would tell mutmut to run the entire module.
            if selectors:
                result = _mutmut(work, "run", *selectors, timeout=CHANGED_BUDGET_S)
                sys.stdout.write(result.stdout[-2000:])
                timed_out = result.returncode is None
                if timed_out:
                    minutes = CHANGED_BUDGET_S // 60
                    notes.append(f"`{job}`: stopped after {minutes} minutes")
                    print(f"::warning::{job}: mutmut stopped after {minutes} minutes")
                elif result.returncode or "failed to" in (result.stdout + result.stderr).lower():
                    status = 1
                    notes.append(f"`{job}`: mutmut exited before producing results")
                    sys.stderr.write(result.stderr[-2000:])
                    continue
                stats = work / "mutants" / "mutmut-stats.json"
                # Killing a worker can interrupt a metadata write. Keep the timeout
                # diagnostic even when there is no readable partial result.
                if stats.is_file():
                    try:
                        collected = sorted(
                            json.loads(stats.read_text(encoding="utf-8"))["duration_by_test"]
                        )
                    except (KeyError, ValueError):
                        if not timed_out:
                            raise
                listing = _mutmut(work, "results", "--all", "true")
                if listing.returncode:
                    if timed_out:
                        continue
                    status = 1
                    notes.append(f"`{job}`: could not read mutmut results")
                    continue
                all_states = [
                    line.strip().rsplit(": ", 1)
                    for line in listing.stdout.splitlines()
                    if line.strip().startswith(stems) and ": " in line
                ]
                generated = sorted(name for name, _ in all_states)
                if not split:
                    ids = generated
                if not ids or ids != generated:
                    if timed_out:
                        continue
                    status = 1
                    notes.append(f"`{job}`: generated IDs disagree with the selection")
                    continue
                states = [pair for pair in all_states if pair[1] != "not checked"]
                if not timed_out and not states:
                    status = 1
                    notes.append(f"`{job}`: mutmut produced no result")
                    continue
            survivors = [name for name, state in states if state in ("survived", "no tests")]
            count = {state: sum(1 for _, s in states if s == state) for _, state in states}
            counts = {
                "module": f"{PACKAGE}/{module}",
                "job": job,
                "ids": ids,
                "tests": tests,
                "collected": collected,
                "timed_out": timed_out,
                "results": states,
                "mutants": len(states),
                "killed": count.get("killed", 0),
                "survived": count.get("survived", 0),
                "timeout": count.get("timeout", 0),
                "no_tests": count.get("no tests", 0),
            }
            (out / f"{key}.json").write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
            blocks = [
                _mutmut(work, "show", name).stdout.strip() or f"# {name}" for name in survivors
            ]
        (out / f"{key}-survivors.txt").write_text(
            "\n\n".join(blocks) + ("\n" if blocks else ""), encoding="utf-8"
        )
    (out / "notes.txt").write_text("\n".join(notes) + "\n", encoding="utf-8")
    return status


def _changed_summary(
    rows: list[Path], expected: list[str], notes: list[str], *, individual: bool, matrix_result: str
) -> str:
    """Use the original matrix, since a cancelled runner may upload nothing at all."""
    problems: list[str] = []
    if matrix_result != "success":
        problems.append(f"Mutation jobs did not finish successfully ({matrix_result})")
    if not expected or len(expected) != len(set(expected)):
        problems.append("Missing or duplicate jobs in the plan")
    if not individual:
        planned = {job for item in expected for job in jobs_for(item.partition(":")[0])}
        if set(expected) != planned:
            problems.append("The plan does not contain every shard")
    manifests: dict[str, tuple[list[str], list[str]]] = {}
    collected: dict[str, list[str]] = {}
    reported: set[str] = set()
    seen: set[str] = set()
    outcomes: list[str] = []
    planned_count = 0
    table = [
        "| Job | Results / planned | Killed | Survived | Timed out | No tests |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for path in rows:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            job = data["job"]
            if job not in expected or job in seen:
                problems.append(f"Unexpected or duplicate job: `{job}`")
                continue
            seen.add(job)
            module = job.partition(":")[0]
            ids = data["ids"]
            expected_module = _mutant_module_name(module)
            if data["module"] != f"{PACKAGE}/{module}" or any(
                not isinstance(name, str) or name.rpartition(".")[0] != expected_module
                for name in ids
            ):
                problems.append(f"`{job}` has results for another module")
            assigned = shard_ids(ids, job)
            results = data["results"]
            names = [name for name, _ in results]
            states = [state for _, state in results]
            outcomes.extend(states)
            planned_count += len(assigned)
            if data["timed_out"] or data.get("timeout") or "timeout" in states:
                problems.append(f"`{job}` timed out")
            if not ids or len(ids) != len(set(ids)) or sorted(names) != assigned:
                problems.append(f"`{job}` has missing, duplicate or unexpected IDs")
            if set(states) - {"killed", "survived", "no tests", "timeout"}:
                problems.append(f"`{job}` has unresolved results")
            if reported.intersection(names):
                problems.append(f"`{job}` repeated IDs from another job")
            reported.update(names)
            manifest = (ids, data["tests"])
            if not all(manifest) or manifests.setdefault(module, manifest) != manifest:
                problems.append(f"`{job}` has missing or inconsistent manifests")
            tests = data["collected"]
            if assigned and (not tests or collected.setdefault(module, tests) != tests):
                problems.append(f"`{job}` has a missing or different test collection")
            table.append(
                f"| `{job}` | {len(names)} / {len(assigned)} | {states.count('killed')} "
                f"| {states.count('survived')} | {states.count('timeout')} "
                f"| {states.count('no tests')} |"
            )
        except (KeyError, TypeError, ValueError):
            problems.append(f"Unreadable result: `{path.name}`")
    problems.extend(f"Missing job: `{job}`" for job in expected if job not in seen)
    status = "Job complete" if individual else "Complete"
    if problems:
        status = "Incomplete"
    elif not individual:
        table.append(
            f"| **Total** | {len(outcomes)} / {planned_count} | {outcomes.count('killed')} "
            f"| {outcomes.count('survived')} | {outcomes.count('timeout')} "
            f"| {outcomes.count('no tests')} |"
        )
    return "\n".join([f"## Mutation testing — **{status}**", "", *table, "", *problems, *notes, ""])


def summary(
    directory: Path,
    expected: list[str] | None = None,
    *,
    job: str | None = None,
    matrix_result: str = "success",
) -> str:
    rows = sorted(directory.glob("**/*.json"))
    note_files = sorted(directory.glob("**/notes.txt"))
    if expected is not None or job or note_files:
        notes = dict.fromkeys(
            line for p in note_files for line in p.read_text(encoding="utf-8").splitlines()
        )
        return _changed_summary(
            rows,
            [job] if job else expected or [],
            list(notes),
            individual=bool(job),
            matrix_result=matrix_result,
        )
    lines = [
        "## Mutation testing",
        "",
        "| Module | Mutants | Killed | Survived | Timed out | No test reaches it |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    totals = dict.fromkeys(("mutants", "killed", "survived", "timeout", "no_tests"), 0)
    for path in rows:
        data = json.loads(path.read_text(encoding="utf-8"))
        for field in totals:
            totals[field] += data[field]
        lines.append(
            f"| `{data['module']}` | {data['mutants']} | {data['killed']} | {data['survived']} "
            f"| {data['timeout']} | {data['no_tests']} |"
        )
    lines.append(
        f"| **Total** | {totals['mutants']} | {totals['killed']} | {totals['survived']} "
        f"| {totals['timeout']} | {totals['no_tests']} |"
    )
    missing = sorted(set(MODULES) - {p.stem for p in rows})
    if missing:
        lines += ["", "No result for: " + ", ".join(f"`{key}`" for key in missing)]
    lines += [
        "",
        "The survivor lists (each with its diff) are in the `mutation-survivors` artifact.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    run_parser = sub.add_parser("run")
    run_parser.add_argument("key", choices=sorted(MODULES))
    run_parser.add_argument("--out", type=Path, required=True)
    summary_parser = sub.add_parser("summary")
    summary_parser.add_argument("directory", type=Path)
    summary_parser.add_argument("--expected", type=json.loads)
    summary_parser.add_argument("--job")
    summary_parser.add_argument("--matrix-result", default="success")
    changed_list_parser = sub.add_parser("changed-list")
    changed_list_parser.add_argument("--base", required=True)
    changed_parser = sub.add_parser("changed")
    changed_parser.add_argument("--base", required=True)
    changed_parser.add_argument("--out", type=Path, required=True)
    changed_parser.add_argument("--module")
    args = parser.parse_args()
    if args.command == "list":
        print("\n".join(MODULES))
        return 0
    if args.command == "run":
        return run(args.key, args.out)
    if args.command == "changed-list":
        selected = _changed_modules(args.base)[:CHANGED_MODULES]
        print(json.dumps([job for module, _, _ in selected for job in jobs_for(module)]))
        return 0
    if args.command == "changed":
        return changed(args.base, args.out, args.module)
    sys.stdout.write(
        summary(args.directory, args.expected, job=args.job, matrix_result=args.matrix_result)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
