"""Writes wire.gen.ts and wirePayloads.gen.ts in frontend/src/types from conversation/wire.py.

    python scripts/gen_wire_ts.py            # rewrite both files
    python scripts/gen_wire_ts.py --check    # exit 1 if either file is stale

Comments come from the source: a TypedDict's docstring, and the `#` lines right
above a field.
"""

from __future__ import annotations

import ast
import sys
import types
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints, is_typeddict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from coscribe.conversation import wire  # noqa: E402

OUTPUT = ROOT / "frontend" / "src" / "types" / "wire.gen.ts"
PAYLOAD_OUTPUT = OUTPUT.with_name("wirePayloads.gen.ts")
REGENERATE = "python scripts/gen_wire_ts.py"

_HEADER = f"""// Generated from src/coscribe/conversation/wire.py -- do not edit.
// Regenerate with `{REGENERATE}` (from office-agent/).
"""


def ts_type(annotation: Any, payload_names: frozenset[str] = frozenset()) -> str:
    if annotation is Any:
        return "unknown"
    if annotation is type(None):
        return "null"
    simple = {str: "string", bool: "boolean", int: "number", float: "number"}
    if annotation in simple:
        return simple[annotation]
    if is_typeddict(annotation):
        name = str(annotation.__name__)
        return f"Payload.{name}" if name in payload_names else name
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Literal:
        return " | ".join(_literal(a) for a in args)
    if origin in (Union, types.UnionType):
        return " | ".join(ts_type(a, payload_names) for a in args)
    if origin is list:
        inner = ts_type(args[0], payload_names)
        return f"({inner})[]" if " | " in inner else f"{inner}[]"
    if origin is dict:
        return f"Record<string, {ts_type(args[1], payload_names)}>"
    raise TypeError(f"no TypeScript form for {annotation!r}")


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return _quote(value)
    raise TypeError(f"no TypeScript form for the literal {value!r}")


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _doc(text: str, indent: str) -> list[str]:
    lines = [line.strip().replace("*/", "*\\/") for line in text.strip().splitlines()]
    if len(lines) == 1:
        return [f"{indent}/** {lines[0]} */"]
    return [f"{indent}/**", *[f"{indent} * {line}".rstrip() for line in lines], f"{indent} */"]


def _comments() -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """Class docstrings, and the `#` block above each field, from wire.py's source."""
    source = Path(str(wire.__file__)).read_text(encoding="utf-8")
    lines = source.splitlines()
    docstrings: dict[str, str] = {}
    fields: dict[tuple[str, str], str] = {}
    for node in ast.parse(source).body:
        if not isinstance(node, ast.ClassDef):
            continue
        docstring = ast.get_docstring(node)
        if docstring:
            docstrings[node.name] = " ".join(docstring.split())
        for item in node.body:
            if not (isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)):
                continue
            above: list[str] = []
            row = item.lineno - 2
            while row >= 0 and lines[row].strip().startswith("#"):
                above.insert(0, lines[row].strip().lstrip("#").strip())
                row -= 1
            if above:
                fields[(node.name, item.target.id)] = " ".join(above)
    return docstrings, fields


def _wrap(text: str, width: int = 88) -> str:
    out: list[str] = []
    line = ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    out.append(line)
    return "\n".join(out)


def _render(*, payloads: bool) -> str:
    docstrings, field_comments = _comments()
    event_types = frozenset((*get_args(wire.ServerEvent), *get_args(wire.ClientMessage)))
    payload_names = frozenset(
        name
        for name, value in vars(wire).items()
        if not name.startswith("_")
        and is_typeddict(value)
        and value.__module__ == wire.__name__
        and value not in event_types
    )
    qualified = frozenset() if payloads else payload_names
    out = [_HEADER]
    if not payloads:
        out += [
            'import type * as Payload from "./wirePayloads.gen";',
            'export type * from "./wirePayloads.gen";',
            "",
        ]
    for name, value in vars(wire).items():
        if name.startswith("_"):
            continue
        if is_typeddict(value) and value.__module__ == wire.__name__:
            if (name in payload_names) != payloads:
                continue
            if name in docstrings:
                out += _doc(_wrap(docstrings[name]), "")
            out.append(f"export interface {name} {{")
            hints = get_type_hints(value)
            for key, annotation in hints.items():
                if (name, key) in field_comments:
                    out += _doc(_wrap(field_comments[(name, key)], 80), "  ")
                optional = "?" if key in value.__optional_keys__ else ""
                out.append(f"  {key}{optional}: {ts_type(annotation, qualified)};")
            out.append("}")
            out.append("")
        elif is_typeddict(value):
            raise TypeError(
                f"{name} is an alias of {value.__name__}; the generator has no form for it"
            )
        elif get_origin(value) in (Union, types.UnionType):
            if not all(is_typeddict(a) for a in get_args(value)):
                raise TypeError(
                    f"{name} is a union of more than TypedDicts; the generator has no form for it"
                )
            members_are_payloads = all(a not in event_types for a in get_args(value))
            if members_are_payloads != payloads:
                continue
            members = "\n".join(f"  | {ts_type(a, qualified)}" for a in get_args(value))
            out.append(f"export type {name} =\n{members};")
            out.append("")
    return "\n".join(out)


def render() -> str:
    return _render(payloads=False)


def render_payloads() -> str:
    return _render(payloads=True)


def main(argv: list[str]) -> int:
    for output, text in ((OUTPUT, render()), (PAYLOAD_OUTPUT, render_payloads())):
        if "--check" in argv:
            current = output.read_text(encoding="utf-8") if output.exists() else ""
            if current != text:
                print(f"{output} is out of date; run `{REGENERATE}`", file=sys.stderr)
                return 1
        else:
            output.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
