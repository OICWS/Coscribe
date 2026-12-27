"""Search and page reading through the person's own model provider, with the key they already gave.

The free engines are sites many networks can't reach; the model provider's API is reachable
wherever the person can chat at all. Which providers have a search is data in `runtime.models`
(`web_search.json`); this module speaks their APIs, the chat key as bearer.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from ...runtime import configured_proxy
from ...runtime.models import provider_web_search

_TIMEOUT = httpx.Timeout(20.0, connect=6.0)
# The search API refuses longer queries outright.
_MAX_QUERY_CHARS = 128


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
        data = _search_json(
            self.name,
            f"{self.origin}{self.search_path}",
            self.api_key,
            {"query": query[:_MAX_QUERY_CHARS], "count": max(1, min(max_results, 50))},
        )
        return _results(self.name, data, "results", "url", "snippet", self.api_key)

    def fetch(self, url: str) -> tuple[str, str]:
        """(title, the page as markdown)."""
        data = self._post(self.fetch_path, {"url": url})
        return str(data.get("title") or ""), str(data.get("content") or "")


ProviderSearch = DeepSeekSearch
CustomProviders = Callable[[], Mapping[str, Mapping[str, str]]]
# The request and answer shapes this module speaks, by models.dev provider id.
_SEARCH_APIS = {"deepseek": DeepSeekSearch}


def provider_search(custom_providers: CustomProviders | None) -> ProviderSearch | None:
    """The search of the first configured provider that has one (`runtime.models`), or None.
    Read at each call: the person may add a provider mid-conversation. ProviderSearchError when
    the provider settings can't be read, so a failed search says why it had no fallback."""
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
