"""A connector selection is one whole Office argument, resolved before approval."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from langchain_core.messages import AnyMessage, ToolMessage

# Expose the resource identity, never an arbitrary artifact, account data or download offer.
_IDS = ("id", "source_id", "sourceId", "result_id", "resultId", "item_id", "itemId")
_LINKS = ("url", "link", "web_url", "webUrl", "href")
_PREFIX = "coscribe-result:"
_SLOTS = {"InsertDocumentText": "text", "EditSlideText": "content", "AddLink": "url"}


def _can_copy(key: str, value: Any) -> bool:
    if key in _IDS:
        return type(value) is int or (isinstance(value, str) and bool(value))
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
        return bool(url.scheme in ("http", "https") and url.hostname and url.username is None)
    except ValueError:
        return False


def identity(message: Any) -> dict[str, Any] | None:
    if not isinstance(message, ToolMessage) or message.status == "error":
        return None
    artifact = message.artifact
    if not isinstance(artifact, dict):
        return None
    connector = artifact.get("coscribe_connector")
    token = artifact.get("coscribe_ref")
    data = artifact.get("structured_content")
    if not (isinstance(data, dict) and isinstance(connector, str) and isinstance(token, str)):
        return None
    fields = {key: data[key] for key in (*_IDS, *_LINKS) if _can_copy(key, data.get(key))}
    if not fields:
        return None
    return {
        "connector": connector,
        "structured_content": fields,
        "references": {key: f"{_PREFIX}{token}:{key}" for key in fields},
    }


def visible_result(content: Any, record: dict[str, Any] | None) -> Any:
    return {"content": content, **record} if record else content


def with_references(message: AnyMessage) -> AnyMessage:
    """The model gets opaque field references. The saved text stays as the server returned it."""
    record = identity(message)
    if not record:
        return message
    note = (
        "To copy a result field exactly, use its reference as the entire InsertDocumentText "
        "text or EditSlideText content, or a link reference as the entire AddLink url: "
        + json.dumps(record["references"])
    )
    content = message.content
    shown = (
        [*content, {"type": "text", "text": note}]
        if isinstance(content, list)
        else (f"{content}\n\n{note}")
    )
    return message.model_copy(update={"content": shown})


def selected_arguments(
    messages: Sequence[AnyMessage], name: str, arguments: dict[str, Any]
) -> dict[str, Any] | None:
    """None refuses a missing selection. Never infer a value from text or a different chat."""
    slot = _SLOTS.get(name)
    if not slot:
        return arguments
    value = arguments.get(slot)
    if not isinstance(value, str) or not value.startswith(_PREFIX):
        return arguments
    for message in reversed(messages):
        record = identity(message)
        if not record:
            continue
        for key, reference in record["references"].items():
            if reference == value and (slot != "url" or key in _LINKS):
                # Numeric ids retain their type on the wire. Office text slots take strings.
                return {**arguments, slot: str(record["structured_content"][key])}
    return None
