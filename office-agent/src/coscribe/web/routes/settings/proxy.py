"""Proxy settings take effect on restart. A saved password stays in the system keychain."""

from __future__ import annotations

import asyncio
import sys
import urllib.request
from typing import Any
from urllib.parse import unquote, urlsplit

from dotenv import dotenv_values
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ....config import Settings
from ....runtime import (
    DEFAULT_BYPASS,
    PROXY_ENV_VARS,
    PROXY_MODES,
    EnvSaveError,
    ProxyError,
    ProxySetting,
    configured_proxy,
    dotenv_path,
    edit_env,
    env_resolve_secret_for_display,
    keychain_available,
    load_custom_providers,
    parse_address,
    proxy_env,
    proxy_url,
    try_connection,
    without_credentials,
)
from ...schemas import ProxyUpdate
from ...state import AppState

MODE_ENV = "COSCRIBE_PROXY_MODE"
ADDRESS_ENV = "COSCRIBE_PROXY_ADDRESS"
BYPASS_ENV = "COSCRIBE_PROXY_BYPASS"
USERNAME_ENV = "COSCRIBE_PROXY_USERNAME"
_KEYCHAIN_REF = "setting:proxy"

# What "Test connection" reaches: the default model's provider, since that is what has to work.
_BUILTIN_TARGETS = {
    "anthropic": "https://api.anthropic.com/",
    "openai": "https://api.openai.com/",
    "gemini": "https://generativelanguage.googleapis.com/",
}
_FALLBACK_TARGET = "https://pypi.org/simple/"


def _env_values() -> dict[str, str | None]:
    return dict(dotenv_values(dotenv_path()))


def _saved_mode(values: dict[str, str | None]) -> str:
    mode = values.get(MODE_ENV) or "system"
    return mode if mode in PROXY_MODES else "system"


def _saved_password(values: dict[str, str | None]) -> str:
    try:
        url = env_resolve_secret_for_display(values.get("HTTPS_PROXY") or None) or ""
        password = urlsplit(url).password
    except (RuntimeError, ValueError):
        return ""
    return unquote(password) if password else ""


def _current(values: dict[str, str | None]) -> dict[str, Any]:
    active = configured_proxy()
    return {
        "mode": _saved_mode(values),
        "address": values.get(ADDRESS_ENV) or "",
        "bypass": values.get(BYPASS_ENV) or DEFAULT_BYPASS,
        "username": values.get(USERNAME_ENV) or "",
        "password_set": _saved_mode(values) == "manual" and bool(_saved_password(values)),
        # What this running server uses, which a saved change alters only after a restart.
        "active": without_credentials(active) if active else None,
        "keychain": keychain_available(),
    }


def _setting(payload: ProxyUpdate, values: dict[str, str | None]) -> ProxySetting:
    if payload.mode != "manual":
        return ProxySetting(mode=payload.mode)
    username = payload.username.strip()
    address = parse_address(payload.address)
    password = payload.password
    if password is None:
        # A saved password stays with the proxy it was saved for: a mistyped host must not be
        # sent the person's company credential, by Test connection or by Save.
        same_proxy = username == (values.get(USERNAME_ENV) or "") and address == values.get(
            ADDRESS_ENV
        )
        password = _saved_password(values) if same_proxy else ""
    return ProxySetting(
        mode="manual",
        address=address,
        bypass=payload.bypass.strip() or DEFAULT_BYPASS,
        username=username,
        password=password if username else "",
    )


def _system_proxy(values: dict[str, str | None]) -> str | None:
    """The proxy System would use. While Manual or No proxy is saved, this process's variables
    are that setting's, so only Windows' own setting is left to read."""
    if _saved_mode(values) == "system":
        return configured_proxy()
    if sys.platform == "win32":
        proxies = urllib.request.getproxies_registry()
        return proxies.get("https") or proxies.get("http") or None
    return None


def _bypassed(setting: ProxySetting, target: str) -> bool:
    host = (urlsplit(target).hostname or "").lower()
    for entry in proxy_env(setting, "")["NO_PROXY"].lower().split(","):
        entry = entry.lstrip("*").lstrip(".")
        if entry and (host == entry or host.endswith("." + entry)):
            return True
    return False


def _test_target(settings: Settings) -> str:
    provider = settings.default_model.partition(":")[0]
    if provider in _BUILTIN_TARGETS:
        return _BUILTIN_TARGETS[provider]
    path = settings.providers_config_path
    try:
        custom = load_custom_providers(path) if path is not None else {}
    except (OSError, ValueError, RuntimeError):
        custom = {}
    return custom.get(provider, {}).get("base_url") or _FALLBACK_TARGET


def _write(payload: ProxyUpdate) -> None:
    with edit_env() as update:
        values = update.resolved_values()
        setting = _setting(payload, values)
        changes = update.changes
        if setting.mode != values.get(MODE_ENV):
            changes[MODE_ENV] = setting.mode
        if setting.mode == "system":
            # Leave variables set by hand under System alone.
            if _saved_mode(values) != "system":
                changes.update(dict.fromkeys(PROXY_ENV_VARS))
            return

        url = proxy_url(setting)
        if setting.mode == "manual":
            # Leave unchanged expressions in place instead of copying expanded values to disk.
            for key, value in (
                (ADDRESS_ENV, setting.address),
                (BYPASS_ENV, setting.bypass),
                (USERNAME_ENV, setting.username),
            ):
                if value != (values.get(key) or ""):
                    changes[key] = value or None
            same = (
                _saved_mode(values) == "manual"
                and setting.address == values.get(ADDRESS_ENV)
                and setting.username == (values.get(USERNAME_ENV) or "")
            )
            # Reuse the original bindings in place, including legacy plaintext. Omission
            # must not clear a stored password just because the vault is currently locked.
            if same and values.get("HTTPS_PROXY") and (
                payload.password is None
                or (setting.password and _saved_password(values) == setting.password)
            ):
                for key, value in proxy_env(setting, "").items():
                    if key.upper() not in {"HTTP_PROXY", "HTTPS_PROXY"}:
                        changes[key] = value
                return
            if setting.password:
                url = update.stage(_KEYCHAIN_REF, url)
        changes.update(proxy_env(setting, url))


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    settings = state.settings

    async def get_proxy() -> dict[str, Any]:
        return _current(_env_values())

    async def put_proxy(payload: ProxyUpdate) -> Any:
        try:
            _write(payload)
        except ProxyError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        except EnvSaveError:
            return JSONResponse(
                {"error": "Could not save the proxy. Check the settings file and keychain."},
                status_code=422,
            )
        return {**_current(_env_values()), "restart_required": True}

    async def test_proxy(payload: ProxyUpdate) -> Any:
        values = _env_values()
        try:
            setting = _setting(payload, values)
        except ProxyError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        target = _test_target(settings)
        proxy: str | None = None
        if setting.mode == "manual" and not _bypassed(setting, target):
            proxy = proxy_url(setting)
        elif setting.mode == "system":
            proxy = _system_proxy(values)
        result = await asyncio.to_thread(try_connection, proxy, target)
        return {**result, "proxy": without_credentials(proxy) if proxy else None}

    router.add_api_route("/api/settings/proxy", get_proxy, methods=["GET"])
    router.add_api_route("/api/settings/proxy", put_proxy, methods=["PUT"])
    router.add_api_route("/api/settings/proxy/test", test_proxy, methods=["POST"])
    return router
