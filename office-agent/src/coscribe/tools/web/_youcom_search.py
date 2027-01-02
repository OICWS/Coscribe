"""Optional web search through You.com, turned on by the person.

`WebSearch` keeps the free engines unless `COSCRIBE_WEB_SEARCH_BACKEND=youcom` is set in the
environment or in `.env`. With `YDC_API_KEY` set, the search goes to You.com's Search API with
that key; without one, to You.com's keyless MCP endpoint, a single stateless JSON-RPC call.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from ...runtime import configured_proxy

BACKEND_ENV = "COSCRIBE_WEB_SEARCH_BACKEND"
API_KEY_ENV = "YDC_API_KEY"
MCP_URL = "https://api.you.com/mcp/free"
SEARCH_URL = "https://ydc-index.io/v1/search"
_MCP_REQUEST_ID = 1
_TIMEOUT = httpx.Timeout(20.0, connect=6.0)
# The same cap DeepSeek's search takes; a longer query is cut rather than refused.
_MAX_QUERY_CHARS = 128


class YouComSearchError(RuntimeError):
    """You.com's search failed; the message says why, without the key."""


def youcom_enabled() -> bool:
    return os.environ.get(BACKEND_ENV, "").strip().lower() == "youcom"


def _client(url: str) -> httpx.Client:
    return httpx.Client(proxy=configured_proxy(url), timeout=_TIMEOUT)


def _failure(status: int, reason: str, keyed: bool) -> YouComSearchError:
    if status in (401, 403) and keyed:
        return YouComSearchError(f"You.com didn't accept the {API_KEY_ENV}.")
    if status == 429:
        return YouComSearchError("You.com is rate limiting searches right now.")
    return YouComSearchError(f"You.com answered {status}: {reason}")


def _keyed_search(query: str, max_results: int, api_key: str) -> dict[str, Any]:
    try:
        with _client(SEARCH_URL) as client:
            response = client.get(
                SEARCH_URL,
                params={"query": query, "count": max_results},
                headers={"X-API-Key": api_key},
            )
    except httpx.HTTPError as exc:
        raise YouComSearchError(f"You.com couldn't be reached ({exc}).") from exc
    if response.status_code != 200:
        raise _failure(response.status_code, response.reason_phrase, keyed=True)
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        # A captive portal or a gateway answers 200 with a page of its own.
        raise YouComSearchError("You.com answered with something that isn't a result.")
    return data


def _mcp_message(body: str) -> dict[str, Any] | None:
    """The JSON-RPC response to our call, from a JSON body or an SSE (text/event-stream) one."""
    stripped = body.strip()
    if stripped.startswith("{"):
        payloads = [stripped]
    else:
        # An SSE event can spread its payload over several "data:" lines.
        payloads, data_lines = [], []
        for line in body.splitlines() + [""]:
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            elif not line.strip() and data_lines:
                payloads.append("\n".join(data_lines))
                data_lines = []
    for payload in payloads:
        try:
            message = json.loads(payload)
        except ValueError:
            continue
        # Server notifications carry no id and can arrive before the response.
        if (
            isinstance(message, dict)
            and message.get("id") == _MCP_REQUEST_ID
            and ("result" in message or "error" in message)
        ):
            return message
    return None


def _mcp_search(query: str, max_results: int) -> dict[str, Any]:
    payload = {
        "jsonrpc": "2.0",
        "id": _MCP_REQUEST_ID,
        "method": "tools/call",
        "params": {"name": "you-search", "arguments": {"query": query, "count": max_results}},
    }
    try:
        with _client(MCP_URL) as client:
            response = client.post(
                MCP_URL,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
            )
    except httpx.HTTPError as exc:
        raise YouComSearchError(f"You.com couldn't be reached ({exc}).") from exc
    if response.status_code != 200:
        raise _failure(response.status_code, response.reason_phrase, keyed=False)
    message = _mcp_message(response.text)
    if message is None:
        raise YouComSearchError("You.com answered with something that isn't a result.")
    if "error" in message:
        error = message["error"]
        detail = error.get("message") if isinstance(error, dict) else error
        raise YouComSearchError(f"You.com answered with an error: {str(detail)[:200]}")
    result = message.get("result")
    if not isinstance(result, dict):
        raise YouComSearchError("You.com answered with something that isn't a result.")
    blocks = result.get("content")
    text = (
        next(
            (b.get("text") for b in blocks if isinstance(b, dict) and b.get("type") == "text"),
            None,
        )
        if isinstance(blocks, list)
        else None
    )
    # A tool error (a rate limit, say) arrives as a normal result with isError set.
    if result.get("isError"):
        raise YouComSearchError(f"You.com's search failed: {str(text or '')[:200]}")
    data = result.get("structuredContent")
    if not isinstance(data, dict):
        try:
            data = json.loads(text) if isinstance(text, str) else None
        except ValueError:
            data = None
    if not isinstance(data, dict):
        raise YouComSearchError("You.com answered with something that isn't a result.")
    return data


def _results(data: dict[str, Any], max_results: int) -> list[dict[str, str]]:
    groups = data.get("results")
    if not isinstance(groups, dict):
        raise YouComSearchError("You.com answered with something that isn't a result.")
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    # News fills in after web results, as on You.com's own results page.
    for group in ("web", "news"):
        items = groups.get(group) or []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "")
            if not url or url in seen:
                continue
            seen.add(url)
            snippets = item.get("snippets")
            snippet = str(item.get("description") or "") or (
                " ".join(str(s) for s in snippets) if isinstance(snippets, list) else ""
            )
            found.append({"title": str(item.get("title") or ""), "url": url, "snippet": snippet})
    return found[:max_results]


def youcom_search(query: str, max_results: int) -> list[dict[str, str]]:
    """You.com's results as `{"title", "url", "snippet"}`, the Search API with `YDC_API_KEY`
    and the keyless MCP endpoint without it."""
    query = query[:_MAX_QUERY_CHARS]
    count = max(1, min(max_results, 50))
    api_key = os.environ.get(API_KEY_ENV, "").strip()
    data = _keyed_search(query, count, api_key) if api_key else _mcp_search(query, count)
    return _results(data, max_results)
