"""Run coscribe-web for the browser suite with a single recovery for a busy catalog host."""

import logging
import re
import time
from collections.abc import Callable
from functools import partial

import httpx


def download(fetch: Callable[[str], bytes], url: str) -> bytes:
    try:
        return fetch(url)
    except httpx.HTTPStatusError as exc:
        # Discover pins every file to a commit and checks the bytes against its SHA-256.
        # Only repeat that read, never the Add request or an installation that failed a check.
        if (
            exc.response.status_code != 503
            or "Retry-After" in exc.response.headers
            or exc.request.method != "GET"
            or str(exc.request.url) != url
            or not re.fullmatch(
                r"https://raw\.githubusercontent\.com/[^/]+/[^/]+/[0-9a-f]{40}/.+", url
            )
        ):
            raise
        logging.warning("Catalog host returned 503. Repeating the pinned download once.")
        time.sleep(1)
        return fetch(url)


if __name__ == "__main__":
    from coscribe.tools import skill_catalog
    from coscribe.web.app import main

    skill_catalog._download = partial(download, skill_catalog._download)
    main()
