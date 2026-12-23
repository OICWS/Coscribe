"""Arguments a call got nearly right, put where the tool expects them when only one thing can be
meant. Refusing such a call costs the model a whole step to write it again. It runs on the
model's reply, before the approval middleware, so a card, a rule and the audit log see the
arguments the tool gets. A call that could mean two things is left for the tool to refuse."""

from __future__ import annotations

from typing import Any

_SCRIPT_TOOLS = {"RunPython", "RunNode"}


def _script(args: dict[str, Any]) -> dict[str, Any]:
    if "script" not in args and isinstance(args.get("code"), str):
        args = {"script": args["code"], **{k: v for k, v in args.items() if k != "code"}}
    if isinstance(args.get("script"), str) and "description" not in args:
        # Empty rather than made up: a card shows it as the model's own words.
        args = {**args, "description": ""}
    return args


def _overwrite(args: dict[str, Any]) -> dict[str, Any]:
    blocks = args.get("blocks")
    if "overwrite" in args or not isinstance(blocks, list) or not blocks:
        return args
    # One answer for the whole call, so it is only certain when every block gives the same one.
    if not all(isinstance(b, dict) and isinstance(b.get("overwrite"), bool) for b in blocks):
        return args
    if len({b["overwrite"] for b in blocks}) != 1:
        return args
    rest = [{k: v for k, v in b.items() if k != "overwrite"} for b in blocks]
    return {**args, "blocks": rest, "overwrite": blocks[0]["overwrite"]}


def certain_arguments(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name in _SCRIPT_TOOLS:
        return _script(args)
    return _overwrite(args) if name == "WriteCells" else args
