"""The free search engines, asked all at once under one deadline.

Which engines a network can reach differs by country, by proxy and by the day: one network blocks
every engine, another lets two through, a broken proxy accepts the connection and reaches none.
Asking the engines in turn costs each unreachable one its whole timeout, so they are asked
together, the first answers are kept for a moment for the others to join, and a call where none
could be reached ends at the deadline with what failed, said so the person can act on it.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from ddgs import DDGS
from ddgs.engines import ENGINES

from ...runtime import without_credentials

# `ENGINES["text"]` is what ddgs has enabled; its encyclopedias answer only for things that have
# an article, so their results go after the search engines'.
_LAST = ("wikipedia", "grokipedia")
ENGINE_TIMEOUT_SECONDS = 6
DEADLINE_SECONDS = 8.0
# How long the other engines get to add their results once one has answered.
GRACE_SECONDS = 1.0
# A verdict of "nothing reachable" is reused this long, so the model's next reworded query fails
# at once instead of after another deadline.
UNREACHABLE_MEMORY_SECONDS = 30.0
# An engine that refused a request is left alone for as long as it asks, or this long; asking
# again at once is what gets a network refused for longer.
REFUSAL_MEMORY_SECONDS = 60.0
MAX_REFUSAL_MEMORY_SECONDS = 600.0

_CONNECTION_WORDS = (
    "timed out",
    "timeout",
    "error sending request",
    "connect",
    "connection",
    "reset",
    "refused",
    "eof",
    "handshake",
    "tls",
    "ssl",
    "dns",
    "resolve",
    "proxy",
)


class SearchUnreachableError(ConnectionError):
    """No search engine could be reached; the message says why and what the person can do."""


class SearchEmptyError(LookupError):
    """No engine gave a result. `refused` when each one that was reached refused the request, so
    neither other words nor asking again now can help."""

    def __init__(self, message: str, refused: bool = False) -> None:
        super().__init__(message)
        self.refused = refused


class _RefusedError(Exception):
    """An engine answered with an HTTP status other than 200, and no results."""

    def __init__(self, status: int, wait: float) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status
        self.until = time.monotonic() + wait


_memory_lock = threading.Lock()
_refusals: dict[tuple[str | None, str], _RefusedError] = {}
_unreachable: dict[str | None, tuple[float, str]] = {}


def engine_names() -> list[str]:
    names = list(ENGINES["text"])
    return [n for n in names if n not in _LAST] + [n for n in _LAST if n in names]


def _is_connection_failure(exc: BaseException) -> bool:
    if isinstance(exc, _RefusedError):
        return False
    text = f"{type(exc).__name__} {exc}".lower()
    return any(word in text for word in _CONNECTION_WORDS)


def _ask(name: str, query: str, max_results: int, proxy: str | None) -> list[dict[str, Any]]:
    with _memory_lock:
        earlier = _refusals.get((proxy, name))
    if earlier and time.monotonic() < earlier.until:
        raise _RefusedError(earlier.status, earlier.until - time.monotonic())
    engine = DDGS(proxy=proxy, timeout=ENGINE_TIMEOUT_SECONDS)
    refusals = _watch(engine, name)
    try:
        results = engine.text(query, backend=name, max_results=max_results)
    except Exception:
        results = []
        if not refusals:
            raise
    if results or not refusals:
        return results
    with _memory_lock:
        # Another search asked at the same time and may have been told to wait longer.
        earlier = _refusals.get((proxy, name))
        _refusals[proxy, name] = max((e for e in (earlier, refusals[-1]) if e), key=_until)
    raise refusals[-1]


def _until(refusal: _RefusedError) -> float:
    return refusal.until


def _watch(engine: DDGS, name: str) -> list[_RefusedError]:
    """The refusals of this engine's requests, filled in as it makes them. ddgs reads a page that
    is not a 200 as a page without results, and says nothing of the status."""
    refusals: list[_RefusedError] = []

    def watched(request: Any) -> Any:
        def ask(*args: Any, **kwargs: Any) -> Any:
            response = request(*args, **kwargs)
            if response.status_code != 200:
                refusals.append(_RefusedError(response.status_code, _asked_wait(response)))
            return response

        return ask

    # Not public in ddgs: a version without them leaves the status unknown, as it was.
    engines = getattr(engine, "_get_engines", None)
    for asked in engines("text", name) if engines and hasattr(engine, "_engines_cache") else ():
        client = getattr(asked, "http_client", None)
        if client is not None:
            client.request = watched(client.request)
    return refusals


def _asked_wait(response: Any) -> float:
    headers = getattr(getattr(response, "_resp", None), "headers", None) or {}
    said = str(headers.get("retry-after") or "")
    seconds = float(said) if said.isdecimal() else _seconds_until(said)
    if seconds is None:
        seconds = REFUSAL_MEMORY_SECONDS
    return min(seconds, MAX_REFUSAL_MEMORY_SECONDS)


def _seconds_until(http_date: str) -> float | None:
    """`Retry-After` may be a date (RFC 9110, 10.2.3) instead of a number of seconds."""
    try:
        at = parsedate_to_datetime(http_date)
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return max((at - datetime.now(UTC)).total_seconds(), 0.0)


def _unreachable_message(proxy: str | None, tried: int) -> str:
    if proxy:
        return (
            f"Couldn't reach any of the {tried} search engines through the proxy "
            f"{without_credentials(proxy)}: every connection failed or timed out. The proxy may "
            "be down, or reach nothing beyond it. Tell the person to check the proxy (Settings > "
            "General > Proxy has a Test connection); searching again now won't help."
        )
    return (
        f"Couldn't reach any of the {tried} search engines from this network: every connection "
        "failed or timed out, which is what a network that blocks them looks like. If the person "
        "uses a proxy, it goes in Settings > General > Proxy; searching again now won't help. "
        "A site this network can reach may still open in the browser, if one is connected."
    )


def search(query: str, max_results: int, proxy: str | None) -> list[dict[str, Any]]:
    """Results from every engine that answered in time, in `engine_names()` order, one per URL."""
    with _memory_lock:
        remembered = _unreachable.get(proxy)
    if remembered and time.monotonic() - remembered[0] < UNREACHABLE_MEMORY_SECONDS:
        raise SearchUnreachableError(remembered[1])
    names = engine_names()
    pool = ThreadPoolExecutor(max_workers=len(names), thread_name_prefix="web-search")
    futures: dict[Future[list[dict[str, Any]]], str] = {
        pool.submit(_ask, name, query, max_results, proxy): name for name in names
    }
    answers: dict[str, list[dict[str, Any]]] = {}
    failures: dict[str, BaseException] = {}
    deadline = time.monotonic() + DEADLINE_SECONDS
    pending = set(futures)
    try:
        while pending:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            done, pending = wait(pending, timeout=left, return_when=FIRST_COMPLETED)
            for future in done:
                name = futures[future]
                failure = future.exception()
                if failure is None:
                    answers[name] = future.result()
                else:
                    failures[name] = failure
            if any(answers.values()):
                deadline = min(deadline, time.monotonic() + GRACE_SECONDS)
    finally:
        # Threads still waiting on an unreachable engine end at their own timeout, unawaited.
        pool.shutdown(wait=False, cancel_futures=True)
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for name in names:
        for result in answers.get(name) or []:
            url = str(result.get("href", ""))
            if url in seen:
                continue
            seen.add(url)
            results.append(result)
    if results:
        return results[:max_results]
    reached = set(answers) | {n for n, exc in failures.items() if not _is_connection_failure(exc)}
    if not reached:
        message = _unreachable_message(proxy, len(names))
        with _memory_lock:
            _unreachable[proxy] = (time.monotonic(), message)
        raise SearchUnreachableError(message)
    refused = [exc for exc in failures.values() if isinstance(exc, _RefusedError)]
    statuses = ", ".join(sorted({str(exc) for exc in refused}))
    unread = len(reached) - len(refused)
    if not unread:
        raise SearchEmptyError(
            f"Couldn't search for {query!r}: {len(refused)} search engine(s) refused the request "
            f"({statuses}). That says nothing about what there is to find, and searching again "
            "right away, in other words too, won't help.",
            refused=True,
        )
    raise SearchEmptyError(
        f"No results for {query!r}: {unread} search engine(s) sent a page without results. That "
        "is a query with no match or a check for automated traffic, which look the same here."
        + (f" {len(refused)} more refused the request ({statuses})." if refused else "")
        + " Try other words."
    )
