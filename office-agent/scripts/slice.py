"""Print the slice a session needs to change one file: its component, the card, the interface,
the tests and the dependents. `docs/components.md` is the map; this is the map applied to a path.

    python scripts/slice.py src/coscribe/tools/office/docx/tools.py
    python scripts/slice.py office-agent/frontend/src/App.tsx
"""

from __future__ import annotations

import ast
import re
import shlex
import sys
from pathlib import Path
from typing import NotRequired, TypedDict, cast

ROOT = Path(__file__).resolve().parents[2]
SRC = "office-agent/src/"
CHARS_PER_TOKEN = 4
BUDGET_FILES = 15
BUDGET_TOKENS = 150_000


class Check(TypedDict):
    cwd: str
    run: str
    requires: str
    tests: NotRequired[list[str]]
    path: NotRequired[str]


def components() -> list[dict[str, object]]:
    # Direct execution and review_pack's file loader both lack a package context.
    app = str(ROOT / "office-agent")
    if not __package__ and app not in sys.path:
        sys.path.insert(0, app)
    from scripts.gen_components import load

    return load()


def repo_path(argument: str) -> str:
    """The path relative to the repository root, whichever directory it was typed from."""
    path = Path(argument)
    if not path.is_absolute():
        for base in (Path.cwd(), ROOT, ROOT / "office-agent"):
            if (base / path).exists():
                path = (base / path).resolve()
                break
    return path.resolve().relative_to(ROOT).as_posix()


def owning_component(path: str, items: list[dict[str, object]]) -> dict[str, object] | None:
    """The component with the longest path that contains `path`."""
    best = None
    for item in items:
        base = str(item["path"])
        if (path == base or path.startswith(base.rstrip("/") + "/")) and (
            best is None or len(base) > len(str(best["path"]))
        ):
            best = item
    return best


def module_name(path: str) -> str | None:
    if not path.startswith(SRC) or not path.endswith(".py"):
        return None
    parts = path.removeprefix(SRC).removesuffix(".py").split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _all_of(init: Path) -> list[str]:
    for node in ast.parse(init.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets
        ):
            return [str(ast.literal_eval(e)) for e in getattr(node.value, "elts", [])]
    return []


def public_names(component: dict[str, object]) -> tuple[list[str], int]:
    """`__all__` of a package, read from the source so nothing is imported: the names that are
    its own, and how many more it re-exports from sub-components (their cards list them)."""
    path = ROOT / str(component["path"])
    init = path if path.suffix == ".py" else path / "__init__.py"
    if not init.is_file():
        return [], 0
    names = _all_of(init)
    if path.suffix == ".py":
        return names, 0
    reexported: set[str] = set()
    for child in path.glob("**/__init__.py"):
        if child.parent != path:
            reexported.update(_all_of(child))
    own = [name for name in names if name not in reexported]
    return own, len(names) - len(own)


def card_tests(card: Path) -> list[str]:
    """The test paths the card's `## Tests` section names."""
    text = card.read_text(encoding="utf-8")
    match = re.search(r"^## Tests\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    found = re.findall(r"`((?:office-agent/)?tests/[\w/.*-]+)`", match.group(1) if match else "")
    return [name.removeprefix("office-agent/") for name in found]


def tests_importing(module: str) -> list[str]:
    """Test files that name the module (by text, not by running them)."""
    pattern = re.compile(rf"\b{re.escape(module)}\b")
    return [
        test.relative_to(ROOT).as_posix()
        for test in sorted((ROOT / "office-agent" / "tests").rglob("test_*.py"))
        if pattern.search(test.read_text(encoding="utf-8", errors="replace"))
    ]


def sibling_tests(path: str) -> list[str]:
    """A frontend file's unit tests sit next to it: `x.ts` has `x.test.ts`."""
    base = ROOT / path
    return [
        sibling.relative_to(ROOT).as_posix()
        for sibling in sorted(base.parent.glob(f"{base.stem}.test.*"))
    ]


def typescript_users(path: str) -> tuple[list[str], list[str]]:
    """Direct local importers are leads for review, not a complete runtime dependency graph."""
    from scripts.ratchet import typescript_imports

    tests: list[str] = []
    users: list[str] = []
    source = ROOT / path
    for folder in ("office-agent/frontend/src", "office-agent-desktop/src"):
        if source.suffix not in (".ts", ".tsx") or not source.is_relative_to(ROOT / folder):
            continue
        for other in sorted((ROOT / folder).rglob("*.ts*")):
            if other.suffix in (".ts", ".tsx") and source in typescript_imports(other):
                group = tests if ".test." in other.name else users
                group.append(other.relative_to(ROOT).as_posix())
    return tests, users


def checks_for(
    component: dict[str, object], items: list[dict[str, object]], path: str
) -> tuple[list[str], list[str], list[str]]:
    """Resolve local examples as data. Never execute commands from a proposed map."""
    tests: list[str] = []
    commands: list[str] = []
    gaps: list[str] = []
    # One hop catches a changed engine breaking its adapter. Examples may point back
    # to the same component, so never recurse through the consumers.
    checks = list(cast(list[Check], component.get("checks", [])))
    seen = {component["name"]}
    for example in cast(list[str], component.get("consumers", [])):
        owner = owning_component(example, items)
        if owner and owner["name"] not in seen:
            checks.extend(cast(list[Check], owner.get("checks", [])))
            seen.add(owner["name"])
    for check in checks:
        if check.get("path", path) != path:
            continue
        cwd = ROOT / check["cwd"]
        if not cwd.is_dir() or not cwd.resolve().is_relative_to(ROOT):
            gaps.append(f"missing check directory: {check['cwd']}")
            continue
        files: list[str] = []
        for pattern in check.get("tests", []):
            if not Path(pattern).parts or Path(pattern).anchor or ".." in Path(pattern).parts:
                gaps.append(f"expected a test pattern relative to {check['cwd']}: {pattern}")
                break
            matches = [
                f
                for f in sorted(cwd.glob(pattern))
                if f.is_file() and f.resolve().is_relative_to(cwd.resolve())
            ]
            if not matches:
                # Dropping the final argument could turn a targeted check into a different run.
                gaps.append(f"no tests match {check['cwd']}/{pattern}")
                break
            files.extend(f.relative_to(cwd).as_posix() for f in matches)
            tests.extend(f.relative_to(ROOT).as_posix() for f in matches)
        else:
            command = f"cd {shlex.quote(check['cwd'])} && {check['run']} {shlex.join(files)}"
            commands.append(f"requires:  {check['requires']}\ncheck:     {command.rstrip()}")
    return tests, commands, gaps


def dependents(module: str) -> dict[str, list[str]]:
    import grimp

    graph = grimp.build_graph("coscribe", include_external_packages=False)
    if module.startswith("coscribe.") and module not in graph.modules:
        return {}
    found: dict[str, list[str]] = {}
    for importer in sorted(graph.find_modules_that_directly_import(module)):
        found.setdefault(".".join(importer.split(".")[:3]), []).append(importer)
    return found


def tokens(paths: list[str]) -> int:
    total = 0
    for name in paths:
        path = ROOT / name
        if path.is_file():
            total += len(path.read_text(encoding="utf-8", errors="replace")) // CHARS_PER_TOKEN
    return total


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    try:
        path = repo_path(argv[0])
    except ValueError:
        print("gap: choose a path inside the repository")
        return 1
    if not (ROOT / path).exists():
        print(f"gap: {argv[0]} does not exist. Verify the path before selecting tests.")
        return 1
    items = components()
    component = owning_component(path, items)
    if component is None:
        print(f"gap: {path}: not in any component of components.toml. Check the full suites.")
        return 1
    print(f"file:      {path}")
    owners = ", ".join(cast("list[str]", component["owner"]))
    print(f"component: {component['name']}  (layer {component['layer']}, owner {owners})")
    card = component.get("card")
    guide = card or component.get("guide")
    reading = [path]
    tests, commands, gaps = checks_for(component, items, path)
    if guide:
        print(f"card:      {guide}" if card else f"guide:     {guide}")
        reading.append(str(guide))
    if component.get("interface"):
        print(f"interface: {component['interface']}")
        reading.append(str(component["interface"]))
    names, reexported = public_names(component)
    if names:
        print(f"interface: {', '.join(names)}")
    if reexported:
        print(f"           (+{reexported} names re-exported from sub-components: see their cards)")
    for example in cast(list[str], component.get("consumers", [])):
        print(f"consumer example: {example}")
        reading.append(example)
    for name in reading[1:]:
        if not (ROOT / name).is_file():
            gaps.append(f"missing reference: {name}")
    module = module_name(path)
    if module:
        if card and (ROOT / str(card)).is_file():
            tests += [f"office-agent/{t}" for t in card_tests(ROOT / str(card))]
        tests += tests_importing(module)
        print("dependents (the modules that import this one):")
        users = dependents(module)
        for owner, modules in users.items():
            print(f"  {owner}: {', '.join(m.removeprefix(owner + '.') or m for m in modules)}")
        if not users:
            print("  none")
    imported_by_tests, imported_by_code = typescript_users(path)
    for consumer in imported_by_code:
        print(f"direct importer: {consumer}")
    unit_tests = sorted(set(sibling_tests(path) + imported_by_tests))
    tests += unit_tests
    frontend = "office-agent/frontend/"
    if path.startswith(frontend) and unit_tests:
        args = shlex.join(t.removeprefix(frontend) for t in unit_tests)
        commands.append(f"check:     cd office-agent/frontend && npm test -- {args}")
    tests = [t for t in dict.fromkeys(tests) if "*" not in t and (ROOT / t).is_file()]
    print("tests:")
    for test in tests:
        print(f"  {test}")
    for command in commands:
        print(command)
    if not tests:
        gaps.append("no focused test file resolved")
        if path.startswith(frontend):
            print("fallback:  cd office-agent/frontend && npm run build && npm test")
    for gap in gaps:
        print(f"gap: {gap}. Check the full relevant suites.")
    # Reading budgets must never truncate the checks or count a shared entry point twice.
    reading = list(dict.fromkeys([*reading, *tests]))
    size = tokens(reading)
    print(
        f"read: {len(reading)} files, about {size:,} tokens "
        f"(budget {BUDGET_FILES} files, {BUDGET_TOKENS:,} tokens)"
    )
    return 0 if len(reading) <= BUDGET_FILES and size <= BUDGET_TOKENS else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
