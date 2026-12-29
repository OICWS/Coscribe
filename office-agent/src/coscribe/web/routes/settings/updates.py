"""Optional native desktop version notice from public release metadata."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import stat
from typing import Any

import httpx
from dotenv.parser import parse_stream
from fastapi import APIRouter

from .... import __desktop_update_channel__, __version__
from ....runtime import configured_proxy, dotenv_path
from ...state import AppState

_URL = "https://api.github.com/repos/OICWS/Coscribe/releases?per_page=100"
_RELEASE_PAGE = "https://github.com/OICWS/Coscribe/releases/tag/"
_ENABLED = "COSCRIBE_UPDATE_CHECK"
# web.app imports routes before prepare_env loads .env over the process
# environment. Keep launcher identity separate from editable configuration.
_PACKAGED_DESKTOP = os.getenv("COSCRIBE_DESKTOP_UPDATES") == "1"
_DESKTOP_UPDATE_VERSION = os.getenv("COSCRIBE_DESKTOP_UPDATE_VERSION")
_LIMIT = 256 * 1024
_TIMEOUT = 5.0
_VERSION = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?\Z"
)
VersionKey = tuple[tuple[int, int, int], bool, tuple[tuple[int, int | str], ...]]


def _version(value: str) -> VersionKey | None:
    if len(value) > 64:
        return None
    match = _VERSION.fullmatch(value)
    if not match:
        return None
    parts = (match[4] or "").split(".") if match[4] else []
    if any(p.isdigit() and len(p) > 1 and p.startswith("0") for p in parts):
        return None
    identifiers: tuple[tuple[int, int | str], ...] = tuple(
        (0, int(p)) if p.isdigit() else (1, p) for p in parts
    )
    return (int(match[1]), int(match[2]), int(match[3])), not parts, identifiers


def newest_release(current: str, releases: Any) -> dict[str, str] | None:
    """Only ordered published versions are comparable; an unversioned beta
    tag, drafts and malformed metadata cannot establish a newer build."""
    installed = _version(current)
    if installed is None or not installed[1] or not isinstance(releases, list):
        return None
    best = installed
    result = None
    for item in releases:
        if not isinstance(item, dict) or item.get("draft") is not False:
            continue
        tag = item.get("tag_name")
        prerelease = item.get("prerelease")
        if not isinstance(tag, str) or not isinstance(prerelease, bool):
            continue
        candidate = tag.removeprefix("v")
        key = _version(candidate)
        if key is None or key <= best or prerelease or not key[1]:
            continue
        notes = item.get("body")
        best = key
        result = {
            "version": candidate,
            "tag": tag,
            "notes": notes[:400] if isinstance(notes, str) else "",
            "url": _RELEASE_PAGE + tag,
        }
    return result


def _enabled() -> bool:
    if not _PACKAGED_DESKTOP:
        return False
    try:
        path = dotenv_path()
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            # Only a genuinely absent config gets the fresh-install default.
            return True
        if not stat.S_ISREG(mode):
            return False
        # dotenv_values skips malformed bindings and conflates absent and
        # valueless keys. Use the same parser with its error information.
        text = path.read_text(encoding="utf-8")
        if "\x00" in text:
            return False
        enabled = True
        seen = False
        for binding in parse_stream(io.StringIO(text)):
            if binding.error or (binding.key is not None and binding.value is None):
                return False
            if binding.key == _ENABLED:
                if seen:
                    return False
                seen = True
                enabled = binding.value == "true"
        return enabled
    except (OSError, ValueError):
        return False


def _stable_bundle() -> bool:
    # The server's frozen build marker and desktop's independently read
    # manifest/version must agree. Default, legacy and preview builds stay
    # quiet even if the saved preference says yes.
    key = _version(__version__)
    return (
        __desktop_update_channel__ == "stable"
        and _DESKTOP_UPDATE_VERSION == __version__
        and key is not None
        and key[1]
    )


async def _fetch_releases() -> Any:
    # Nothing about the user's account, app version or conversations is needed.
    # The active saved proxy is the same one used by the running server.
    async with httpx.AsyncClient(
        proxy=configured_proxy(_URL), trust_env=False, follow_redirects=False, timeout=_TIMEOUT
    ) as client:
        async with client.stream(
            "GET", _URL, headers={"Accept": "application/vnd.github+json", "User-Agent": "Coscribe"}
        ) as response:
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > _LIMIT:
                    return None
                data.extend(chunk)
            return json.loads(data)


class ReleaseCheck:
    """One bounded attempt per installed app launch. Failure stays silent."""

    def __init__(self) -> None:
        self.checked = False
        self.update: dict[str, str] | None = None
        self.lock = asyncio.Lock()

    async def status(self) -> dict[str, Any]:
        if not _enabled():
            return {"enabled": False, "update": None}
        async with self.lock:
            if not _enabled():
                return {"enabled": False, "update": None}
            if not _stable_bundle():
                self.update = None
                return {"enabled": True, "update": None}
            if not self.checked:
                self.checked = True
                try:
                    releases = await asyncio.wait_for(_fetch_releases(), timeout=_TIMEOUT)
                    self.update = newest_release(__version__, releases)
                except (
                    OSError,
                    ValueError,
                    TimeoutError,
                    ImportError,
                    RecursionError,
                    httpx.HTTPError,
                ):
                    self.update = None
            if not _enabled():
                # A saved change while the request was in flight wins. Do not
                # retain the pending result for a later notification.
                self.update = None
                return {"enabled": False, "update": None}
            if not _stable_bundle():
                self.update = None
            return {"enabled": True, "update": self.update}


def router(_state: AppState) -> APIRouter:
    routes = APIRouter()
    check = ReleaseCheck()

    async def app_update() -> dict[str, Any]:
        return await check.status()

    routes.add_api_route("/api/app-update", app_update, methods=["GET"])
    return routes
