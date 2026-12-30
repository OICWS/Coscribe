"""The editable .env settings."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

from dotenv import dotenv_values
from fastapi import (
    APIRouter,
)

from ....config import PermissionMode, Settings
from ....runtime import (
    Environments,
    EnvSaveError,
    dotenv_path,
    edit_env,
    env_resolve_secret_for_display,
)
from ...provider_catalog import (
    PROVIDER_DEFAULT_MODEL_ENV_VARS,
    PROVIDER_KEY_ENV_VARS,
)
from ...schemas import (
    ConfigUpdate,
)
from ...state import AppState
from ..shared import _mask

# COSCRIBE_-prefixed Settings fields the panel exposes for editing.
# state_dir is deliberately omitted -- internal bookkeeping, not something
# a user needs to reach for.
COSCRIBE_ENV_VARS = [
    "COSCRIBE_DEFAULT_MODEL",
    "COSCRIBE_WORKSPACE_ROOT",
    "COSCRIBE_SKILLS_DIR",
    "COSCRIBE_MEMORY_PATH",
    "COSCRIBE_MCP_CONFIG_PATH",
    "COSCRIBE_PROVIDERS_CONFIG_PATH",
    "COSCRIBE_HOOKS_CONFIG_PATH",
    "COSCRIBE_LOG_LEVEL",
    "COSCRIBE_EXTRA_READABLE_DIRS",
    "COSCRIBE_EXTRA_WRITABLE_DIRS",
    "COSCRIBE_EXTRA_DELETABLE_DIRS",
    "COSCRIBE_MAX_TURNS",
    "COSCRIBE_DEFAULT_PERMISSION_MODE",
    "COSCRIBE_ALLOW_BYPASS_MODE",
    "COSCRIBE_CODE_MODEL",
    "COSCRIBE_SIDE_MODEL",
    "COSCRIBE_CODE_MODULE_ENABLED",
    "COSCRIBE_PROMPT_SUGGESTIONS",
    "COSCRIBE_BACKGROUND_AGENTS",
    "COSCRIBE_PAID_WEB_SEARCH_ENABLED",
    "COSCRIBE_ARCHIVE_INACTIVE_DAYS",
    "COSCRIBE_WEBHOOK_PORT",
]


def _number(value: str) -> int:
    return int(value) if value.strip().isdigit() else -1


# Settings that are blank or a number in a range: the check, and what a wrong value is told.
_NUMBERS: dict[str, tuple[Callable[[str], bool], str]] = {
    "COSCRIBE_ARCHIVE_INACTIVE_DAYS": (
        str.isdigit,
        "must be a number of days, or blank to never archive",
    ),
    "COSCRIBE_WEBHOOK_PORT": (
        lambda value: 1024 <= _number(value) <= 65535,
        "must be a port from 1024 to 65535, or blank for 8790",
    ),
}


# Settings update_config applies to the running server as well as .env.
LIVE_SETTINGS = {
    "COSCRIBE_DEFAULT_MODEL": "default_model",
    "COSCRIBE_MAX_TURNS": "max_turns",
    "COSCRIBE_DEFAULT_PERMISSION_MODE": "default_permission_mode",
    "COSCRIBE_ALLOW_BYPASS_MODE": "allow_bypass_mode",
    "COSCRIBE_CODE_MODEL": "code_model",
    "COSCRIBE_SIDE_MODEL": "side_model",
    "COSCRIBE_CODE_MODULE_ENABLED": "code_module_enabled",
    "COSCRIBE_PROMPT_SUGGESTIONS": "prompt_suggestions",
    "COSCRIBE_BACKGROUND_AGENTS": "background_agents",
    "COSCRIBE_PAID_WEB_SEARCH_ENABLED": "paid_web_search_enabled",
    "COSCRIBE_ARCHIVE_INACTIVE_DAYS": "archive_inactive_days",
    "COSCRIBE_EXTRA_READABLE_DIRS": "extra_readable_dirs",
    "COSCRIBE_EXTRA_WRITABLE_DIRS": "extra_writable_dirs",
    "COSCRIBE_EXTRA_DELETABLE_DIRS": "extra_deletable_dirs",
}
_FOLDER_KEYS = {key for key in LIVE_SETTINGS if key.startswith("COSCRIBE_EXTRA_")}


# Read by the browser UI only (home greeting), so the server needs neither a
# Settings field nor a restart for them.
PROFILE_ENV_VARS = ["COSCRIBE_USER_NAME", "COSCRIBE_USER_ROLE"]


# Desktop-shell-consumed, not Settings-backed (see office-agent-desktop's
# sidecar.ts's shouldKeepRunningInBackground(), which reads this same
# .env file directly -- this Python process never branches on it; the
# now-legacy Tauri shell's own src-tauri/src/lib.rs did the equivalent
# before the Electron migration) -- so it's a separate list from
# COSCRIBE_ENV_VARS above for the same reason
# PROVIDER_DEFAULT_MODEL_ENV_VARS already is: update_config's own
# restart_required computation is keyed off COSCRIBE_ENV_VARS membership,
# and this one needs no coscribe-web restart to take effect (the desktop
# shell just re-reads the file at the next window-close, live).
DESKTOP_ENV_VARS = [
    "COSCRIBE_BACKGROUND_ON_CLOSE",
    "COSCRIBE_UPDATE_CHECK",
    "COSCRIBE_NOTIFICATIONS",
    "COSCRIBE_FLASH_ON_ATTENTION",
    "COSCRIBE_KEEP_AWAKE",
    "COSCRIBE_KEEP_AWAKE_ON_BATTERY",
]


# Kept in .env rather than the browser's own storage: the desktop app
# serves the page from a new port each launch, and browser storage
# doesn't survive an origin change.
APPEARANCE_ENV_VARS: dict[str, tuple[str, ...]] = {
    "COSCRIBE_THEME": ("system", "light", "dark"),
    "COSCRIBE_UI_LANGUAGE": ("en", "zh-CN"),
    "COSCRIBE_INTERFACE_FONT": ("inter", "default", "system"),
    "COSCRIBE_MOTION": ("system", "reduced"),
    "COSCRIBE_CONVERSATION_VIEW": ("detailed", "simple"),
    "COSCRIBE_PANEL_LAYOUT": ("flexible", "tabbed"),
}


# Old installations can keep their .env untouched until the person next chooses a font.
_INTERFACE_FONT_ALIASES = {
    "simplified-chinese": "default",
    "segoe-ui": "system",
    "dyslexic": "default",
}


def _appearance_value(key: str, value: str) -> str:
    return _INTERFACE_FONT_ALIASES.get(value, value) if key == "COSCRIBE_INTERFACE_FONT" else value


# Blank is a silent footgun for these -- Path("") resolves to Path("."),
# and blank COSCRIBE_DEFAULT_MODEL/COSCRIBE_LOG_LEVEL make Settings()
# construction (default_model) or logging.basicConfig (log_level) raise
# outright on next startup. COSCRIBE_MCP_CONFIG_PATH/HOOKS_CONFIG_PATH
# are deliberately excluded -- config.py's Settings already treats a blank
# string there as "unset" gracefully -- and so are provider API keys, where
# blank just means "not configured," discovered at use time, not startup.
BLANK_UNSAFE_ENV_VARS = {
    "COSCRIBE_DEFAULT_MODEL",
    "COSCRIBE_WORKSPACE_ROOT",
    "COSCRIBE_SKILLS_DIR",
    "COSCRIBE_MEMORY_PATH",
    "COSCRIBE_LOG_LEVEL",
    "COSCRIBE_MAX_TURNS",
    "COSCRIBE_DEFAULT_PERMISSION_MODE",
}


# Blank here means the chat's own model.
_OPTIONAL_MODEL_KEYS = {"COSCRIBE_CODE_MODEL", "COSCRIBE_SIDE_MODEL"}


_BOOLEAN_CODE_KEYS = {
    "COSCRIBE_UPDATE_CHECK",
    "COSCRIBE_ALLOW_BYPASS_MODE",
    "COSCRIBE_CODE_MODULE_ENABLED",
    "COSCRIBE_PROMPT_SUGGESTIONS",
    "COSCRIBE_BACKGROUND_AGENTS",
    "COSCRIBE_PAID_WEB_SEARCH_ENABLED",
}


def _live_value(key: str, value: str) -> Any:
    """A LIVE_SETTINGS value as its Settings field holds it."""
    if key == "COSCRIBE_MAX_TURNS":
        return int(value)
    if key in _BOOLEAN_CODE_KEYS:
        return value == "true"
    if key == "COSCRIBE_CODE_MODEL":
        return value.strip() or None
    if key == "COSCRIBE_ARCHIVE_INACTIVE_DAYS":
        return int(value) if value.strip() and int(value) > 0 else None
    if key in _FOLDER_KEYS:
        return [Path(entry.strip()) for entry in value.split(",") if entry.strip()]
    return value


def _allowed_folders(settings: Any) -> set[str]:
    lists = (
        settings.extra_readable_dirs,
        settings.extra_writable_dirs,
        settings.extra_deletable_dirs,
    )
    # Moving between access levels or changing a folder's spelling is not a revocation.
    return {
        os.path.normcase(str(folder.expanduser().resolve()))
        for folders in lists
        for folder in folders
    }


def _drop_from_workspaces(state: AppState, before: set[str]) -> None:
    """A folder taken off Allowed folders leaves every workspace that used it (decision 0053)."""
    removed = before - _allowed_folders(state.settings)
    if removed:
        Environments(state.settings.state_dir).drop_folders(removed)


def _save_settings(settings: Settings, applied: dict[str, str]) -> None:
    if not applied:
        return
    with edit_env() as update:
        for key, value in applied.items():
            if key in PROVIDER_KEY_ENV_VARS:
                update.provider(key, value)
            else:
                update.changes[key] = value
    # The SDKs and live sessions must see only committed settings.
    for key, value in applied.items():
        if key in PROVIDER_KEY_ENV_VARS:
            os.environ[key] = value
        elif key in LIVE_SETTINGS:
            setattr(settings, LIVE_SETTINGS[key], _live_value(key, value))


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    settings = state.settings

    # -- /api/config, /api/mcp/*, /api/providers/* -- direct ports of
    # web/app.py's identical endpoints (see this module's docstring for the
    # one behavioral difference: config changes here apply to the next new
    # session, not every already-open one).

    @router.get("/api/config")
    async def get_config() -> dict[str, Any]:
        values = dotenv_values(dotenv_path())
        result: dict[str, Any] = {}
        for key in PROVIDER_KEY_ENV_VARS:
            value = env_resolve_secret_for_display(values.get(key) or None)
            result[key] = {"set": bool(value), "masked": _mask(value) if value else None}
        for key in PROVIDER_DEFAULT_MODEL_ENV_VARS:
            result[key] = values.get(key) or None
        for key in (*COSCRIBE_ENV_VARS, *PROFILE_ENV_VARS, *DESKTOP_ENV_VARS):
            result[key] = values.get(key) or None
        for key in APPEARANCE_ENV_VARS:
            result[key] = _appearance_value(key, values.get(key) or "") or None
        result["COSCRIBE_PAID_WEB_SEARCH_ENABLED"] = str(settings.paid_web_search_enabled).lower()
        return result

    @router.post("/api/config")
    async def update_config(payload: ConfigUpdate) -> dict[str, Any]:
        allowed = (
            set(PROVIDER_KEY_ENV_VARS)
            | set(PROVIDER_DEFAULT_MODEL_ENV_VARS)
            | set(COSCRIBE_ENV_VARS) | set(PROFILE_ENV_VARS)
            | set(DESKTOP_ENV_VARS)
            | set(APPEARANCE_ENV_VARS)
        )
        rejected: dict[str, str] = {}
        applied: dict[str, str] = {}
        folders_before = _allowed_folders(settings)
        for key, value in payload.updates.items():
            if key not in allowed:
                continue
            if key in BLANK_UNSAFE_ENV_VARS and not value.strip():
                rejected[key] = "cannot be blank"
                continue
            if key == "COSCRIBE_DEFAULT_MODEL" and ":" not in value:
                rejected[key] = 'must be a "provider:model" string, e.g. "anthropic:sonnet"'
                continue
            if key in _OPTIONAL_MODEL_KEYS and value.strip() and ":" not in value:
                rejected[key] = 'must be a "provider:model" string, or blank for the default model'
                continue
            if key in _BOOLEAN_CODE_KEYS and value not in ("true", "false"):
                rejected[key] = 'must be "true" or "false"'
                continue
            if key == "COSCRIBE_MAX_TURNS" and not (value.strip().isdigit() and int(value) > 0):
                rejected[key] = "must be a positive integer"
                continue
            if key in _NUMBERS and value and not _NUMBERS[key][0](value):
                rejected[key] = _NUMBERS[key][1]
                continue
            if key == "COSCRIBE_DEFAULT_PERMISSION_MODE" and value not in get_args(PermissionMode):
                rejected[key] = f"must be one of {', '.join(get_args(PermissionMode))}"
                continue
            value = _appearance_value(key, value)
            if key in APPEARANCE_ENV_VARS and value not in APPEARANCE_ENV_VARS[key]:
                rejected[key] = f"must be one of {', '.join(APPEARANCE_ENV_VARS[key])}"
                continue
            if key in PROVIDER_DEFAULT_MODEL_ENV_VARS and ":" in value:
                rejected[key] = (
                    'must be a bare model id, e.g. "claude-opus-5" -- no "provider:" prefix'
                )
                continue
            applied[key] = value
        try:
            _save_settings(settings, applied)
        except EnvSaveError:
            reason = "Could not save settings. Check the settings file and keychain."
            rejected.update(dict.fromkeys(applied, reason))
            return {"restart_required": False, "rejected": rejected}
        _drop_from_workspaces(state, folders_before)
        # Update each session only after the new limits are recorded. Its live folder list
        # must drop a removed folder even while its agent waits for a response.
        if applied.keys() & _FOLDER_KEYS:
            for session in list(state.sessions.values()):
                session.allowed_folders_changed()
        restart_required = any(
            key in COSCRIBE_ENV_VARS and key not in LIVE_SETTINGS for key in applied
        )
        return {"restart_required": restart_required, "rejected": rejected}

    return router
