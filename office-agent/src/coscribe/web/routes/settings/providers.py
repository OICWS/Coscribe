"""Model providers."""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values
from fastapi import (
    APIRouter,
    HTTPException,
)

from ....config import Settings
from ....runtime import (
    HEADER_PREFIX,
    EnvSaveError,
    delete_secret,
    dotenv_path,
    edit_env,
    request_headers,
    resolve_secret,
    store_secret,
)
from ....state_files import write_state
from ...provider_catalog import (
    BUILTIN_CATALOG,
    BUILTIN_PROVIDERS,
    PROVIDER_CATALOG,
    builtin_models,
    custom_models,
    model_row,
)
from ...schemas import (
    ProviderHeader,
    ProviderModelsRequest,
    ProviderTestRequest,
    ProviderTestResult,
    ProviderUpdate,
)
from ...state import AppState
from ..shared import _read_providers_raw
from .provider_checks import check_provider_connection


def _save_builtin(
    provider: dict[str, str], api_key: str, models: tuple[list[str], str], settings: Settings
) -> bool:
    key = provider["api_key_env"]
    if not api_key.strip() and not os.environ.get(key):
        return False
    default = f"{provider['key']}:{models[1]}"
    with edit_env() as update:
        if api_key.strip():
            update.provider(key, api_key)
        update.changes[provider["models_env"]] = ",".join(models[0])
        update.changes[provider["default_model_env"]] = models[1]
        if not settings.default_model:
            update.changes["COSCRIBE_DEFAULT_MODEL"] = default
    # SDKs read the live environment. Publish nothing to them before the file commits.
    if api_key.strip():
        os.environ[key] = api_key
    if not settings.default_model:
        settings.default_model = default
    return True


def _custom_key(
    name: str, payload: ProviderUpdate, existing: dict[str, Any] | None
) -> tuple[Any, str] | str:
    """(what providers.json stores, the real key) for a custom provider, keeping the saved
    key when the payload's is blank; a rejection reason when the form can't be saved."""
    api_key = payload.api_key
    if not payload.base_url.strip():
        return "base_url cannot be blank"
    if api_key.strip():
        return store_secret(f"custom-provider:{name}", api_key), api_key
    stored = (existing or {}).get("api_key")
    if not stored:
        return "api_key cannot be blank"
    try:
        return stored, resolve_secret(stored) or ""
    except RuntimeError:
        return "the saved key can't be read here; enter it again"


# Each built-in's own model list. Anthropic's is not OpenAI-compatible; Gemini serves one through
# its OpenAI compatibility layer.
_BUILTIN_MODEL_LISTS = {
    "openai": "https://api.openai.com/v1/models",
    "anthropic": "https://api.anthropic.com/v1/models?limit=1000",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/models",
}


def _builtin_provider(name: str) -> dict[str, str] | None:
    return next((p for p in BUILTIN_PROVIDERS if p["key"] == name.lower()), None)


def _list_headers(provider: str, api_key: str) -> dict[str, str]:
    if provider == "anthropic":
        return {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {api_key}"}


def _models_to_save(
    builtin: dict[str, str] | None, payload: ProviderUpdate, existing: dict[str, Any] | None
) -> tuple[list[str], str] | None:
    """(the models turned on, the default one) to save: the payload's, else the ones already
    saved; None when there are none, since the model picker offers nothing else."""
    models = list(dict.fromkeys(m.strip() for m in payload.models if m.strip()))
    default = payload.default_model.strip()
    if not models and not default:
        if builtin is not None:
            models, default = builtin_models(builtin, dotenv_values(dotenv_path()))
        else:
            models, default = (
                custom_models(existing or {}),
                (existing or {}).get("default_model", ""),
            )
    if default and default not in models:
        models.insert(0, default)
    if not models:
        return None
    return models, default if default in models else models[0]


def _connection_problem(base_url: str, api_format: str, api_version: str) -> str | None:
    try:
        url = urlsplit(base_url)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None:
            return "Enter an HTTP or HTTPS base URL."
        port = url.port
        if port == 0 or url.query or url.fragment:
            return "Enter a base URL without query parameters or a fragment."
    except ValueError:
        return "Enter a valid provider base URL."
    path = url.path.rstrip("/")
    if api_format == "azure":
        if not api_version:
            return "Enter the Azure API version."
        if "openai" in path.split("/"):
            return (
                "Enter the Azure resource endpoint without the /openai path. "
                "For an /openai/v1 endpoint, choose OpenAI compatible instead."
            )
    elif path.endswith(("/chat/completions", "/responses")):
        return "Enter the base URL without the final /chat/completions or /responses path."
    return None


def _protocol_to_save(payload: ProviderUpdate, existing: dict[str, Any]) -> dict[str, str] | str:
    api_format = payload.api_format or existing.get("api_format")
    if api_format is None:
        return {}
    api_version = (
        payload.api_version if payload.api_version is not None else existing.get("api_version", "")
    )
    api_version = api_version.strip()
    if problem := _connection_problem(payload.base_url.strip(), api_format, api_version):
        return problem
    options = {"api_format": api_format}
    if api_format == "azure":
        options["api_version"] = api_version
    return options


# RFC 9110's token characters.
_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
# Coscribe sets these itself; a second copy would replace the key or break the request.
_RESERVED_HEADERS = frozenset(
    {
        "api-key",
        "authorization",
        "connection",
        "content-length",
        "content-type",
        "cookie",
        "host",
        "transfer-encoding",
    }
)
_MAX_HEADERS = 20


def _headers_to_save(
    headers: list[ProviderHeader] | None, existing: dict[str, Any]
) -> list[dict[str, str]] | str:
    """The extra request headers providers.json keeps (the saved ones when `headers` is None),
    or why they can't be saved."""
    if headers is None:
        return list(existing.get("extra_headers") or [])
    if len(headers) > _MAX_HEADERS:
        return f"Add at most {_MAX_HEADERS} extra request headers."
    saved: list[dict[str, str]] = []
    seen: set[str] = set()
    for header in headers:
        name, value = header.name.strip(), header.value.strip()
        if not _HEADER_NAME.match(name):
            return f"Enter a valid header name instead of {name!r}."
        if name.lower() in _RESERVED_HEADERS:
            return f"Coscribe sets {name} itself; remove it from the extra headers."
        if name.lower() in seen:
            return f"The header {name} is listed twice."
        if any(c in value for c in "\r\n\0"):
            return f"The value of {name} must be on one line."
        # HTTP clients send header values as ASCII; anything else fails at the first request.
        if not value.isascii() or not value.isprintable():
            return f"The value of {name} can use only English letters, digits and symbols."
        seen.add(name.lower())
        saved.append({"name": name, "value": value})
    return saved


def _header_settings(headers: list[dict[str, str]]) -> dict[str, str]:
    """`headers` as the runtime settings carry them (see load_custom_providers)."""
    return {HEADER_PREFIX + h["name"]: h["value"] for h in headers}


def _request_headers(
    payload: ProviderModelsRequest, providers_config_path: Path | None
) -> dict[str, str] | str:
    """The settings for the payload's extra headers (the saved ones when it has none), or why
    they can't be used."""
    saved: dict[str, Any] = {}
    if payload.extra_headers is None and providers_config_path is not None:
        saved = _read_providers_raw(providers_config_path)["providers"].get(
            payload.name.strip(), {}
        )
    headers = _headers_to_save(payload.extra_headers, saved)
    return headers if isinstance(headers, str) else _header_settings(headers)


def _saved_key(entry: dict[str, Any]) -> str:
    try:
        return resolve_secret(entry.get("api_key")) or ""
    except RuntimeError:
        return ""


async def _test_provider(payload: ProviderTestRequest, settings: Settings) -> ProviderTestResult:
    providers_config_path = settings.providers_config_path
    name = payload.name.strip()
    if _builtin_provider(name) is not None:
        return ProviderTestResult(error="Select a custom provider to run this test.")
    base_url = payload.base_url.strip()
    api_version = payload.api_version.strip()
    if problem := _connection_problem(
        base_url, payload.api_format or "chat_completions", api_version
    ):
        return ProviderTestResult(error=problem)
    model = payload.model.strip()
    if not model:
        return ProviderTestResult(error="Select a model to test.")
    api_key = payload.api_key.strip()
    if not api_key and providers_config_path is not None:
        saved = _read_providers_raw(providers_config_path)["providers"].get(name, {})
        if saved.get("base_url", "").strip().rstrip("/") == base_url.rstrip("/"):
            api_key = _saved_key(saved)
    if not api_key:
        return ProviderTestResult(error="Enter the API key for this URL.")
    headers = _request_headers(payload, providers_config_path)
    if isinstance(headers, str):
        return ProviderTestResult(error=headers)
    config = {
        "base_url": base_url,
        "api_key": api_key,
        "api_version": api_version,
        **headers,
    }
    if payload.api_format is not None:
        config["api_format"] = payload.api_format
    error = await check_provider_connection(config, model, settings.default_effort)
    return ProviderTestResult(error=error)


def _models_target(
    payload: ProviderModelsRequest, providers_config_path: Path | None
) -> tuple[str, dict[str, str]] | str:
    """(the URL listing a provider's models, the headers it needs), a blank key falling back to
    the saved one; or why it can't be listed."""
    name = payload.name.strip()
    api_key = payload.api_key.strip()
    builtin = _builtin_provider(name)
    extra: dict[str, str] = {}
    if builtin is not None:
        url = _BUILTIN_MODEL_LISTS[builtin["key"]]
        api_key = api_key or os.environ.get(builtin["api_key_env"], "")
    else:
        headers = _request_headers(payload, providers_config_path)
        if isinstance(headers, str):
            return headers
        if payload.api_format == "azure":
            return "Add the Azure deployment name manually."
        base_url = payload.base_url.strip()
        if not base_url:
            return "Enter the base URL first."
        url = base_url.rstrip("/") + "/models"
        if not api_key and providers_config_path is not None:
            stored = _read_providers_raw(providers_config_path)["providers"].get(name, {})
            api_key = _saved_key(stored)
        # One id per listing: no conversation asked for it.
        extra = request_headers({"base_url": base_url, **headers}, uuid.uuid4().hex)
    if not api_key:
        return "Enter the API key first."
    return url, {**extra, **_list_headers(name.lower(), api_key)}


async def list_provider_models(url: str, headers: dict[str, str]) -> dict[str, Any]:
    """The model IDs a provider lists at `url` (`{"data": [{"id": ...}]}`, as OpenAI-compatible
    services and Anthropic answer), or why they couldn't be listed."""
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, headers=headers)
    except httpx.TimeoutException:
        return {"models": [], "error": "The provider didn't answer within 15 s."}
    except httpx.HTTPError as exc:
        return {"models": [], "error": f"Couldn't reach the provider: {exc}."}
    if response.status_code in (401, 403):
        return {"models": [], "error": "The provider refused the API key."}
    if response.status_code >= 400:
        return {"models": [], "error": f"The provider answered {response.status_code} at /models."}
    try:
        data = response.json().get("data")
    except (ValueError, AttributeError):
        data = None
    if not isinstance(data, list):
        return {"models": [], "error": "The provider doesn't list its models at /models."}
    # Gemini's compatibility layer may name a model "models/<id>"; chat requests take the bare ID.
    ids = sorted(
        {str(m["id"]).removeprefix("models/") for m in data if isinstance(m, dict) and m.get("id")}
    )
    if not ids:
        return {"models": [], "error": "The provider listed no models."}
    return {"models": ids, "error": None}


async def _provider_models(
    payload: ProviderModelsRequest, providers_config_path: Path | None
) -> dict[str, Any]:
    """Each model the provider lists for this key, as `model_row` describes it."""
    name = payload.name.strip()
    target = _models_target(payload, providers_config_path)
    if isinstance(target, str):
        return {"models": [], "error": target}
    listed = await list_provider_models(*target)
    builtin = _builtin_provider(name) is not None
    lookup_url = "" if builtin else payload.base_url.strip()
    listed["models"] = [model_row(m, name, lookup_url) for m in listed["models"]]
    return listed


def _save_custom_provider(
    state: AppState,
    path: Path,
    raw: dict[str, Any],
    name: str,
    payload: ProviderUpdate,
    models: tuple[list[str], str],
) -> str | None:
    existing = raw["providers"].get(name) or {}
    options = _protocol_to_save(payload, existing)
    if isinstance(options, str):
        return options
    headers = _headers_to_save(payload.extra_headers, existing)
    if isinstance(headers, str):
        return headers
    keys = _custom_key(name, payload, existing)
    if isinstance(keys, str):
        return keys
    stored_key, api_key = keys

    # Stored on disk via store_secret (keyring ref when available, the
    # real value as a hardened-permission fallback otherwise) --
    # context_window_client.register_custom_provider below gets the
    # real value (api_key), never this.
    entry: dict[str, Any] = {
        "base_url": payload.base_url,
        "api_key": stored_key,
        "models": models[0],
        "default_model": models[1],
        **options,
    }
    if headers:
        # Plain values, not secrets: the form says a key doesn't belong here.
        entry["extra_headers"] = headers

    raw["providers"][name] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    write_state(path, raw, indent=2, private=True)
    try:
        _save_custom_selection(state.settings, path, f"{name}:{models[1]}")
    except EnvSaveError:
        return "Could not save the provider. Check the settings file and keychain."
    # Only context_window_client needs live registration -- the next
    # new session's own model resolves this provider by re-reading
    # providers.json fresh (see _get_session above), not through this
    # client at all.
    state.context_window_client.register_custom_provider(
        name, {"base_url": payload.base_url, "api_key": api_key}
    )
    return None


def _save_custom_selection(settings: Settings, path: Path, model: str) -> None:
    """Keep the first provider and its default in the same settings file startup reads."""
    if settings.providers_config_path is not None and settings.default_model:
        return
    with edit_env() as update:
        if settings.providers_config_path is None:
            update.changes["COSCRIBE_PROVIDERS_CONFIG_PATH"] = str(path)
        if not settings.default_model:
            update.changes["COSCRIBE_DEFAULT_MODEL"] = model
    settings.providers_config_path = path
    if not settings.default_model:
        settings.default_model = model


def _remove_builtin(key: str) -> None:
    try:
        with edit_env() as update:
            update.changes[key] = ""
    except EnvSaveError:
        raise HTTPException(503, "Could not remove the provider.") from None
    os.environ.pop(key, None)


def _add_builtin(
    builtin: dict[str, str],
    payload: ProviderUpdate,
    models: tuple[list[str], str],
    settings: Settings,
) -> dict[str, Any]:
    try:
        if _save_builtin(builtin, payload.api_key, models, settings):
            return {"restart_required": False, "rejected": {}}
        reason = "api_key cannot be blank"
    except EnvSaveError:
        reason = "Could not save the provider. Check the settings file and keychain."
    return {"restart_required": False, "rejected": {payload.name.strip(): reason}}


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    settings = state.settings
    _providers_info = state.providers_info
    context_window_client = state.context_window_client

    @router.get("/api/providers/catalog")
    async def get_providers_catalog() -> list[dict[str, Any]]:
        builtin_entries = [{**entry, "base_url": "", "builtin": True} for entry in BUILTIN_CATALOG]
        custom_entries = [
            {**entry, "default_model": "", "builtin": False} for entry in PROVIDER_CATALOG
        ]
        return [*builtin_entries, *custom_entries]

    @router.get("/api/providers")
    async def get_providers() -> dict[str, Any]:
        return _providers_info()

    async def get_provider_models(payload: ProviderModelsRequest) -> dict[str, Any]:
        """A POST although it changes nothing: the request carries an API key."""
        return await _provider_models(payload, settings.providers_config_path)

    # Registered by call so the dead-code check sees the handler used.
    router.post("/api/providers/models")(get_provider_models)

    async def run_provider_test(payload: ProviderTestRequest) -> ProviderTestResult:
        return await _test_provider(payload, settings)

    router.post("/api/providers/test")(run_provider_test)

    @router.post("/api/providers")
    async def add_provider(payload: ProviderUpdate) -> dict[str, Any]:
        name = payload.name.strip()
        if not name:
            return {"restart_required": False, "rejected": {"name": "cannot be blank"}}
        builtin = _builtin_provider(name)
        # Persist an absolute path so a later working directory cannot change the config file.
        path = settings.providers_config_path or Path("./providers.json").resolve()
        raw = _read_providers_raw(path)
        models = _models_to_save(builtin, payload, raw["providers"].get(name))
        if models is None:
            return {"restart_required": False, "rejected": {name: "models cannot be empty"}}

        if builtin is not None:
            return _add_builtin(builtin, payload, models, settings)

        problem = _save_custom_provider(state, path, raw, name, payload, models)
        return {"restart_required": False, "rejected": {name: problem} if problem else {}}

    @router.delete("/api/providers/{name}")
    async def remove_provider(name: str) -> dict[str, Any]:
        builtin = _builtin_provider(name)
        if builtin is not None:
            _remove_builtin(builtin["api_key_env"])
            return {"restart_required": False}
        if settings.providers_config_path is None or not settings.providers_config_path.is_file():
            return {"restart_required": False}
        raw = _read_providers_raw(settings.providers_config_path)
        removed = raw["providers"].pop(name, None)
        if removed is not None:
            delete_secret(removed.get("api_key"))
        write_state(settings.providers_config_path, raw, indent=2, private=True)
        context_window_client.deregister_custom_provider(name)
        return {"restart_required": False}

    return router
