"""Search and page reading through the person's own model provider, with the key they already gave.

The free engines are sites many networks can't reach; the model provider's API is reachable
wherever the person can chat at all. Which providers have a search is data in `runtime.models`
(`web_search.json`); this module speaks their APIs, the chat key as bearer.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from ...runtime import HEADER_PREFIX, configured_proxy, current_agent
from ...runtime.models import provider_web_search

_TIMEOUT = httpx.Timeout(20.0, connect=6.0)
# DeepSeek Search request contract: https://api-docs.deepseek.com/api/search/
_MAX_QUERY_CHARS = 10_000


class ProviderSearchError(RuntimeError):
    """The provider's search or fetch failed; the message says which and why."""


def _search_json(name: str, url: str, api_key: str, body: dict[str, Any]) -> dict[str, Any]:
    # The error response or transport exception can echo sensitive request data. Give the
    # model the status and a diagnosis, never the untrusted answer or proxy credentials.
    try:
        with httpx.Client(
            proxy=configured_proxy(url), timeout=_TIMEOUT, follow_redirects=False
        ) as client:
            response = client.post(url, json=body, headers={"Authorization": f"Bearer {api_key}"})
    except httpx.TimeoutException:
        raise ProviderSearchError(f"{name} search timed out.") from None
    except (httpx.HTTPError, ValueError):
        raise ProviderSearchError(f"{name} couldn't be reached.") from None
    reasons = {
        401: "didn't accept the API key",
        402: "account has no balance left",
        403: "refused the search",
        429: "rate limit was reached",
    }
    if response.status_code in reasons:
        raise ProviderSearchError(f"{name} {reasons[response.status_code]}.")
    if response.status_code != 200:
        raise ProviderSearchError(f"{name} search answered HTTP {response.status_code}.")
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ProviderSearchError(f"{name} answered with something that isn't a result.")
    return data


def _results(
    name: str,
    data: dict[str, Any],
    field_name: str,
    url_field: str,
    snippet_field: str,
    api_key: str,
) -> list[dict[str, str]]:
    items = data.get(field_name)
    if not isinstance(items, list):
        raise ProviderSearchError(f"{name} answered with something that isn't a result.")
    found = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = item.get(url_field)
        if not isinstance(url, str) or (api_key and api_key in url):
            continue
        try:
            parts = urlsplit(url)
            if (
                parts.scheme not in ("http", "https")
                or not parts.hostname
                or parts.username is not None
            ):
                continue
        except ValueError:
            continue
        result = {
            "title": str(item.get("title") or ""),
            "url": url,
            "snippet": str(item.get(snippet_field) or item.get("summary") or ""),
        }
        if api_key:
            result = {key: value.replace(api_key, "[redacted]") for key, value in result.items()}
        found.append(result)
    if items and not found:
        raise ProviderSearchError(f"{name} returned no usable search results.")
    return found


@dataclass(frozen=True)
class DeepSeekSearch:
    """DeepSeek's search API: `{query, count}` in, `results` of title, url and snippet out."""

    origin: str
    search_path: str
    fetch_path: str
    api_key: str = ""

    name = "DeepSeek"

    def __repr__(self) -> str:
        return f"DeepSeekSearch({self.origin!r})"

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.origin}{path}"
        try:
            with httpx.Client(proxy=configured_proxy(url), timeout=_TIMEOUT) as client:
                response = client.post(
                    url, json=body, headers={"Authorization": f"Bearer {self.api_key}"}
                )
        except httpx.HTTPError as exc:
            raise ProviderSearchError(f"{self.name} couldn't be reached ({exc}).") from exc
        if response.status_code == 402:
            raise ProviderSearchError(f"The {self.name} account has no balance left.")
        if response.status_code == 401:
            raise ProviderSearchError(f"{self.name} didn't accept the API key.")
        if response.status_code != 200:
            try:
                detail = str(response.json()["error"]["message"])
            except (ValueError, KeyError, TypeError):
                detail = response.reason_phrase
            raise ProviderSearchError(f"{self.name} answered {response.status_code}: {detail}")
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            # A captive portal or a gateway answers 200 with a page of its own.
            raise ProviderSearchError(f"{self.name} answered with something that isn't a result.")
        return data

    def search(self, query: str, max_results: int) -> list[dict[str, str]]:
        if not query.strip() or len(query) > _MAX_QUERY_CHARS:
            raise ProviderSearchError(
                "DeepSeek needs a nonblank query of 1 to 10000 Unicode characters."
            )
        data = _search_json(
            self.name, f"{self.origin}{self.search_path}", self.api_key,
            {"query": query, "count": max(1, min(max_results, 50))},
        )
        return _results(self.name, data, "results", "url", "snippet", self.api_key)

    def fetch(self, url: str) -> tuple[str, str]:
        """(title, the page as markdown)."""
        data = self._post(self.fetch_path, {"url": url})
        return str(data.get("title") or ""), str(data.get("content") or "")


@dataclass(frozen=True)
class ZaiSearch:
    origin: str
    search_path: str
    api_key: str = field(repr=False)

    name = "Z.AI"

    def search(self, query: str, max_results: int) -> list[dict[str, str]]:
        data = _search_json(
            self.name, f"{self.origin}{self.search_path}", self.api_key,
            {"search_query": query, "search_engine": "search-prime",
             "count": max(1, min(max_results, 50))},
        )
        return _results(self.name, data, "search_result", "link", "content", self.api_key)


ProviderSearch = DeepSeekSearch
DirectSearch = DeepSeekSearch | ZaiSearch
CustomProviders = Callable[[], Mapping[str, Mapping[str, str]]]
CurrentModel = Callable[[], tuple[str, Mapping[str, Mapping[str, str]]] | None]
# The exact chat API endpoints are the ones for which the separate search price is verified.
# Coding plans, gateways and other regional endpoints may have different account terms.
_DIRECT = {
    ("api.deepseek.com", ""): "deepseek",
    ("api.deepseek.com", "/v1"): "deepseek",
    ("api.z.ai", "/api/paas/v4"): "zai",
}


def current_provider_search(current_model: CurrentModel | None) -> DirectSearch | None:
    """Only the connection the active model actually uses, never a different configured key."""
    # Delegates share the callable but can run a different model, even after the parent
    # switches accounts. A saved tool step has no selected chat model either.
    if current_model is None or current_agent.get():
        return None
    try:
        binding = current_model()
    except (OSError, ValueError, RuntimeError):
        raise ProviderSearchError("Coscribe couldn't read the current model provider.") from None
    # A switch can be pending or rolled back while an earlier graph still has the tool.
    if binding is None:
        return None
    model, providers = binding
    name, separator, model_id = model.partition(":")
    if not separator or not name.strip() or not model_id.strip():
        return None
    config = providers.get(name)
    if not config or not config.get("api_key", "").strip() or config.get("api_format") == "azure":
        return None
    # A manually configured connection can override the chat account in its headers.
    # Neither copy those headers to search nor send a different bearer in their place.
    if any(key.startswith(HEADER_PREFIX) for key in config):
        return None
    base = config.get("base_url", "").strip()
    try:
        parts = urlsplit(base)
        if (
            parts.scheme != "https" or parts.port not in (None, 443)
            or parts.username is not None or parts.password is not None
            or parts.query or parts.fragment
        ):
            return None
    except ValueError:
        return None
    provider = _DIRECT.get((parts.hostname or "", parts.path.rstrip("/")))
    info = provider_web_search(name, base) if provider else None
    if info is None or info.provider != provider or info.kind != "search_api":
        return None
    origin = f"https://{parts.hostname}"
    if provider == "deepseek":
        return DeepSeekSearch(origin, info.search, info.fetch, config["api_key"])
    if provider == "zai":
        return ZaiSearch(origin, info.search, config["api_key"])
    return None


# The request and answer shapes this module speaks, by models.dev provider id.
_SEARCH_APIS = {"deepseek": DeepSeekSearch}


def provider_search(custom_providers: CustomProviders | None) -> ProviderSearch | None:
    """The separate WebFetch fallback. Read on demand because providers can change."""
    if custom_providers is None:
        return None
    try:
        providers = custom_providers()
    except (OSError, ValueError, RuntimeError) as exc:
        raise ProviderSearchError(
            f"Coscribe couldn't read the model provider settings ({exc})."
        ) from exc
    for name, config in providers.items():
        base_url = config.get("base_url", "")
        info = provider_web_search(name, base_url)
        api = _SEARCH_APIS.get(info.provider) if info and info.kind == "search_api" else None
        if api is None or not info or not config.get("api_key"):
            continue
        parts = urlsplit(base_url)
        return api(f"{parts.scheme}://{parts.netloc}", info.search, info.fetch, config["api_key"])
    return None
