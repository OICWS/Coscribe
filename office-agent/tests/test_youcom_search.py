import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from coscribe.tools.web import _search, websearch
from coscribe.tools.web.websearch import build_websearch_tools, web_search

_RESULTS = {
    "results": {
        "web": [
            {
                "url": "https://www.python-httpx.org/advanced/timeouts/",
                "title": "Timeouts - HTTPX",
                "description": "The connect timeout specifies...",
                "snippets": ["The read timeout specifies..."],
            },
            {
                "url": "https://example.com/b",
                "title": "B",
                "description": "",
                "snippets": ["s1", "s2"],
            },
        ],
        "news": [
            {"url": "https://example.com/b", "title": "B again", "description": "dup"},
            {"url": "https://news.example.com/c", "title": "C", "description": "News"},
        ],
    }
}
_NORMALIZED = [
    {
        "title": "Timeouts - HTTPX",
        "url": "https://www.python-httpx.org/advanced/timeouts/",
        "snippet": "The connect timeout specifies...",
    },
    {"title": "B", "url": "https://example.com/b", "snippet": "s1 s2"},
    {"title": "C", "url": "https://news.example.com/c", "snippet": "News"},
]


@pytest.fixture(autouse=True)
def _youcom_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COSCRIBE_WEB_SEARCH_BACKEND", raising=False)
    monkeypatch.delenv("YDC_API_KEY", raising=False)
    _search._unreachable.clear()


def _route(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> list[httpx.Request]:
    seen: list[httpx.Request] = []
    real_client = httpx.Client

    def route(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    def client(**kwargs: Any) -> Any:
        kwargs.pop("proxy", None)
        return real_client(transport=httpx.MockTransport(route), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    return seen


def _engines(monkeypatch: pytest.MonkeyPatch, answer: list[dict[str, str]] | None) -> list[str]:
    asked: list[str] = []

    def text(self: object, query: str, **kwargs: Any) -> list[dict[str, str]]:
        asked.append(query)
        if answer is None:
            from ddgs.exceptions import TimeoutException

            raise TimeoutException("operation timed out")
        return answer

    monkeypatch.setattr("ddgs.ddgs.DDGS.text", text)
    monkeypatch.setattr(websearch, "configured_proxy", lambda url=None: None)
    return asked


def _mcp_json(data: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"content": [{"type": "text", "text": json.dumps(data)}]},
        },
    )


def test_keyless_youcom_search_uses_the_free_mcp_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COSCRIBE_WEB_SEARCH_BACKEND", "youcom")
    asked = _engines(monkeypatch, [{"title": "T", "href": "https://ddg.example", "body": "B"}])
    seen = _route(monkeypatch, lambda request: _mcp_json(_RESULTS))

    found = web_search("httpx " + "timeout " * 30, max_results=3)

    assert found == _NORMALIZED
    assert asked == []
    request = seen[0]
    assert str(request.url) == "https://api.you.com/mcp/free"
    assert request.headers["accept"] == "application/json, text/event-stream"
    assert "x-api-key" not in request.headers and "authorization" not in request.headers
    body = json.loads(request.content)
    assert body["method"] == "tools/call" and body["params"]["name"] == "you-search"
    assert body["params"]["arguments"]["count"] == 3
    assert len(body["params"]["arguments"]["query"]) == 128


def test_keyless_youcom_search_reads_an_sse_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COSCRIBE_WEB_SEARCH_BACKEND", "YouCom")
    _engines(monkeypatch, None)
    message = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": _RESULTS, "content": []}}
    )
    half = message.index('"result"')
    sse = (
        'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/progress"}\n\n'
        f"event: message\ndata: {message[:half]}\ndata: {message[half:]}\n\n"
    )
    _route(
        monkeypatch,
        lambda request: httpx.Response(
            200, text=sse, headers={"content-type": "text/event-stream"}
        ),
    )

    assert web_search("anything") == _NORMALIZED


def test_keyed_youcom_search_uses_the_search_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COSCRIBE_WEB_SEARCH_BACKEND", "youcom")
    monkeypatch.setenv("YDC_API_KEY", "ydc-secret")
    _engines(monkeypatch, None)
    seen = _route(monkeypatch, lambda request: httpx.Response(200, json=_RESULTS))

    assert web_search("httpx timeouts", max_results=2) == _NORMALIZED[:2]

    request = seen[0]
    assert request.url.host == "ydc-index.io" and request.url.path == "/v1/search"
    assert request.url.params["query"] == "httpx timeouts"
    assert request.url.params["count"] == "2"
    assert request.headers["x-api-key"] == "ydc-secret"


def test_an_api_key_alone_does_not_turn_youcom_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("YDC_API_KEY", "ydc-secret")
    _engines(monkeypatch, [{"title": "T", "href": "https://ddg.example", "body": "B"}])
    seen = _route(monkeypatch, lambda request: pytest.fail("You.com was asked"))

    assert web_search("anything") == [{"title": "T", "url": "https://ddg.example", "snippet": "B"}]
    assert seen == []


def test_another_backend_name_keeps_the_free_engines(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COSCRIBE_WEB_SEARCH_BACKEND", "ddgs")
    _engines(monkeypatch, [{"title": "T", "href": "https://ddg.example", "body": "B"}])
    seen = _route(monkeypatch, lambda request: pytest.fail("You.com was asked"))

    assert web_search("anything")[0]["url"] == "https://ddg.example"
    assert seen == []


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(429, json={"error": "slow down"}),
        httpx.Response(200, html="<html>Sign in to Wi-Fi</html>"),
        httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": "Error: Rate limited"}],
                },
            },
        ),
        _mcp_json({"results": {"web": []}}),
    ],
)
def test_a_failed_youcom_search_falls_back_to_the_free_engines(
    monkeypatch: pytest.MonkeyPatch, answer: httpx.Response
) -> None:
    monkeypatch.setenv("COSCRIBE_WEB_SEARCH_BACKEND", "youcom")
    asked = _engines(monkeypatch, [{"title": "T", "href": "https://ddg.example", "body": "B"}])
    _route(monkeypatch, lambda request: answer)

    assert web_search("anything")[0]["url"] == "https://ddg.example"
    assert asked and set(asked) == {"anything"}


def test_when_youcom_and_the_engines_fail_the_error_says_both(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COSCRIBE_WEB_SEARCH_BACKEND", "youcom")
    monkeypatch.setenv("YDC_API_KEY", "ydc-secret")
    _engines(monkeypatch, None)
    _route(monkeypatch, lambda request: httpx.Response(401, json={"error": "bad key"}))

    with pytest.raises(_search.SearchUnreachableError) as raised:
        build_websearch_tools(None, lambda: {})[0]("anything")
    message = str(raised.value)
    assert "Searching through You.com failed" in message
    assert "didn't accept the YDC_API_KEY" in message
    assert "from this network" in message
    assert "ydc-secret" not in message


def test_youcom_connection_failure_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COSCRIBE_WEB_SEARCH_BACKEND", "youcom")
    _engines(monkeypatch, [{"title": "T", "href": "https://ddg.example", "body": "B"}])

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    _route(monkeypatch, refuse)

    assert web_search("anything")[0]["url"] == "https://ddg.example"


def test_when_youcom_fails_and_the_engines_answer_empty_the_error_says_both(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COSCRIBE_WEB_SEARCH_BACKEND", "youcom")
    monkeypatch.setattr(websearch.time, "sleep", lambda seconds: None)
    _engines(monkeypatch, [])
    _route(monkeypatch, lambda request: httpx.Response(429, json={"error": "slow down"}))

    with pytest.raises(_search.SearchEmptyError) as raised:
        build_websearch_tools(None, lambda: {})[0]("anything")
    message = str(raised.value)
    assert "Searching through You.com failed" in message
    assert "rate limiting" in message
    assert "No results" in message
