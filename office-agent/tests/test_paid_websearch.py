"""Offline checks of the current conversation's direct search, never another provider's key."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from coscribe.tools.web import _provider_search, _search, websearch
from coscribe.tools.web.websearch import build_websearch_tools

_PROVIDERS = {
    "one": {"base_url": "https://api.deepseek.com/v1", "api_key": "fake-key-one"},
    "two": {"base_url": "https://api.deepseek.com", "api_key": "fake-key-two"},
    "zai": {"base_url": "https://api.z.ai/api/paas/v4", "api_key": "fake-key-zai"},
}
_FREE = [{"title": "Free", "href": "https://free.example", "body": "Fallback"}]


def _serve(monkeypatch: pytest.MonkeyPatch, answer: Any) -> tuple[list[Any], list[Any]]:
    calls: list[Any] = []
    proxies: list[Any] = []
    real = httpx.Client

    def route(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        response: httpx.Response = answer(request)
        return response

    def client(**kwargs: Any) -> Any:
        proxies.append(kwargs.pop("proxy", None))
        return real(transport=httpx.MockTransport(route), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    monkeypatch.setattr(_provider_search, "configured_proxy", lambda _: "http://proxy.test:1234")
    return calls, proxies


def _tool(model: str, providers: Any = _PROVIDERS) -> Any:
    return build_websearch_tools(
        custom_providers=lambda: providers,
        current_model=lambda: (model, providers),
        paid_search_enabled=lambda: True,
    )[0]


def test_exact_current_model_and_account_change_between_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.z.ai":
            return httpx.Response(
                200,
                json={
                    "search_result": [
                        {"title": "Z", "link": "https://z.example", "content": "Z text"}
                    ]
                },
            )
        return httpx.Response(
            200, json={"results": [{"title": "D", "url": "https://d.example", "snippet": "D text"}]}
        )

    requests, proxies = _serve(monkeypatch, answer)
    monkeypatch.setattr(
        websearch, "_free_search", lambda *_: pytest.fail("paid result already usable")
    )
    model = ["two:flash"]
    tool = build_websearch_tools(
        custom_providers=lambda: pytest.fail("legacy providers used for paid search"),
        current_model=lambda: (model[0], _PROVIDERS),
        paid_search_enabled=lambda: True,
    )[0]

    assert tool("public query", 2) == [
        {"title": "D", "url": "https://d.example", "snippet": "D text"}
    ]
    model[0] = "zai:glm"
    assert tool("另一公共查询", 3) == [
        {"title": "Z", "url": "https://z.example", "snippet": "Z text"}
    ]
    assert [str(r.url) for r in requests] == [
        "https://api.deepseek.com/v1/tools/search",
        "https://api.z.ai/api/paas/v4/web_search",
    ]
    assert [r.headers["Authorization"] for r in requests] == [
        "Bearer fake-key-two",
        "Bearer fake-key-zai",
    ]
    assert [json.loads(r.content) for r in requests] == [
        {"query": "public query", "count": 2},
        {"search_query": "另一公共查询", "search_engine": "search-prime", "count": 3},
    ]
    assert proxies == ["http://proxy.test:1234"] * 2


@pytest.mark.parametrize(
    "base",
    [
        "https://api.deepseek.com.evil.test/v1",
        "http://api.deepseek.com/v1",
        "https://api.deepseek.com:9443/v1",
        "https://api.deepseek.com/another/v1",
        "https://api.deepseek.com/v1?token=private",
        "https://u:p@api.deepseek.com/v1",
        "https://api.z.ai/api/coding/paas/v4",
        "https://open.bigmodel.cn/api/paas/v4",
        "https://api.moonshot.ai/v1",
        "https://api.moonshot.cn/v1",
        "http://localhost:11434/v1",
    ],
)
def test_never_infer_a_paid_account_from_an_unverified_endpoint(
    monkeypatch: pytest.MonkeyPatch,
    base: str,
) -> None:
    requests, _ = _serve(monkeypatch, lambda _: pytest.fail("paid request"))
    monkeypatch.setattr(websearch, "_free_search", lambda *_: _FREE)
    providers = _PROVIDERS | {"custom": {"base_url": base, "api_key": "fake-key"}}
    assert _tool("custom:any", providers)("public query")[0]["url"] == "https://free.example"
    assert not requests


@pytest.mark.parametrize("model", ["unknown:flash", "openai:model", "", "one", "one: "])
def test_unconfigured_current_model_does_not_charge_another_provider(
    monkeypatch: pytest.MonkeyPatch,
    model: str,
) -> None:
    requests, _ = _serve(monkeypatch, lambda _: pytest.fail("other paid provider was called"))
    monkeypatch.setattr(websearch, "_free_search", lambda *_: _FREE)
    assert _tool(model)("query")[0]["title"] == "Free"
    assert not requests


def test_search_never_guesses_the_account_when_chat_overrides_authentication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    providers = {"one": _PROVIDERS["one"] | {"header:Authorization": "Bearer other"}}
    _serve(monkeypatch, lambda _: pytest.fail("ambiguous account"))
    monkeypatch.setattr(websearch, "_free_search", lambda *_: _FREE)
    assert _tool("one:flash", providers)("public query")[0]["title"] == "Free"


@pytest.mark.parametrize(
    "reason",
    ["balance", "refused", "rate", "timeout", "malformed", "empty", "unsafe_url", "redirect"],
)
def test_paid_failure_goes_once_to_free_and_no_other_paid_provider(
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer fake-key-one"
        if reason == "timeout":
            raise httpx.ReadTimeout("proxy-secret", request=request)
        if reason in ("balance", "refused", "rate"):
            code = {"balance": 402, "refused": 403, "rate": 429}[reason]
            return httpx.Response(code, json={"error": {"message": "fake-key-one"}})
        if reason == "malformed":
            return httpx.Response(200, text="<html>not JSON</html>")
        if reason == "redirect":
            return httpx.Response(302, headers={"Location": "https://elsewhere.test"})
        if reason == "unsafe_url":
            return httpx.Response(200, json={"results": [{"url": "file:///local/secret"}]})
        return httpx.Response(200, json={"results": []})

    requests, _ = _serve(monkeypatch, answer)

    def free(query: str, maximum: int) -> Any:
        assert len(requests) == 1
        assert query == "public query" and maximum == 5
        return _FREE

    monkeypatch.setattr(websearch, "_free_search", free)
    assert _tool("one:flash")("public query")[0]["title"] == "Free"
    assert len(requests) == 1

    def fail(*_: Any) -> Any:
        raise _search.SearchUnreachableError("Free engines not reachable.")

    monkeypatch.setattr(websearch, "_free_search", fail)
    with pytest.raises(
        _search.SearchUnreachableError, match="Free engines not reachable"
    ) as caught:
        _tool("one:flash")("public query")
    assert "fake-key-one" not in str(caught.value) and "proxy-secret" not in str(caught.value)
    assert len(requests) == 2


def test_off_and_unreadable_switch_never_consult_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests, _ = _serve(monkeypatch, lambda _: pytest.fail("paid request"))
    monkeypatch.setattr(websearch, "_free_search", lambda *_: _FREE)
    current = lambda: pytest.fail("current paid credentials were read")  # noqa: E731

    def broken() -> bool:
        raise OSError("cannot read setting")

    for enabled in (lambda: False, broken):
        tool = build_websearch_tools(current_model=current, paid_search_enabled=enabled)[0]
        assert tool("public query")[0]["title"] == "Free"
    assert not requests


def test_network_disabled_refuses_before_paid_and_free(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from coscribe.runtime import NetworkGuard

    network = NetworkGuard(tmp_path, "test")

    def denied() -> None:
        raise PermissionError("Network is disabled")

    monkeypatch.setattr(network, "check_online", denied)
    monkeypatch.setattr(websearch, "_free_search", lambda *_: pytest.fail("free call"))
    requests, _ = _serve(monkeypatch, lambda _: pytest.fail("paid call"))
    tool = build_websearch_tools(
        network,
        current_model=lambda: ("one:model", _PROVIDERS),
        paid_search_enabled=lambda: True,
    )[0]
    with pytest.raises(PermissionError, match="Network is disabled"):
        tool("public query")
    assert not requests


@pytest.mark.parametrize(
    "query", ["文", "😀" * 10000, "文 " * 150 + "-site:private.example site:public.example"],
    ids=["one-unicode", "max-unicode", "trailing-operators"],
)
def test_deepseek_preserves_supported_query_exactly(
    monkeypatch: pytest.MonkeyPatch, query: str,
) -> None:
    requests, _ = _serve(monkeypatch, lambda _: httpx.Response(
        200, json={"results": [{"title": "D", "url": "https://public.example"}]},
    ))
    monkeypatch.setattr(websearch, "_free_search", lambda *_: pytest.fail("free call"))
    assert _tool("two:flash")(query)[0]["url"] == "https://public.example"
    assert len(requests) == 1
    assert json.loads(requests[0].content) == {"query": query, "count": 5}
    assert requests[0].headers["Authorization"] == "Bearer fake-key-two"


def test_oversized_deepseek_query_falls_back_without_truncation_or_charge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = " site:public.example"
    query = "文" * (10001 - len(suffix)) + suffix
    requests, _ = _serve(monkeypatch, lambda _: pytest.fail("paid call"))
    free_calls = []

    def free(text: str, maximum: int) -> Any:
        free_calls.append((text, maximum))
        return _FREE

    monkeypatch.setattr(websearch, "_free_search", free)
    assert _tool("two:flash")(query)[0]["title"] == "Free"
    assert not requests
    assert free_calls == [(query, 5)]

    def fail(*_: Any) -> Any:
        raise _search.SearchUnreachableError("Free engines not reachable.")

    monkeypatch.setattr(websearch, "_free_search", fail)
    with pytest.raises(_search.SearchUnreachableError, match="10000 Unicode characters"):
        _tool("two:flash")(query)
    assert not requests


@pytest.mark.parametrize("actor", ["subagent-test", "saved-step"])
def test_shared_search_tool_never_uses_a_parents_account(
    monkeypatch: pytest.MonkeyPatch, actor: str,
) -> None:
    from coscribe.runtime import current_agent

    monkeypatch.setattr(websearch, "_free_search", lambda *_: _FREE)
    tool = build_websearch_tools(
        current_model=lambda: pytest.fail("looked up parent account"),
        paid_search_enabled=lambda: True,
    )[0]
    token = current_agent.set(actor)
    try:
        assert tool("public query")[0]["title"] == "Free"
    finally:
        current_agent.reset(token)


def test_incomplete_switch_has_no_billable_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    requests, _ = _serve(monkeypatch, lambda _: pytest.fail("unverified account charged"))
    monkeypatch.setattr(websearch, "_free_search", lambda *_: _FREE)
    selected: list[Any] = [None]
    tool = build_websearch_tools(
        current_model=lambda: selected[0], paid_search_enabled=lambda: True
    )[0]
    assert tool("Moon")[0]["title"] == "Free"
    selected[0] = ("one:flash", {"one": _PROVIDERS["one"] | {"api_key": "   "}})
    assert tool("Moon")[0]["title"] == "Free"
    assert not requests


def test_only_confirmed_true_can_select_an_account(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(websearch, "_free_search", lambda *_: _FREE)
    switch: Any = "false"
    tool = build_websearch_tools(
        current_model=lambda: pytest.fail("unconfirmed switch looked up an account"),
        paid_search_enabled=lambda: switch,
    )[0]
    assert tool("Moon")[0]["title"] == "Free"
