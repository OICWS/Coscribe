"""Arguments a call got nearly right, put where the tool expects them when only one thing can be
meant. Refusing such a call costs the model a whole step to write it again. It runs on the
model's reply, before the approval middleware, so a card, a rule and the audit log see the
arguments the tool gets. A call that could mean two things is refused before anyone is asked:
the tools' schemas drop a field they don't know, so without that one of the two meanings would
run while the card shows both."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable
from typing import Any

from langchain_core.tools import BaseTool

from ..runtime import get_tool_metadata

_SCRIPT_TOOLS = {"RunPython", "RunNode"}


def _script(args: dict[str, Any]) -> dict[str, Any]:
    code = args.get("code")
    if isinstance(code, str) and args.get("script", code) == code:
        args = {"script": code, **{k: v for k, v in args.items() if k != "code"}}
    if isinstance(args.get("script"), str) and "description" not in args:
        # Empty rather than made up: a card shows it as the model's own words.
        args = {**args, "description": ""}
    return args


def _flagged(args: dict[str, Any]) -> list[Any]:
    """The `overwrite` values that blocks give, where only the whole call takes one."""
    blocks = args.get("blocks")
    if not isinstance(blocks, list):
        return []
    return [b["overwrite"] for b in blocks if isinstance(b, dict) and "overwrite" in b]


def _overwrite(args: dict[str, Any]) -> dict[str, Any]:
    given = _flagged(args)
    if not given:
        return args
    blocks = args["blocks"]
    # A block that says nothing follows the call, and a call that says nothing keeps what is there.
    whole = args.get("overwrite", given[0] if len(given) == len(blocks) else False)
    if any(value is not whole for value in given) or not isinstance(whole, bool):
        return args
    rest = [
        {k: v for k, v in b.items() if k != "overwrite"} if isinstance(b, dict) else b
        for b in blocks
    ]
    return {**args, "blocks": rest, "overwrite": whole}


def certain_arguments(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name in _SCRIPT_TOOLS:
        return _script(args)
    return _overwrite(args) if name == "WriteCells" else args


def two_meanings(name: str, args: dict[str, Any]) -> str:
    """What the model is told about a call that `certain_arguments` could not settle, or ""."""
    if name in _SCRIPT_TOOLS and "code" in args and "script" in args:
        return "Nothing ran: `code` and `script` differ. Give the one script to run as `script`."
    if name == "WriteCells" and _flagged(args):
        return (
            "Nothing was written: `overwrite` is for the whole call, but the blocks give another "
            "value. Give it once beside `blocks`, and write the blocks that must not overwrite in "
            "a separate call."
        )
    return ""


def _known(tool: Callable[..., Any]) -> frozenset[str]:
    """The arguments a built-in tool that changes something takes; empty where none is checked.
    A connector's tool checks its own, and a read that drops one changes nothing."""
    if isinstance(tool, BaseTool) or get_tool_metadata(tool).risk_category == "READ":
        return frozenset()
    parameters = inspect.signature(tool).parameters
    if any(p.kind is p.VAR_KEYWORD for p in parameters.values()):
        return frozenset()
    return frozenset(parameters)


def call_refusal(tools: Iterable[Any]) -> Callable[[str, dict[str, Any]], str]:
    """What the model is told about a call that must not run as given, or "": `two_meanings`,
    or an argument the tool does not take, which LangChain drops before the tool is called."""
    known = {tool.__name__: names for tool in tools if (names := _known(tool))}

    def refusal(name: str, args: dict[str, Any]) -> str:
        if problem := two_meanings(name, args):
            return problem
        names = known.get(name)
        unknown = [a for a in args if a not in names] if names else []
        if not names or not unknown:
            return ""
        return (
            f"Nothing ran: {name} has no argument {', '.join(map(repr, unknown))}. "
            f"It takes {', '.join(sorted(names))}."
        )

    return refusal
