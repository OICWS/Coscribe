"""Tool calls whose arguments a provider split wrongly out of DeepSeek's DSML tool-call markup.

DeepSeek writes a call as `<｜DSML｜invoke name="...">` with one `<｜DSML｜parameter name="..."
string="true|false">` per argument. A provider that converts this to an OpenAI tool call
sometimes stops at the first argument and leaves the rest of the markup inside its value:
`UseTool` arrives as `{"name": 'RunPython">\\n<｜DSML｜parameter name="arguments"
string="false">{...}'}`, fails for lack of `arguments`, and the model's step is lost. The
arguments are all there, so they are read back out of the value before anything runs the call.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any

from langchain_core.messages import AIMessage

from ..tool_titles import current_tool_name
from .tool_deferral import USE_TOOL_NAME, _retarget_calls

# The leak always starts right after the tool's name: `">`, then the provider's markup for the
# next parameter (DeepSeek's DSML tags, or once plain `<interface>`/`<parameter>` tags).
_TAG = r"<\s*(?:[|｜]\s*DSML\s*[|｜]\s*)?"
_PARAMETER = re.compile(
    rf'(?:">)?\s*(?:{_TAG}(?:interface|invoke)\s+name="[^"]*"\s*>\s*)?'
    rf'{_TAG}parameter\s+name="([^"]+)"(?:\s+string="(true|false)")?\s*>'
)
_CLOSING = re.compile(
    r"(?:\s*</\s*(?:[|｜]\s*DSML\s*[|｜]\s*)?(?:parameter|invoke|interface|function_calls)\s*>)+\s*$"
)
_TOOL_NAME = re.compile(r"[A-Za-z0-9_.:-]+")


def _value(text: str, is_string: bool) -> Any:
    text = _CLOSING.sub("", text)
    if is_string:
        return text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _leaked(value: str) -> tuple[str, dict[str, Any]] | None:
    """The tool name and the parameters a `UseTool` name holds, or None when it is a plain
    name (only a leak that starts with `">` right after a tool's name is read)."""
    markers = list(_PARAMETER.finditer(value))
    head = value[: markers[0].start()] if markers else ""
    if not markers or not value[markers[0].start() :].startswith('">'):
        return None
    if not _TOOL_NAME.fullmatch(head.strip()):
        return None
    params: dict[str, Any] = {}
    for marker, following in zip(markers, [*markers[1:], None], strict=True):
        end = following.start() if following else len(value)
        params[marker.group(1)] = _value(value[marker.end() : end], marker.group(2) == "true")
    return head.strip(), params


def repaired_call(name: str, args: dict[str, Any]) -> dict[str, Any] | None:
    """The arguments a `UseTool` call meant, or None when it needs no repair: the inner tool's
    arguments read out of markup left in `name`, sent beside `name`, or paired with an outer
    `name_2` when the inner arguments have a `name` of their own."""
    if current_tool_name(name) != USE_TOOL_NAME:
        return None
    if args.keys() == {"name_2", "arguments"}:
        alternate, arguments = args["name_2"], args["arguments"]
        if (
            isinstance(alternate, str)
            and _TOOL_NAME.fullmatch(alternate)
            and isinstance(arguments, dict)
        ):
            return {"name": alternate, "arguments": arguments}
    if not isinstance(args.get("name"), str):
        return None
    inner, extra = args["name"], {k: v for k, v in args.items() if k != "name"}
    if (leak := _leaked(inner)) is not None:
        inner, params = leak
        extra = {**extra, **params}
    elif not extra:
        return None
    arguments = extra.pop("arguments", None)
    if isinstance(arguments, dict):
        arguments = {**extra, **arguments}
    elif arguments is None:
        arguments = extra
    else:
        return None if inner == args["name"] else {"name": inner, "arguments": arguments, **extra}
    fixed = {"name": inner, "arguments": arguments}
    return fixed if fixed != args else None


def repair_dsml_calls(message: AIMessage) -> AIMessage:
    targets = {
        str(call["id"]): (call["name"], fixed)
        for call in message.tool_calls
        if call.get("id") and (fixed := repaired_call(call["name"], call["args"])) is not None
    }
    return _retarget_calls(message, targets) if targets else message


def repair_model_response(response: Any) -> Any:
    """The model's reply, a bare message or a `ModelResponse`, with its calls repaired. Runs
    innermost, next to the model, so the deferral middleware and approvals see the repaired
    call."""
    if isinstance(response, AIMessage):
        return repair_dsml_calls(response)
    result = [repair_dsml_calls(m) if isinstance(m, AIMessage) else m for m in response.result]
    return replace(response, result=result)
