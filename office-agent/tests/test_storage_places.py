"""Settings › Storage names every file and folder Coscribe writes in its state folder.

A test that ran the app would only see what it happened to do, so the names are read from the
code: what is joined to the state folder, and the per-conversation suffixes of `thread_file`."""

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from coscribe.web.storage import PLACES, place_of

SOURCE = Path(__file__).parents[1] / "src" / "coscribe"
# `state_dir`, `self._state_dir`, `settings.state_dir`, `Path(state_dir)`, `state.resolve()`.
_STATE = re.compile(r"(Path\()?([\w.]+\.)?_?state(_dir)?\)?(\.(resolve|absolute|expanduser)\(\))*")


def _texts(tree: ast.AST) -> dict[str, str]:
    """The module's names for a fixed text or path."""
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            if text := _text(node.value, {}):
                found[node.targets[0].id] = text
    return found


def _text(node: ast.AST, names: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _text(node.left, names)
    if isinstance(node, ast.Call) and ast.unparse(node.func) == "Path" and node.args:
        return _text(node.args[0], names)
    if isinstance(node, ast.JoinedStr):
        parts = (p.value if isinstance(p, ast.Constant) else "x" for p in node.values)
        return "".join(map(str, parts))
    return None


def names_in_state(source: str, shared: dict[str, str]) -> Iterator[str]:
    tree = ast.parse(source)
    names = {**shared, **_texts(tree)}
    for node in ast.walk(tree):
        found: ast.AST | None = None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if not isinstance(node.left, ast.BinOp) and _STATE.fullmatch(ast.unparse(node.left)):
                found = node.right
        elif isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            if called.endswith("thread_file") and len(node.args) > 2:
                suffix = _text(node.args[2], names)
                if suffix and "script-output" not in ast.unparse(node.args[0]):
                    yield "t1" + suffix
            elif called.endswith("mkdtemp") and any(
                k.arg == "dir" and _STATE.fullmatch(ast.unparse(k.value)) for k in node.keywords
            ):
                prefix = next(k.value for k in node.keywords if k.arg == "prefix")
                yield f"{_text(prefix, names)}x"
        if found is not None:
            # A name the test can't read is a name no one checked.
            yield _text(found, names) or f"unread: {ast.unparse(node)}"


def _all_names() -> dict[str, set[str]]:
    files = {p: p.read_text(encoding="utf-8") for p in SOURCE.rglob("*.py")}
    shared: dict[str, str] = {}
    for text in files.values():
        shared.update({k: v for k, v in _texts(ast.parse(text)).items() if k.isupper()})
    found: dict[str, set[str]] = {}
    for path, text in files.items():
        for name in names_in_state(text, shared):
            found.setdefault(name, set()).add(path.name)
    return found


def test_every_name_the_code_writes_in_the_state_folder_has_a_place() -> None:
    found = _all_names()

    unlisted = {n: f for n, f in found.items() if place_of(n) == "other"}

    assert unlisted == {}, "Give it a place in PLACES (web/storage.py)"
    # The reading works: these are written in different ways.
    assert {"previews", "secrets.json", "effects.sqlite", "screenshots", "script-scratch"} <= set(
        found
    )
    assert {"t1.tasks.json", "t1.title", "isolation-test-x", "command-sandbox"} <= set(found)
    assert len(found) > 45


@pytest.mark.parametrize(
    "line",
    [
        'x = Path(state_dir) / "new-folder"',
        'x = self._state_dir / "new-folder" / f"{key}.json"',
        'x = settings.state_dir.absolute() / "new-folder"',
        'NEW = "new-folder"\nx = state / NEW',
        'NEW = Path("new-folder") / "a.json"\nx = state_dir / NEW',
        'x = thread_file(state_dir, thread_id, ".new-folder")',
        'x = tempfile.mkdtemp(prefix="new-folder-", dir=state_dir)',
        "x = state_dir / unknown_name",
    ],
)
def test_a_new_name_is_seen_however_it_is_written(line: str) -> None:
    assert [place_of(name) for name in names_in_state(line, {})] == ["other"]


def test_every_pattern_belongs_to_one_place() -> None:
    patterns = [pattern for place in PLACES for pattern in place.state]

    assert len(patterns) == len(set(patterns))
    assert {place_of(p.replace("*", "x")) for p in patterns} == {
        place.id for place in PLACES if place.state
    }
