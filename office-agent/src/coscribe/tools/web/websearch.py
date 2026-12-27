"""Live web search for grounding -- current events, facts to verify,
anything beyond what the model already knows from training. Distinct
from Grep (which search *local* workspace content) and
not a RAG/document-retrieval system: this queries the open web directly
through a search engine, no local index or embedding store involved.

When enabled, try the current chat account's direct search API first. The free engines in
``ddgs`` are asked together (`_search.py`) when the account is ineligible or has no answer.
"""

from __future__ import annotations

import functools
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

from ...runtime import NetworkGuard, configured_proxy, tool_metadata, without_credentials
from . import _search
from ._network import online_only, request_hooks
from ._provider_search import (
    CurrentModel,
    CustomProviders,
    ProviderSearchError,
    current_provider_search,
    provider_search,
)
from ._youcom_search import YouComSearchError, youcom_enabled, youcom_search

DEFAULT_MAX_RESULTS = 5
_SEARCH_RETRY_SECONDS = 1.5


def web_search(query: str, max_results: int = DEFAULT_MAX_RESULTS) -> list[dict[str, str]]:
    """Search the live web for current information beyond your training
    data -- news, facts to verify, anything time-sensitive. Not for
    finding things already in this workspace (use Grep
    instead), and not a substitute for actually reading a
    document you've already been given.

    Args:
        query: what to search for
        max_results: how many results to return (default 5)
    """
    return _web_search(query, max_results, None, None)


def _web_search(
    query: str, max_results: int, current_model: CurrentModel | None,
    paid_search_enabled: Callable[[], bool] | None,
) -> list[dict[str, str]]:
    if not query.strip() or max_results < 1:
        raise ValueError("Search needs a nonempty query and at least one result.")
    failure = ""
    try:
        # A caller without the actual conversation model or visible setting cannot start
        # charging an account. The setting is checked before even consulting the key.
        if paid_search_enabled is not None and paid_search_enabled() is True:
            provider = current_provider_search(current_model)
            if provider is not None:
                found = provider.search(query, max_results)
                if found:
                    return found[:max_results]
                failure = f"{provider.name} found nothing."
    except ProviderSearchError as exc:
        failure = str(exc)
    except (OSError, ValueError, RuntimeError):
        failure = "Coscribe couldn't read the paid search setting."
    found, youcom_failure = _optional_youcom_search(query, max_results)
    if found:
        return found
    earlier = " ".join(part for part in (failure, youcom_failure) if part)
    try:
        results = _free_search(query, max_results)
    except _search.SearchUnreachableError as exc:
        if earlier:
            raise _search.SearchUnreachableError(f"{earlier} {exc}") from exc
        raise
    except _search.SearchEmptyError as exc:
        if earlier:
            raise _search.SearchEmptyError(f"{earlier} {exc}", refused=exc.refused) from exc
        if exc.refused:
            raise
        # A brief empty response can clear up. A refusal has its own cooldown.
        time.sleep(_SEARCH_RETRY_SECONDS)
        results = _free_search(query, max_results)
    return [
        {
            "title": str(result.get("title", "")),
            "url": str(result.get("href", "")),
            "snippet": str(result.get("body", "")),
        }
        for result in results
    ]


def _optional_youcom_search(query: str, max_results: int) -> tuple[list[dict[str, str]], str]:
    """Optional, and only after the selected account's paid search: You.com goes before the
    free engines when the person turned it on. Returns its results, or why it gave none."""
    if not youcom_enabled():
        return [], ""
    try:
        found = youcom_search(query, max_results)
    except YouComSearchError as youcom_error:
        return [], f"Searching through You.com failed: {youcom_error}"
    if found:
        return found, ""
    return [], "Searching through You.com failed: You.com found nothing."


def _free_search(query: str, max_results: int) -> list[dict[str, Any]]:
    # ddgs reads only its own proxy= argument (or DDGS_PROXY), not HTTP(S)_PROXY or Windows'
    # setting, so the proxy is looked up here.
    return _search.search(query, max_results, configured_proxy())


DEFAULT_PAGE_CHARS = 20_000
# A site that answers at all connects within seconds; the longer read timeout is for slow pages.
_PAGE_TIMEOUT = httpx.Timeout(20.0, connect=6.0)
# Page chrome that isn't the content, dropped before converting.
_CHROME_TAGS = ("script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form")
_USER_AGENT = "Mozilla/5.0 (compatible; coscribe)"


def _page_text(html: str) -> tuple[str, str]:
    """(title, the page's main text as markdown)."""
    # Imported here: bs4 (and the lxml it prefers) and markdownify are only needed once a page is
    # read, not for every server start.
    from bs4 import BeautifulSoup
    from markdownify import markdownify

    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    for tag in soup(_CHROME_TAGS):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    text = markdownify(str(root), heading_style="ATX")
    return title, re.sub(r"\n{3,}", "\n\n", text).strip()


def _unreachable_page(url: str, proxy: str | None, exc: Exception) -> str:
    host = urlsplit(url).hostname or url
    reason = "timed out" if isinstance(exc, httpx.TimeoutException) else f"failed ({exc})"
    if proxy:
        return (
            f"Couldn't connect to {host} through the proxy {without_credentials(proxy)}: the "
            f"connection {reason}. The proxy may be down or unable to reach this site; the "
            "browser may still open it, if one is connected."
        )
    return (
        f"Couldn't connect to {host}: the connection {reason}. This network may block the site; "
        "the browser may still open it, if one is connected. A proxy goes in Settings > General "
        "> Proxy."
    )


def read_web_page(url: str, start: int = 0, max_chars: int = DEFAULT_PAGE_CHARS) -> dict[str, Any]:
    """Read a web page's text, as markdown -- an article, documentation, a
    result from WebSearch. For a page you need to log in to, click
    through, or that only renders in a browser, use the browser connector
    instead, if one is connected.

    Args:
        url: the page's full http(s) address
        start: where to continue from in a long page -- the previous
            call's next_start
        max_chars: how much text to return at most (default 20000)
    """
    return _read_web_page(url, start, max_chars, None, None)


def _read_web_page(
    url: str,
    start: int,
    max_chars: int,
    network: NetworkGuard | None,
    custom_providers: CustomProviders | None,
) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        raise ValueError(f"{url!r} isn't an http(s) address")
    try:
        response_url, title, text = _fetch_directly(url, network)
    except ConnectionError as exc:
        # The provider fetches on its own servers, where a redirect can't be checked against a
        # conversation's site list, so a limited conversation doesn't use it.
        if network is not None and network.sites() is not None:
            raise
        try:
            provider = provider_search(custom_providers)
        except ProviderSearchError as failure:
            raise ConnectionError(f"{exc} {failure}") from failure
        if provider is None:
            raise
        try:
            title, text = provider.fetch(url)
        except ProviderSearchError as failure:
            raise ConnectionError(
                f"{exc} Reading it through {provider.name} failed too: {failure}"
            ) from failure
        response_url = url
    chunk = text[start : start + max_chars]
    end = start + len(chunk)
    return {
        "url": response_url,
        "title": title,
        "content": chunk,
        "total_chars": len(text),
        "next_start": end if end < len(text) else None,
    }


def _fetch_directly(url: str, network: NetworkGuard | None) -> tuple[str, str, str]:
    """(the final URL, title, text)."""
    proxy = configured_proxy(url)
    with httpx.Client(
        proxy=proxy,
        follow_redirects=True,
        timeout=_PAGE_TIMEOUT,
        headers={"User-Agent": _USER_AGENT},
        event_hooks=request_hooks(network),
    ) as client:
        try:
            response = client.get(url)
        # A proxy that takes the connection and never answers its CONNECT ends in a read
        # timeout, so every timeout counts as the page being out of reach.
        except (httpx.ConnectError, httpx.TimeoutException, httpx.ProxyError) as exc:
            raise ConnectionError(_unreachable_page(url, proxy, exc)) from exc
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").lower()
    if "html" in content_type or not content_type:
        title, text = _page_text(response.text)
    elif content_type.startswith("text/") or "json" in content_type:
        title, text = "", response.text
    else:
        raise ValueError(
            f"{url} is {content_type.split(';')[0]}, not a page to read -- download it instead"
        )
    return str(response.url), title, text


def build_websearch_tools(
    network: NetworkGuard | None = None, custom_providers: CustomProviders | None = None,
    *, current_model: CurrentModel | None = None,
    paid_search_enabled: Callable[[], bool] | None = None,
) -> list[Callable[..., Any]]:
    """`network`: the conversation's setting, checked at each call and at each redirect.
    `current_model` and `paid_search_enabled` select the actual model's paid search first,
    when enabled. `custom_providers` retains the separate existing WebFetch fallback."""

    @functools.wraps(web_search)
    def web_search_with(query: str, max_results: int = DEFAULT_MAX_RESULTS) -> list[dict[str, str]]:
        return _web_search(query, max_results, current_model, paid_search_enabled)

    @functools.wraps(read_web_page)
    def read_web_page_within(
        url: str, start: int = 0, max_chars: int = DEFAULT_PAGE_CHARS
    ) -> dict[str, Any]:
        return _read_web_page(url, start, max_chars, network, custom_providers)

    return [
        tool_metadata(
            online_only(web_search_with, network),
            name="WebSearch",
            risk_category="READ",
            category="web",
        ),
        tool_metadata(read_web_page_within, name="WebFetch", risk_category="READ", category="web"),
    ]
