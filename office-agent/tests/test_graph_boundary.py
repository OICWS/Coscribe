"""Only the adapter can depend directly on LangGraph."""

import ast
from pathlib import Path


def test_graph_imports_stay_in_the_adapter() -> None:
    root = Path(__file__).resolve().parents[1] / "src/coscribe"
    leaks = []
    for path in root.rglob("*.py"):
        if path.relative_to(root).parts[0] == "runtime_lg":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                modules = [name.name for name in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
            else:
                continue
            if any(name.split(".")[0] == "langgraph" for name in modules):
                leaks.append(str(path.relative_to(root)))
                break
    assert not leaks
