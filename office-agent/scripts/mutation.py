#!/usr/bin/env python3
"""Mutation testing of the modules where a silent mistake is a security or data problem.

    python scripts/mutation.py list                       the module keys, one per line
    python scripts/mutation.py run KEY --out DIR          mutate one module, write DIR/KEY.json
                                                          and DIR/KEY-survivors.txt
    python scripts/mutation.py summary DIR                a markdown table of every DIR/*.json
    python scripts/mutation.py changed-list --base SHA    the modules to run, as JSON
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
    # Some tests import the evaluations or a script, directly or through a helper.
    for folder in ("evals", "scripts"):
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
    extras = ("evals", "scripts", "frontend", "packages")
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
        picked.append((
            "tools/office/pptx/engine/panel_revision.py",
            ["x_deck_version__mutmut_"],
            ["tests/test_local_deck_publish.py"],
        ))
        # web/app.py's own tests include this script's tests, which then run inside the
        # scratch copy this script made.
        app = f"office-agent/{PACKAGE}/web/app.py"
        picked.append((
            "web/app.py",
            ["x__configured_models__mutmut_"],
            _own_tests(graph, ci_scope, app),
        ))
    return picked


def changed(base: str, out: Path, only_module: str | None = None) -> int:
    """Mutate the functions this checkout changed since `base`; a report, like `run`."""
    out.mkdir(parents=True, exist_ok=True)
    picked = _changed_modules(base)
    selected = picked[:CHANGED_MODULES]
    if only_module is not None:
        selected = [item for item in selected if item[0] == only_module]
        if not selected:
            print(f"Module is outside the selected changes: {only_module}", file=sys.stderr)
            return 1
    notes = [f"Changed modules with changed functions: {len(picked)}"]
    if len(picked) > CHANGED_MODULES:
        notes.append(f"Only the first {CHANGED_MODULES} were mutated.")
    status = 0
    for module, prefixes, tests in selected:
        key = module.removesuffix(".py").replace("/", ".")
        dotted = "coscribe." + key
        with tempfile.TemporaryDirectory(prefix="mutation-changed-") as tmp:
            work = Path(tmp)
            _prepare_module(work, module, tests)
            result = _mutmut(
                work,
                "run",
                *(f"{dotted}.{prefix}*" for prefix in prefixes),
                timeout=CHANGED_BUDGET_S,
            )
            sys.stdout.write(result.stdout[-2000:])
            if result.returncode is None:
                # Too slow to finish here is a property of the tests, not a broken change.
                minutes = CHANGED_BUDGET_S // 60
                notes.append(f"`{PACKAGE}/{module}`: stopped after {minutes} minutes, no result")
                print(f"::warning::{PACKAGE}/{module}: mutmut stopped after {minutes} minutes")
                continue
            if result.returncode or "failed to" in (result.stdout + result.stderr).lower():
                status = 1
                notes.append(f"`{PACKAGE}/{module}`: mutmut exited before producing results")
                sys.stderr.write(result.stderr[-2000:])
                continue
            listing = _mutmut(work, "results", "--all", "true").stdout
            states = [
                line.strip().rsplit(": ", 1)
                for line in listing.splitlines()
                if any(f"{dotted}.{prefix}" in line for prefix in prefixes)
                and ": " in line
                and not line.strip().endswith(": not checked")
            ]
            if not states:
                status = 1
                notes.append(f"`{PACKAGE}/{module}`: mutmut produced no result")
                continue
            survivors = [name for name, state in states if state in ("survived", "no tests")]
            count = {state: sum(1 for _, s in states if s == state) for _, state in states}
            counts = {
                "module": f"{PACKAGE}/{module}",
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


def summary(directory: Path) -> str:
    rows = sorted(directory.glob("**/*.json"))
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
    note_files = sorted(directory.glob("**/notes.txt"))
    if note_files:  # a pull request's `changed` run, which has no fixed module list
        notes = dict.fromkeys(
            note for path in note_files for note in path.read_text(encoding="utf-8").splitlines()
        )
        lines += ["", *notes]
        return "\n".join(lines) + "\n"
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
        print(json.dumps([module for module, _, _ in selected]))
        return 0
    if args.command == "changed":
        return changed(args.base, args.out, args.module)
    sys.stdout.write(summary(args.directory))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
