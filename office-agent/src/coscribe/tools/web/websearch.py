"""Live web search for grounding -- current events, facts to verify,
anything beyond what the model already knows from training. Distinct
from Grep (which search *local* workspace content) and
not a RAG/document-retrieval system: this queries the open web directly
through a search engine, no local index or embedding store involved.

Uses the standalone ``ddgs`` package's free, no-key engines, each asked on its own and all at
once (`_search.py`), rather than its "auto" mode, which asks them two at a time and waits out each
unreachable one's timeout in turn.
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
from ._provider_search import CustomProviders, ProviderSearchError, provider_search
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
    return _web_search(query, max_results, None)


def _web_search(
    query: str, max_results: int, custom_providers: CustomProviders | None
) -> list[dict[str, str]]:
    youcom_failure: YouComSearchError | None = None
    if youcom_enabled():
        try:
            found = youcom_search(query, max_results)
        except YouComSearchError as failure:
            youcom_failure = failure
        else:
            if found:
                return found
            youcom_failure = YouComSearchError("You.com found nothing.")
    try:
        results = _free_search(query, max_results)
    except (_search.SearchUnreachableError, _search.SearchEmptyError) as engine_failure:
        # The engines' own error, so the provider fallback below reads the same as before.
        exc: _search.SearchUnreachableError | _search.SearchEmptyError = engine_failure
        if youcom_failure is not None:
            exc = type(engine_failure)(
                f"Searching through You.com failed: {youcom_failure} {engine_failure}"
            )
        # Looked up only now: the settings and the keychain aren't read while the engines answer.
        try:
            provider = provider_search(custom_providers)
        except ProviderSearchError as failure:
            raise type(exc)(f"{exc} {failure}") from failure
        if provider is None:
            if isinstance(exc, _search.SearchEmptyError):
                # Engines turn a query away now and then and answer it moments later.
                time.sleep(_SEARCH_RETRY_SECONDS)
                try:
                    results = _free_search(query, max_results)
                except (
                    _search.SearchUnreachableError,
                    _search.SearchEmptyError,
                ) as retry_failure:
                    if youcom_failure is None:
                        raise
                    # The retry's own error would otherwise drop You.com's.
                    raise type(retry_failure)(
                        f"Searching through You.com failed: {youcom_failure} {retry_failure}"
                    ) from retry_failure
            elif youcom_failure is not None:
                # The bare raise below would re-raise the engines' own error and drop You.com's.
                raise exc from engine_failure
            else:
                raise
        else:
            # A query the engines turned away goes to the provider at once: Collins's rule is the
            # provider whenever the free engines fail, and a retry would cost the person seconds.
            try:
                found = provider.search(query, max_results)
            except ProviderSearchError as failure:
                raise type(exc)(
                    f"{exc} Searching through {provider.name} failed too: {failure}"
                ) from failure
            if not found:
                raise type(exc)(f"{exc} {provider.name} found nothing either.") from exc
            return found[:max_results]
    return [
        {
            "title": str(result.get("title", "")),
            "url": str(result.get("href", "")),
            "snippet": str(result.get("body", "")),
        }
        for result in results
    ]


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
    network: NetworkGuard | None = None, custom_providers: CustomProviders | None = None
) -> list[Callable[..., Any]]:
    """`network`: the conversation's setting, checked at each call and at each redirect.
    `custom_providers`: the person's model providers; one with a search of its own is asked when
    the free engines fail, and for a page that can't be reached directly."""

    @functools.wraps(web_search)
    def web_search_with(query: str, max_results: int = DEFAULT_MAX_RESULTS) -> list[dict[str, str]]:
        return _web_search(query, max_results, custom_providers)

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
