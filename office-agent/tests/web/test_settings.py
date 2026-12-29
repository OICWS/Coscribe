# ruff: noqa: E402
"""Web tests: settings, providers, secrets, environment packages and permissions."""

import json
import os
import shutil
import socket
import stat
import sys
from pathlib import Path
from typing import Any

import httpx
import keyring.errors
import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from dotenv import dotenv_values
from langchain_core.messages import (
    AIMessage,
)
from langchain_core.messages.ai import UsageMetadata

from coscribe import state_files
from coscribe.conversation import session as conversation_session
from coscribe.runtime import prepare_env
from coscribe.runtime import secrets as secrets_module
from coscribe.runtime.secrets import service_name
from coscribe.web import app as web_app
from coscribe.web.routes.settings import providers as settings_provider_routes
from coscribe.web.routes.settings import proxy as settings_proxy_routes

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _install_fake_keyring,
    _receive_until,
    _settings,
)


def test_usage_event_includes_cache_stats_when_the_provider_reports_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real, user-reported gap: the token counter only ever showed a
    running total_tokens, with no way to tell whether prompt caching was
    actually reducing anything -- a long, tool-heavy conversation looks
    identical either way from that one number alone. langchain-core's
    standard `input_token_details.cache_read` field (populated for
    Anthropic's own explicit cache_control breakpoints, and, unprompted
    by any coscribe code, by langchain_openai for any OpenAI-compatible
    provider that reports its own `prompt_tokens_details.cached_tokens`
    -- GLM's documented "implicit caching" is exactly this shape) is now
    surfaced in the "usage" event as cache_read_tokens/input_tokens/
    cache_hit_rate. See test_usage_event_sent_when_the_model_reports_
    usage_metadata right above for the *absence* case (no
    input_token_details at all) -- this proves the *presence* case,
    including the exact hit-rate arithmetic."""
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="hi there!",
                usage_metadata=UsageMetadata(
                    input_tokens=1000,
                    output_tokens=50,
                    total_tokens=1050,
                    input_token_details={"cache_read": 800},
                ),
            )
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_usage_cache") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            messages = _receive_until(ws, "tasks_changed")

    usage_message = next(m for m in messages if m["type"] == "usage")
    assert usage_message == {
        "type": "usage",
        "total_tokens": 1050,
        "cache_read_tokens": 800,
        "input_tokens": 1000,
        "cache_hit_rate": 0.8,
    }


def test_switch_model_rejects_a_string_without_a_provider_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_switch2") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "switch_model", "model": "no-colon-here"})
            error = ws.receive_json()

    assert error["type"] == "error"
    assert "provider:model" in error["message"]


def test_switch_model_picks_up_a_provider_added_after_the_session_was_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real, live-reported bug: self._custom_providers used to only ever be
    loaded once, when a thread's ChatSessionLG was first created (see
    _get_session in web/app.py) -- adding a custom provider via the
    Providers tab while that thread was already open was invisible to it,
    so switch_model would raise resolve_chat_model's own "Unsupported
    provider" even though the provider genuinely was just configured.
    switch_model now reloads providers.json fresh on every switch instead
    of trusting that startup-time snapshot."""
    # chdir first -- add_provider's fallback path (no providers_config_path
    # configured yet) is a bare relative "./providers.json", resolved
    # against cwd (see test_post_provider_persists_an_absolute_path_not_a_
    # cwd_relative_one's own docstring for why this matters: skipping it
    # writes a real file into the repo root instead of tmp_path).
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    seen_custom_providers: list[dict[str, dict[str, str]] | None] = []

    def _fake_resolve(model: str, custom_providers: dict[str, dict[str, str]] | None = None) -> Any:
        seen_custom_providers.append(custom_providers)
        return fake_model

    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        # Must be set *after* entering _client_lg -- see the identical
        # gotcha noted on test_switch_model_rebuilds_the_graph above.
        monkeypatch.setattr(conversation_session, "resolve_chat_model", _fake_resolve)
        with client.websocket_connect("/ws/t_switch_new_provider") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history -- session object created here, no custom providers yet

            response = client.post(
                "/api/providers",
                json={
                    "name": "deepseek",
                    "base_url": "https://api.deepseek.com/v1",
                    "api_key": "sk-test",
                    "default_model": "m-1",
                },
            )
            assert response.status_code == 200

            ws.send_json({"type": "switch_model", "model": "deepseek:deepseek-flash"})
            switched_state = ws.receive_json()
            assert switched_state["type"] == "state"
            assert switched_state["model"] == "deepseek:deepseek-flash"

    assert seen_custom_providers[-1] is not None
    assert seen_custom_providers[-1].get("deepseek") == {
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "sk-test",
    }


# -- /api/config, /api/mcp/*, /api/providers/* -- see app.py's module
# docstring for the one behavioral difference from web/app.py's identical
# endpoints: a change here applies to the *next new* session, not every
# already-open one (runtime_lg's compiled graph can't be hot-mutated the
# way the old runtime's per-turn tool/model resolution can).


def test_get_config_masks_provider_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=sk-1234567890abcdef\n", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/config")

    assert response.status_code == 200
    body = response.json()
    assert body["GEMINI_API_KEY"]["set"] is True
    assert body["GEMINI_API_KEY"]["masked"] != "sk-1234567890abcdef"
    assert body["GEMINI_API_KEY"]["masked"].endswith("cdef")


def test_post_config_updates_env_and_rejects_bad_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # This endpoint sets os.environ["GEMINI_API_KEY"] directly (mirroring
    # web/app.py's identical update_config) -- monkeypatch can't auto-clean
    # that up for later tests since it wasn't the one that set it. Not
    # order-*dependent* the way the MCP-config-path test is (this always
    # runs unconditionally, no "only if unset" branch to skip), but
    # asserting the exact value written is only meaningful starting from a
    # known-clean slate.
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/config",
            json={
                "updates": {
                    "GEMINI_API_KEY": "sk-newkey",
                    "COSCRIBE_DEFAULT_MODEL": "no-colon-here",
                }
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["rejected"] == {
        "COSCRIBE_DEFAULT_MODEL": ('must be a "provider:model" string, e.g. "anthropic:sonnet"')
    }
    # A machine with a working keychain stores a reference, not the value.
    stored = dotenv_values(tmp_path / ".env")["GEMINI_API_KEY"]
    assert stored and stored.startswith("__coscribe_keyring__:builtin-provider:GEMINI_API_KEY:")
    assert secrets_module.env_resolve_secret_for_display(stored) == "sk-newkey"
    assert os.environ["GEMINI_API_KEY"] == "sk-newkey"


def test_profile_settings_round_trip_through_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        update = {"COSCRIBE_USER_NAME": "Allen", "COSCRIBE_USER_ROLE": "Student"}
        saved = client.post("/api/config", json={"updates": update})
        body = client.get("/api/config").json()

    assert saved.json() == {"restart_required": False, "rejected": {}}
    assert (body["COSCRIBE_USER_NAME"], body["COSCRIBE_USER_ROLE"]) == ("Allen", "Student")
    assert dotenv_values(tmp_path / ".env")["COSCRIBE_USER_NAME"] == "Allen"


def test_ui_language_round_trips_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    key = "COSCRIBE_UI_LANGUAGE"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get("/api/config").json()[key] is None
        for language in ("zh-CN", "en"):
            saved = client.post("/api/config", json={"updates": {key: language}})
            assert saved.json() == {"restart_required": False, "rejected": {}}
            assert client.get("/api/config").json()[key] == language
            assert dotenv_values(tmp_path / ".env")[key] == language

        invalid = client.post("/api/config", json={"updates": {key: "system"}})
        assert invalid.json() == {
            "restart_required": False,
            "rejected": {key: "must be one of en, zh-CN"},
        }
        assert client.get("/api/config").json()[key] == "en"


def test_get_config_includes_background_on_close_desktop_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """COSCRIBE_BACKGROUND_ON_CLOSE is Rust-consumed (office-agent-desktop's
    lib.rs reads the same .env file directly, see DESKTOP_ENV_VARS's own
    comment) -- this Python process never branches on it, but /api/config
    still has to surface it for the Settings panel's toggle to read/write,
    same as every other desktop-facing value that lives in this file."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("COSCRIBE_BACKGROUND_ON_CLOSE=false\n", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/config")

    assert response.status_code == 200
    assert response.json()["COSCRIBE_BACKGROUND_ON_CLOSE"] == "false"


def test_post_config_can_set_background_on_close_without_requiring_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unlike every COSCRIBE_ENV_VARS entry, this one must NOT mark
    restart_required -- the Rust shell re-reads .env live at the next
    window close, no coscribe-web restart needed (see DESKTOP_ENV_VARS's
    own comment for why it's a separate list from COSCRIBE_ENV_VARS)."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/config", json={"updates": {"COSCRIBE_BACKGROUND_ON_CLOSE": "false"}}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["rejected"] == {}
    assert body["restart_required"] is False
    assert dotenv_values(tmp_path / ".env")["COSCRIBE_BACKGROUND_ON_CLOSE"] == "false"


def test_post_config_saves_the_desktop_session_settings_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    updates = {
        "COSCRIBE_FLASH_ON_ATTENTION": "false",
        "COSCRIBE_KEEP_AWAKE": "false",
        "COSCRIBE_KEEP_AWAKE_ON_BATTERY": "false",
    }
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post("/api/config", json={"updates": updates})
        shown = client.get("/api/config").json()

    assert response.json() == {"restart_required": False, "rejected": {}}
    assert {key: shown[key] for key in updates} == updates


def test_get_and_post_memory_round_trip_the_global_instructions_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GET/POST /api/memory back the Settings panel's Global Instructions
    editor (GeneralTab.tsx's GlobalInstructionsSection) -- a direct
    read/overwrite of MEMORY.md's content, the only way it is written."""
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        empty = client.get("/api/memory")
        assert empty.status_code == 200
        assert empty.json() == {"content": ""}

        posted = client.post("/api/memory", json={"content": "- prefers concise replies"})
        assert posted.status_code == 200
        assert posted.json() == {"status": "ok"}

        refreshed = client.get("/api/memory")
        assert refreshed.json() == {"content": "- prefers concise replies"}

    assert (tmp_path / "MEMORY.md").read_text(encoding="utf-8") == "- prefers concise replies"


def test_post_and_delete_provider_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/providers",
            json={
                "name": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-deepseek",
                "default_model": "m-1",
            },
        )
        assert response.status_code == 200
        assert response.json() == {"restart_required": False, "rejected": {}}

        providers = client.get("/api/providers").json()
        assert providers["deepseek"]["base_url"] == "https://api.deepseek.com/v1"
        assert providers["deepseek"]["masked_key"].endswith("eek")

        response = client.delete("/api/providers/deepseek")
        assert response.status_code == 200

        providers = client.get("/api/providers").json()
        assert "deepseek" not in providers


def test_post_provider_with_a_blank_key_keeps_the_saved_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Changing only a provider's default model must not need its key typed again."""
    _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        client.post(
            "/api/providers",
            json={
                "name": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-ds",
                "default_model": "m-1",
            },
        )
        client.post(
            "/api/providers", json={"name": "gemini", "api_key": "g-key", "default_model": "m-1"}
        )

        kept_custom = client.post(
            "/api/providers",
            json={
                "name": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "",
                "default_model": "deepseek-chat",
            },
        )
        kept_builtin = client.post(
            "/api/providers",
            json={"name": "gemini", "api_key": " ", "default_model": "gemini-2.5-pro"},
        )
        assert kept_custom.json() == {"restart_required": False, "rejected": {}}
        assert kept_builtin.json() == {"restart_required": False, "rejected": {}}

        providers = client.get("/api/providers").json()
        assert providers["deepseek"]["default_model"] == "deepseek-chat"
        assert providers["deepseek"]["masked_key"].endswith("-ds")
        assert providers["gemini"]["default_model"] == "gemini-2.5-pro"
        assert providers["gemini"]["masked_key"].endswith("key")

    assert os.environ["GEMINI_API_KEY"] == "g-key"


def test_post_provider_with_a_blank_key_is_rejected_for_a_new_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        custom = client.post(
            "/api/providers",
            json={
                "name": "glm",
                "base_url": "https://open.bigmodel.cn/api/paas/v4",
                "api_key": "",
                "default_model": "m-1",
            },
        )
        builtin = client.post(
            "/api/providers", json={"name": "gemini", "api_key": "", "default_model": "m-1"}
        )
        assert custom.json()["rejected"] == {"glm": "api_key cannot be blank"}
        assert builtin.json()["rejected"] == {"gemini": "api_key cannot be blank"}
        assert "glm" not in client.get("/api/providers").json()
    assert not (tmp_path / "providers.json").exists()


def test_a_provider_saves_its_models_and_keeps_them_when_none_are_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model picker offers a provider's models and nothing else."""
    _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    deepseek = {"name": "deepseek", "base_url": "https://api.deepseek.com/v1", "api_key": "sk-ds"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        custom = client.post("/api/providers", json=deepseek)
        builtin = client.post("/api/providers", json={"name": "openai", "api_key": "sk-oa"})
        assert custom.json()["rejected"] == {"deepseek": "models cannot be empty"}
        assert builtin.json()["rejected"] == {"openai": "models cannot be empty"}
        assert client.get("/api/providers").json() == {}

        client.post(
            "/api/providers",
            json={**deepseek, "models": ["deepseek-flash", "my-tuned"], "default_model": ""},
        )
        client.post(
            "/api/providers",
            json={"name": "openai", "api_key": "sk-oa", "models": ["gpt-5.5", "o-x"]},
        )
        kept = client.post("/api/providers", json={**deepseek, "api_key": ""})
        assert kept.json()["rejected"] == {}
        providers = client.get("/api/providers").json()

    assert providers["deepseek"]["default_model"] == "deepseek-flash"
    assert providers["deepseek"]["title"] == "DeepSeek"
    flash, tuned = providers["deepseek"]["models"]
    assert flash["id"] == "deepseek-flash" and flash["known"] and flash["kind"] == "chat"
    assert tuned == {
        "id": "my-tuned",
        "name": "my-tuned",
        "inputs": [],
        "outputs": [],
        "effort_levels": [],
        "context": None,
        "tools": False,
        "kind": "chat",
        "known": False,
        "web_search": True,
    }
    assert not any(m["web_search"] for m in providers["openai"]["models"])
    assert [m["id"] for m in providers["openai"]["models"]] == ["gpt-5.5", "o-x"]
    assert providers["openai"]["default_model"] == "gpt-5.5"
    assert dotenv_values(tmp_path / ".env")["COSCRIBE_OPENAI_MODELS"] == "gpt-5.5,o-x"


def _models_transport(seen: list[httpx.Request], response: httpx.Response) -> Any:
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return response

    return lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs)


def test_provider_models_lists_ids_with_the_saved_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    seen: list[httpx.Request] = []
    listed = httpx.Response(
        200, json={"object": "list", "data": [{"id": "b-model"}, {"id": "a-model"}, {}]}
    )
    monkeypatch.setattr(
        settings_provider_routes.httpx, "AsyncClient", _models_transport(seen, listed)
    )
    deepseek = {"name": "deepseek", "base_url": "https://api.deepseek.com/v1/"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        unsaved = client.post("/api/providers/models", json=deepseek).json()
        client.post(
            "/api/providers", json={**deepseek, "api_key": "sk-ds", "default_model": "a-model"}
        )
        saved = client.post("/api/providers/models", json=deepseek).json()

    assert unsaved == {"models": [], "error": "Enter the API key first."}
    assert [row["id"] for row in saved["models"]] == ["a-model", "b-model"]
    assert saved["error"] is None and not saved["models"][0]["known"]
    assert str(seen[0].url) == "https://api.deepseek.com/v1/models"
    assert seen[0].headers["authorization"] == "Bearer sk-ds"


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(401, json={}), "The provider refused the API key."),
        (httpx.Response(404, text="nope"), "The provider answered 404 at /models."),
        (httpx.Response(200, json={"data": []}), "The provider listed no models."),
        (httpx.Response(200, text="<html>"), "The provider doesn't list its models at /models."),
    ],
)
async def test_provider_models_says_why_nothing_was_listed(
    monkeypatch: pytest.MonkeyPatch, response: httpx.Response, error: str
) -> None:
    monkeypatch.setattr(
        settings_provider_routes.httpx, "AsyncClient", _models_transport([], response)
    )
    result = await settings_provider_routes.list_provider_models("https://x.test/v1/models", {})
    assert result == {"models": [], "error": error}


@pytest.mark.parametrize(
    ("name", "url", "header", "value"),
    [
        ("anthropic", "https://api.anthropic.com/v1/models?limit=1000", "x-api-key", "k-1"),
        (
            "gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai/models",
            "authorization",
            "Bearer k-1",
        ),
    ],
)
def test_a_builtin_lists_the_models_its_own_api_offers_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, url: str, header: str, value: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(f"{name.upper()}_API_KEY", raising=False)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    seen: list[httpx.Request] = []
    listed = httpx.Response(200, json={"data": [{"id": "models/x-1"}, {"id": "claude-opus-5-5"}]})
    monkeypatch.setattr(
        settings_provider_routes.httpx, "AsyncClient", _models_transport(seen, listed)
    )
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        keyless = client.post("/api/providers/models", json={"name": name}).json()
        result = client.post("/api/providers/models", json={"name": name, "api_key": "k-1"}).json()

    assert keyless == {"models": [], "error": "Enter the API key first."}
    assert [row["id"] for row in result["models"]] == ["claude-opus-5-5", "x-1"]
    assert str(seen[0].url) == url
    assert seen[0].headers[header] == value


def test_get_providers_falls_back_to_the_global_default_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real bug, live-reported: a fresh install's COSCRIBE_GEMINI_DEFAULT_
    MODEL was never written by the first-run setup of the time, so
    get_providers used to report an empty default_model for gemini even
    though it's the app's own active default provider -- ModelPicker.tsx
    filters out any entry with a blank default_model, so gemini would
    silently vanish from the switcher's dropdown the moment the user
    switched to a second, properly-configured provider and tried to
    switch back. Fixed by falling back to COSCRIBE_DEFAULT_MODEL's own
    model portion when the per-provider var is unset but that global
    default names this same provider."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "GEMINI_API_KEY='test-gemini-key'\nCOSCRIBE_DEFAULT_MODEL='gemini:gemini-flash-latest'\n",
        encoding="utf-8",
    )
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        providers = client.get("/api/providers").json()
        assert providers["gemini"]["default_model"] == "gemini-flash-latest"


def test_get_providers_prefers_the_per_provider_default_model_when_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "GEMINI_API_KEY='test-gemini-key'\n"
        "COSCRIBE_DEFAULT_MODEL='anthropic:claude-opus-5'\n"
        "COSCRIBE_GEMINI_DEFAULT_MODEL='gemini-2.5-pro'\n"
        "ANTHROPIC_API_KEY='sk-ant-test'\n",
        encoding="utf-8",
    )
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        providers = client.get("/api/providers").json()
        assert providers["gemini"]["default_model"] == "gemini-2.5-pro"


@pytest.mark.parametrize("source", ["app-data", "project"])
def test_builtin_provider_display_and_model_list_after_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    monkeypatch.chdir(tmp_path)
    vault = _install_fake_keyring(monkeypatch)
    fallback = tmp_path / "app-data" / ".env"
    fallback.parent.mkdir()
    fallback.write_text("COSCRIBE_DEFAULT_MODEL=gemini:other\n", encoding="utf-8")
    project = tmp_path / ".env"
    if source == "project":
        project.touch()
    selected = project if source == "project" else fallback
    key = "GEMINI_API_KEY"
    monkeypatch.delenv(key, raising=False)
    value = "fixture-only"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        saved = client.post(
            "/api/providers",
            json={"name": "gemini", "api_key": value, "default_model": "chosen"},
        )
        assert not saved.json()["rejected"] and value not in saved.text

    marker = dotenv_values(selected)[key]
    assert marker and marker.startswith(secrets_module.ENV_KEYRING_PREFIX)
    for path in {fallback, selected}:
        assert value not in path.read_text(encoding="utf-8")
    before = dict(vault.store)
    monkeypatch.delenv(key)
    monkeypatch.delenv("COSCRIBE_GEMINI_DEFAULT_MODEL", raising=False)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert os.environ[key] == value
        config = client.get("/api/config")
        assert config.json()[key]["set"] and value not in config.text
        response = client.get("/api/providers")
        assert response.is_success and value not in response.text
        providers = response.json()
        models = web_app._configured_models(_settings(tmp_path))
        assert (list(providers), models) == (["gemini"], ["gemini:chosen"])
        assert providers["gemini"]["default_model"] == "chosen"
        assert providers["gemini"]["masked_key"] == "********only"
        assert [row["id"] for row in providers["gemini"]["models"]] == ["chosen"]
    assert project.exists() == (source == "project")
    assert vault.store == before


def test_post_provider_persists_an_absolute_path_not_a_cwd_relative_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real bug, not hypothetical: add_provider's fallback path used to be
    a bare relative Path("./providers.json"), persisted verbatim into both
    settings.providers_config_path and .env. That's fine for the rest of
    *this* process's life only as long as cwd never changes again -- which
    it does, routinely, between test functions and (for a real deployment)
    between process restarts from a different working directory. Confirmed
    live: a real .env left over from an earlier manual run, holding that
    relative value, made an unrelated batch of tests fail with
    FileNotFoundError purely because they didn't all chdir the same way as
    the test that wrote it. Asserting the persisted value is absolute is
    what actually pins the fix -- a relative-but-different-looking string
    would pass a weaker "is not exactly 'providers.json'" check."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/providers",
            json={
                "name": "glm",
                "base_url": "https://open.bigmodel.cn/api/paas/v4",
                "api_key": "sk-glm",
                "default_model": "m-1",
            },
        )
        assert response.status_code == 200

    persisted = dotenv_values(tmp_path / ".env")["COSCRIBE_PROVIDERS_CONFIG_PATH"]
    assert persisted is not None
    assert Path(persisted).is_absolute()
    assert Path(persisted) == tmp_path / "providers.json"


def test_post_provider_stores_via_keyring_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_keyring = _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        client.post(
            "/api/providers",
            json={
                "name": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-deepseek-real",
                "default_model": "m-1",
            },
        )

        raw = json.loads((tmp_path / "providers.json").read_text(encoding="utf-8"))
        assert raw["providers"]["deepseek"]["api_key"] == {
            "keyring_ref": "custom-provider:deepseek"
        }
        assert (
            fake_keyring.store[(service_name(), "custom-provider:deepseek")] == "sk-deepseek-real"
        )

        # Masking still works correctly -- resolved via the keyring before
        # _mask ever sees it.
        providers = client.get("/api/providers").json()
        assert providers["deepseek"]["masked_key"].endswith("eal")

        client.delete("/api/providers/deepseek")

    assert (service_name(), "custom-provider:deepseek") not in fake_keyring.store


def test_post_provider_builtin_key_stored_via_keyring_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_keyring = _install_fake_keyring(monkeypatch)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        client.post(
            "/api/providers",
            json={
                "name": "gemini",
                "base_url": "",
                "api_key": "sk-gemini-real",
                "default_model": "m-1",
            },
        )

        env_value = dotenv_values(tmp_path / ".env")["GEMINI_API_KEY"]
        assert env_value is not None
        assert env_value.startswith(secrets_module.ENV_KEYRING_PREFIX)
        assert "sk-gemini-real" not in env_value
        # The live process still gets the real value immediately, not the
        # sentinel -- no restart needed to use the key just entered.
        assert os.environ["GEMINI_API_KEY"] == "sk-gemini-real"

        providers = client.get("/api/providers").json()
        assert providers["gemini"]["masked_key"].endswith("eal")

    ref = env_value.removeprefix(secrets_module.ENV_KEYRING_PREFIX)
    assert ref.startswith("builtin-provider:GEMINI_API_KEY:")
    assert fake_keyring.store[(service_name(), ref)] == "sk-gemini-real"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
def test_provider_files_get_owner_only_permissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    os.chmod(tmp_path / ".env", 0o644)
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        client.post(
            "/api/providers",
            json={
                "name": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-deepseek",
                "default_model": "m-1",
            },
        )
        client.post(
            "/api/providers",
            json={"name": "gemini", "base_url": "", "api_key": "sk-gemini", "default_model": "m-1"},
        )

    assert stat.S_IMODE((tmp_path / "providers.json").stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600


def _network_reachable() -> bool:
    """The script-env package endpoints need pypi.org for their first real
    call (creating the venv seeds baseline packages) -- skip cleanly
    offline, same reasoning as test_script_env.py's identical helper."""
    try:
        socket.create_connection(("pypi.org", 443), timeout=5).close()
        return True
    except OSError:
        return False


@pytest.mark.skipif(not _network_reachable(), reason="pypi.org not reachable from this environment")
def test_script_env_package_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        # First call creates the venv and seeds baseline packages.
        baseline = client.get("/api/script-env/packages").json()
        baseline_names = {pkg["name"].lower() for pkg in baseline}
        assert "openpyxl" in baseline_names

        response = client.post("/api/script-env/packages", json={"package": "six"})
        assert response.status_code == 200
        assert response.json() == {"success": True, "error": None}

        packages = client.get("/api/script-env/packages").json()
        assert "six" in {pkg["name"].lower() for pkg in packages}

        response = client.delete("/api/script-env/packages/six")
        assert response.status_code == 200
        assert response.json()["success"] is True

        packages = client.get("/api/script-env/packages").json()
        assert "six" not in {pkg["name"].lower() for pkg in packages}


def test_post_script_env_package_rejects_blank_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post("/api/script-env/packages", json={"package": "  "})

    assert response.status_code == 200
    assert response.json()["success"] is False


def test_get_script_env_interpreter_starts_unconfigured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/script-env/interpreter")

    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is None
    # python and python3 are often one file; the list names it once.
    found = [os.path.realpath(python["path"]) for python in body["found"]]
    assert os.path.realpath(sys.executable) in found
    assert body["own_python"]["downloaded"] is False


def test_set_script_env_interpreter_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post("/api/script-env/interpreter", json={"path": sys.executable})
        assert response.status_code == 200
        assert response.json() == {"success": True, "error": None}

        info = client.get("/api/script-env/interpreter").json()
        assert info["configured"] == sys.executable

        cleared = client.post("/api/script-env/interpreter", json={"path": ""})
        assert cleared.json() == {"success": True, "error": None}

        info_after_clear = client.get("/api/script-env/interpreter").json()
        assert info_after_clear["configured"] is None


def test_set_script_env_interpreter_rejects_a_bad_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/script-env/interpreter", json={"path": str(tmp_path / "not-a-real-interpreter")}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]


def _node_npm_available_and_reachable() -> bool:
    """Mirrors _network_reachable above, plus node/npm actually being
    installed -- unlike Python (coscribe's own runtime, always present),
    Node is a genuinely optional system dependency (see tools/exec/node_env.py)
    that may not exist in every CI environment."""
    if shutil.which("node") is None or shutil.which("npm") is None:
        return False
    try:
        socket.create_connection(("registry.npmjs.org", 443), timeout=5).close()
        return True
    except OSError:
        return False


@pytest.mark.skipif(
    not _node_npm_available_and_reachable(),
    reason="node/npm not installed, or registry.npmjs.org not reachable from this environment",
)
def test_node_env_package_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        # First call creates node-env and seeds pptxgenjs.
        baseline = client.get("/api/node-env/packages").json()
        baseline_names = {pkg["name"].lower() for pkg in baseline}
        assert "pptxgenjs" in baseline_names

        response = client.post("/api/node-env/packages", json={"package": "left-pad"})
        assert response.status_code == 200
        assert response.json() == {"success": True, "error": None}

        packages = client.get("/api/node-env/packages").json()
        assert "left-pad" in {pkg["name"].lower() for pkg in packages}

        response = client.delete("/api/node-env/packages/left-pad")
        assert response.status_code == 200
        assert response.json()["success"] is True

        packages = client.get("/api/node-env/packages").json()
        assert "left-pad" not in {pkg["name"].lower() for pkg in packages}


def test_post_node_env_package_rejects_blank_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post("/api/node-env/packages", json={"package": "  "})

    assert response.status_code == 200
    assert response.json()["success"] is False


def test_a_new_default_model_applies_to_the_next_session_without_a_restart_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/config",
            json={"updates": {"COSCRIBE_DEFAULT_MODEL": "deepseek:deepseek-pro",
                              "COSCRIBE_MAX_TURNS": "7"}},
        )  # fmt: skip
        with client.websocket_connect("/ws/t_after_default") as ws:
            state = ws.receive_json()

    assert response.json()["restart_required"] is False
    assert state["model"] == "deepseek:deepseek-pro"
    assert dotenv_values(tmp_path / ".env")["COSCRIBE_MAX_TURNS"] == "7"


def test_the_code_settings_are_checked_and_apply_live_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        bad = client.post(
            "/api/config",
            json={
                "updates": {
                    "COSCRIBE_CODE_MODEL": "deepseek-flash",
                    "COSCRIBE_CODE_MODULE_ENABLED": "yes",
                }
            },
        )
        good = client.post(
            "/api/config",
            json={
                "updates": {
                    "COSCRIBE_CODE_MODEL": "deepseek:deepseek-flash",
                    "COSCRIBE_CODE_MODULE_ENABLED": "true",
                }
            },
        )
        chosen = client.get("/api/code").json()
        client.post("/api/config", json={"updates": {"COSCRIBE_CODE_MODEL": ""}})
        default = client.get("/api/code").json()

    assert set(bad.json()["rejected"]) == {
        "COSCRIBE_CODE_MODEL",
        "COSCRIBE_CODE_MODULE_ENABLED",
    }
    assert good.json() == {"restart_required": False, "rejected": {}}
    assert chosen["model"] == "deepseek:deepseek-flash"
    assert "deepseek" in chosen["model_problem"]
    assert (chosen["installed"], chosen["preparing"]) == (False, False)
    assert default["model"] == "fake:model"


def test_code_permissions_are_stored_and_checked_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        initial = client.get("/api/code/permissions").json()
        saved = client.put("/api/code/permissions", json={"run_code_command": "allow"})
        after = client.get("/api/code/permissions").json()
        unknown = client.put("/api/code/permissions", json={"delete_everything": "allow"})
        bad = client.put("/api/code/permissions", json={"apply_code_change": "sometimes"})

    assert initial == {"run_code_command": "ask", "apply_code_change": "ask"}
    assert saved.json() == after == {"run_code_command": "allow", "apply_code_change": "ask"}
    assert unknown.status_code == bad.status_code == 422


def test_secrets_api_never_returns_a_value_and_refuses_without_a_keychain_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    kept: dict[str, str] = {}

    class _Keychain:
        errors = keyring.errors

        def set_password(self, service: str, ref: str, value: str) -> None:
            kept[ref] = value

        def get_password(self, service: str, ref: str) -> str | None:
            return kept.get(ref)

        def delete_password(self, service: str, ref: str) -> None:
            kept.pop(ref, None)

    monkeypatch.setattr(secrets_module, "keyring", _Keychain())
    usable = {"yes": True}
    monkeypatch.setattr(secrets_module, "keychain_backend_usable", lambda: usable["yes"])
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        created = client.put(
            "/api/secrets/STRIPE_KEY", json={"value": "sk-live-1", "hosts": ["api.stripe.com"]}
        )
        listed = client.get("/api/secrets")
        no_hosts = client.put("/api/secrets/OTHER", json={"value": "value-ok-1", "hosts": []})
        usable["yes"] = False
        no_keychain = client.put(
            "/api/secrets/OTHER", json={"value": "value-ok-1", "hosts": ["a.com"]}
        )
        listed_without = client.get("/api/secrets")
        usable["yes"] = True

        attached = client.post(
            "/api/environments",
            json={"name": "Billing", "variables": {"MODE": "fast"}, "secrets": ["STRIPE_KEY"]},
        )
        unknown = client.post("/api/environments", json={"name": "X", "secrets": ["NOPE"]})
        deleted = client.delete("/api/secrets/STRIPE_KEY")
        [after_delete] = [
            e
            for e in client.get("/api/environments").json()["environments"]
            if e["name"] == "Billing"
        ]
        missing = client.delete("/api/secrets/STRIPE_KEY")

    assert created.status_code == 200
    assert created.json()["hosts"] == ["api.stripe.com"]
    assert "sk-live-1" not in created.text
    assert kept == {}  # removed again by the delete below
    assert listed.json()["keychain"] is True
    assert [s["name"] for s in listed.json()["secrets"]] == ["STRIPE_KEY"]
    assert "sk-live-1" not in listed.text
    assert no_hosts.status_code == 422 and "host" in no_hosts.json()["error"]
    assert no_keychain.status_code == 503
    assert no_keychain.json()["code"] == "keychain_unavailable"
    assert listed_without.json()["keychain"] is False
    assert attached.json()["secrets"] == ["STRIPE_KEY"]
    assert unknown.status_code == 422 and "NOPE" in unknown.json()["error"]
    assert deleted.json() == {"deleted": "STRIPE_KEY"}
    assert after_delete["variables"] == {"MODE": "fast"} and after_delete["secrets"] == []
    assert missing.status_code == 404


def test_a_login_is_saved_with_its_user_name_and_never_shows_its_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    kept: dict[str, str] = {}

    class _Keychain:
        errors = keyring.errors

        def set_password(self, service: str, ref: str, value: str) -> None:
            kept[ref] = value

        def get_password(self, service: str, ref: str) -> str | None:
            return kept.get(ref)

        def delete_password(self, service: str, ref: str) -> None:
            kept.pop(ref, None)

    monkeypatch.setattr(secrets_module, "keyring", _Keychain())
    monkeypatch.setattr(secrets_module, "keychain_backend_usable", lambda: True)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        saved = client.put(
            "/api/secrets/OA_LOGIN",
            json={"value": "pass-word-1", "hosts": ["oa.example.com"], "username": "collins"},
        )
        listed = client.get("/api/secrets")
        given = client.post("/api/threads/t1/secret", json={"name": "OA_LOGIN"})
        again = client.post("/api/threads/t1/secret", json={"name": "OA_LOGIN"})
        unknown = client.post("/api/threads/t1/secret", json={"name": "NOPE"})
        [default] = client.get("/api/environments").json()["environments"]

    assert given.json() == again.json() == {"secret": "OA_LOGIN", "environment": "default"}
    assert unknown.status_code == 404
    assert default["secrets"] == ["OA_LOGIN"]
    assert saved.json()["username"] == "collins"
    assert listed.json()["secrets"][0]["username"] == "collins"
    assert "pass-word-1" not in saved.text + listed.text
    assert kept == {"secret:OA_LOGIN": "pass-word-1"}


def test_coscribe_s_own_python_downloads_only_when_asked_and_is_then_chosen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.web.routes.settings import environments

    asked: list[Path] = []

    def download(state_dir: Path) -> Path:
        asked.append(state_dir)
        return Path(sys.executable)

    monkeypatch.setattr(environments, "ensure_own_python", download)
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        client.get("/api/script-env/interpreter")
        assert asked == []
        result = client.post("/api/script-env/own-python").json()
        configured = client.get("/api/script-env/interpreter").json()["configured"]

    assert result == {"success": True, "error": None, "path": sys.executable}
    assert configured == sys.executable


def test_a_failed_own_python_download_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.web.routes.settings import environments

    def offline(state_dir: Path) -> Path:
        raise RuntimeError("Could not download Python from x: offline")

    monkeypatch.setattr(environments, "ensure_own_python", offline)
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        result = client.post("/api/script-env/own-python").json()
        configured = client.get("/api/script-env/interpreter").json()["configured"]

    assert result == {"success": False, "error": "Could not download Python from x: offline"}
    assert configured is None


def test_the_proxy_setting_starts_as_system(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        body = client.get("/api/settings/proxy").json()

    assert body["mode"] == "system"
    assert body["bypass"] == "localhost, 127.0.0.1"
    assert body["password_set"] is False


def test_a_manual_proxy_keeps_its_password_in_the_keychain_and_never_sends_it_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_keyring = _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    manual = {
        "mode": "manual",
        "address": "proxy.corp:8080",
        "bypass": "localhost, .corp",
        "username": "alice",
        "password": "hunter2",
    }
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        saved = client.put("/api/settings/proxy", json=manual).json()
        fetched = client.get("/api/settings/proxy").text
        config = client.get("/api/config").text
        # No password sent: the saved one stays.
        client.put("/api/settings/proxy", json={**manual, "password": None})
        kept = dict(fake_keyring.store)

    env = dotenv_values(tmp_path / ".env")
    assert saved["restart_required"] is True and saved["password_set"] is True
    assert saved["address"] == "http://proxy.corp:8080" and saved["username"] == "alice"
    assert "hunter2" not in fetched and "hunter2" not in config
    assert "hunter2" not in (tmp_path / ".env").read_text(encoding="utf-8")
    marker = env["HTTPS_PROXY"]
    assert marker and marker.startswith("__coscribe_keyring__:setting:proxy:")
    assert marker == env["http_proxy"] == env["https_proxy"] == env["HTTP_PROXY"]
    assert env["NO_PROXY"] == "localhost,.corp,127.0.0.1,::1" and env["ALL_PROXY"] == ""
    ref = marker.removeprefix(secrets_module.ENV_KEYRING_PREFIX)
    assert kept == {(service_name(), ref): "http://alice:hunter2@proxy.corp:8080"}

    # What the next start makes of it.
    # The app-data folder stays set, as it does for the server: it picks the keychain service.
    app_data = {"COSCRIBE_APP_DATA_DIR": os.environ["COSCRIBE_APP_DATA_DIR"]}
    monkeypatch.setattr(os, "environ", {**app_data, **{k: v or "" for k, v in env.items()}})
    secrets_module.resolve_env_keyring_refs()
    assert os.environ["HTTPS_PROXY"] == "http://alice:hunter2@proxy.corp:8080"


def test_proxy_bypass_edit_preserves_interpolation_and_saved_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    vault = _install_fake_keyring(monkeypatch)
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    manual = {"mode": "manual", "address": "http://proxy.example:8080", "username": "alice"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.put("/api/settings/proxy", json={**manual, "password": "saved"}).is_success
        original = dict(vault.store)
        marker = dotenv_values(path)["HTTPS_PROXY"]
        bindings = (
            "CORP_MODE=manual\n"
            "CORP_USER=alice\n"
            "COSCRIBE_PROXY_MODE=${CORP_MODE}\n"
            "COSCRIBE_PROXY_ADDRESS=http://${CORP_HOST}:8080\n"
            "COSCRIBE_PROXY_USERNAME=${CORP_USER} # managed\n"
            "CORP_USER=bob\n"
            f"HTTPS_PROXY={marker}\n"
            "HTTP_PROXY=${HTTPS_PROXY}\n"
            "https_proxy=${HTTPS_PROXY}\n"
            "http_proxy=${HTTPS_PROXY}\n"
        )
        monkeypatch.setenv("CORP_HOST", "proxy.example")
        path.write_text(bindings + "COSCRIBE_PROXY_BYPASS=.old\n", encoding="utf-8")
        current = client.get("/api/settings/proxy").json()
        assert current["password_set"] and {key: current[key] for key in manual} == manual
        updated = client.put("/api/settings/proxy", json={**manual, "bypass": ".corp"}).json()
        assert updated["password_set"] and updated["bypass"] == ".corp"
        assert path.read_text(encoding="utf-8").startswith(bindings)
        assert vault.store == original
        prepare_env()
        assert os.environ["HTTPS_PROXY"] == "http://alice:saved@proxy.example:8080"
        assert ".corp" in os.environ["NO_PROXY"].split(",")


def test_a_saved_password_is_not_sent_to_a_different_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mistyped host must not be handed the person's company credential."""
    _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    tried: list[str | None] = []

    def fake_try(proxy: str | None, target: str) -> dict[str, Any]:
        tried.append(proxy)
        return {"ok": True, "target": "x", "status": 200, "error": None}

    monkeypatch.setattr(settings_proxy_routes, "try_connection", fake_try)
    manual = {"mode": "manual", "address": "proxy.corp:8080", "username": "alice"}
    elsewhere = {**manual, "address": "elsewhere.example:3128"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        client.put("/api/settings/proxy", json={**manual, "password": "s3cret"})
        client.post("/api/settings/proxy/test", json=manual)
        client.post("/api/settings/proxy/test", json=elsewhere)
        moved = client.put("/api/settings/proxy", json=elsewhere).json()

    assert tried == ["http://alice:s3cret@proxy.corp:8080", "http://alice@elsewhere.example:3128"]
    assert moved["password_set"] is False
    assert "s3cret" not in str(dotenv_values(tmp_path / ".env"))


def test_switching_back_to_system_removes_what_manual_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_keyring = _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("COSCRIBE_DEFAULT_MODEL=fake:model\n", encoding="utf-8")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        client.put(
            "/api/settings/proxy",
            json={"mode": "manual", "address": "proxy:8080", "username": "a", "password": "b"},
        )
        previous = dict(fake_keyring.store)
        assert len(previous) == 1
        client.put("/api/settings/proxy", json={"mode": "system"})

    env = dotenv_values(tmp_path / ".env")
    assert env["COSCRIBE_PROXY_MODE"] == "system"
    assert not any(name.upper().endswith("_PROXY") for name in env)
    assert env["COSCRIBE_DEFAULT_MODEL"] == "fake:model"
    assert fake_keyring.store == previous


def test_no_proxy_overrides_the_proxy_variables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("HTTPS_PROXY=http://old:3128\n", encoding="utf-8")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        client.put("/api/settings/proxy", json={"mode": "none"})

    env = dotenv_values(tmp_path / ".env")
    assert env["HTTPS_PROXY"] == env["https_proxy"] == ""
    assert env["NO_PROXY"] == env["no_proxy"] == "*"


def test_a_proxy_address_that_cannot_work_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.put(
            "/api/settings/proxy", json={"mode": "manual", "address": "socks5://proxy:1080"}
        )

    assert response.status_code == 422
    assert "Only HTTP proxies" in response.json()["error"]
    assert "COSCRIBE_PROXY_MODE" not in dotenv_values(tmp_path / ".env")


def test_test_connection_tries_the_unsaved_setting_against_the_default_models_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    tried: list[tuple[str | None, str]] = []

    def fake_try(proxy: str | None, target: str) -> dict[str, Any]:
        tried.append((proxy, target))
        return {"ok": True, "target": "api.anthropic.com", "status": 404, "error": None}

    monkeypatch.setattr(settings_proxy_routes, "try_connection", fake_try)
    with _client_lg(
        tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[]), default_model="anthropic:x"
    ) as client:
        body = client.post(
            "/api/settings/proxy/test",
            json={"mode": "manual", "address": "proxy:8080", "username": "a", "password": "pw"},
        ).json()
        client.post("/api/settings/proxy/test", json={"mode": "none"})

    assert tried == [
        ("http://a:pw@proxy:8080", "https://api.anthropic.com/"),
        (None, "https://api.anthropic.com/"),
    ]
    assert body["ok"] is True and body["proxy"] == "http://proxy:8080"
    assert "COSCRIBE_PROXY_MODE" not in dotenv_values(tmp_path / ".env")


def test_the_side_job_model_is_checked_saved_and_cleared_without_a_restart_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        bad = client.post("/api/config", json={"updates": {"COSCRIBE_SIDE_MODEL": "haiku"}})
        good = client.post(
            "/api/config", json={"updates": {"COSCRIBE_SIDE_MODEL": "anthropic:claude-haiku-5-5"}}
        )
        shown = client.get("/api/config").json()["COSCRIBE_SIDE_MODEL"]
        cleared = client.post("/api/config", json={"updates": {"COSCRIBE_SIDE_MODEL": ""}})

    assert set(bad.json()["rejected"]) == {"COSCRIBE_SIDE_MODEL"}
    assert good.json() == {"restart_required": False, "rejected": {}}
    assert shown == "anthropic:claude-haiku-5-5"
    assert cleared.json() == {"restart_required": False, "rejected": {}}
    assert not dotenv_values(tmp_path / ".env")["COSCRIBE_SIDE_MODEL"]


def test_the_browser_prompts_always_allow_and_the_old_list_reach_the_workspaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        allowed = client.post(
            "/api/threads/t1/browser-site",
            json={"site": "https://www.example.com/x", "level": "allow"},
        )
        bad = client.post("/api/threads/t1/browser-site", json={"site": "x", "level": "allow"})
        imported = client.post(
            "/api/environments/import-browser-sites", json={"sites": ["news.org"]}
        )
        not_a_list = client.post("/api/environments/import-browser-sites", json={"sites": "a"})
        [default] = client.get("/api/environments").json()["environments"]

    assert allowed.json() == {"site": "example.com", "environment": "default"}
    assert bad.status_code == not_a_list.status_code == 422
    assert imported.json() == {"added": 1}
    assert default["network"]["browser"] == {"example.com": "allow", "news.org": "allow"}


def test_every_doctor_check_answers_on_this_machine(tmp_path: Path) -> None:
    """Each local check runs here (Linux in CI, Windows in its job) and says something usable,
    whatever this machine has installed."""
    from coscribe.config import Settings
    from coscribe.web.routes.settings import doctor

    settings = Settings(
        state_dir=tmp_path / "state", workspace_root=tmp_path, default_model="stub:fake"
    )
    for check in doctor.LOCAL_CHECKS:
        result = check(settings)
        assert result["state"] in ("ok", "problem", "off"), check.__name__
        assert result["name"] and result["detail"], check.__name__
        assert result["state"] == "ok" or result["fix"] or result["state"] == "off", check.__name__


def test_doctor_reports_a_failing_model_with_the_page_that_fixes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.web.routes.settings import doctor

    class _Refused:
        async def ainvoke(self, messages: Any) -> Any:
            raise RuntimeError("401 invalid api key")

    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="OK")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        monkeypatch.setattr(doctor, "resolve_chat_model", lambda *a, **k: fake_model)
        checks = client.post("/api/doctor").json()["checks"]
        assert [c["id"] for c in checks][0] == "model"
        assert checks[0]["state"] == "ok"
        assert {c["id"] for c in checks} >= {"python", "node", "conversion", "browser"}

        monkeypatch.setattr(doctor, "resolve_chat_model", lambda *a, **k: _Refused())
        model = client.post("/api/doctor").json()["checks"][0]
    assert model["state"] == "problem"
    assert "401 invalid api key" in model["detail"]
    assert model["page"] == "providers"


def test_doctor_with_no_model_points_at_providers(tmp_path: Path) -> None:
    import asyncio

    from coscribe.config import Settings
    from coscribe.web.routes.settings import doctor

    settings = Settings(state_dir=tmp_path / "state", workspace_root=tmp_path, default_model="")
    settings.default_model = ""  # a key in the environment would fill it in
    model = asyncio.run(doctor.check_model(settings))
    assert model["state"] == "problem"
    assert model["detail"] == "No model is set up yet."
    assert model["page"] == "providers"


def test_the_first_custom_provider_added_becomes_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    body = {"base_url": "https://api.example.com/v1", "api_key": "k", "default_model": "m-1"}
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model, default_model="") as client:
        client.post("/api/providers", json={"name": "first", **body})
        client.post("/api/providers", json={"name": "second", **body})

    assert dotenv_values(tmp_path / ".env")["COSCRIBE_DEFAULT_MODEL"] == "first:m-1"


def test_a_broken_doctor_check_does_not_hide_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from coscribe.config import Settings
    from coscribe.web.routes.settings import doctor

    def check_broken(settings: Settings) -> doctor.Check:
        raise OSError("disk unreadable")

    monkeypatch.setattr(doctor, "LOCAL_CHECKS", (check_broken, doctor.check_node))
    monkeypatch.setattr(doctor, "check_model", _model_ok)
    settings = Settings(
        state_dir=tmp_path / "state", workspace_root=tmp_path, default_model="stub:fake"
    )
    checks = asyncio.run(doctor.run_checks(settings))
    assert checks[1]["state"] == "problem"
    assert "disk unreadable" in checks[1]["detail"]
    assert checks[2]["id"] == "node"


def test_office_conversion_prefers_microsoft_office_and_falls_back_to_libreoffice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.config import Settings
    from coscribe.web.routes.settings import doctor

    settings = Settings(
        state_dir=tmp_path / "state", workspace_root=tmp_path, default_model="stub:fake"
    )
    none = {"found": False, "source": None, "path": None, "version": None, "office": None}
    libre = {**none, "found": True, "source": "system", "path": "/lo", "version": "26.8.1"}

    def answer(status: dict[str, Any]) -> doctor.Check:
        monkeypatch.setattr(doctor, "libreoffice_status", lambda state_dir: status)
        return doctor.check_office_conversion(settings)

    office = answer({**none, "office": "Microsoft Office"})
    assert office["state"] == "ok" and "Microsoft Office" in office["detail"]
    assert answer(libre)["state"] == "ok"
    missing = answer(none)
    assert missing["state"] == "problem" and missing["page"] == "capabilities"
    assert "Microsoft Office" in missing["fix"]
    assert answer({**libre, "version": None})["state"] == "problem"


async def _model_ok(settings: Any) -> Any:
    return {"id": "model", "name": "Model", "state": "ok", "detail": "", "fix": "", "page": None}


@pytest.mark.parametrize(
    ("api_format", "base_path", "request_path", "auth_header", "auth_value"),
    [
        (None, "/v1", "/v1/chat/completions", "authorization", "Bearer stored-key"),
        ("azure", "", "/openai/deployments/test-model/chat/completions", "api-key", "stored-key"),
        ("responses", "/v1", "/v1/responses", "authorization", "Bearer stored-key"),
    ],
)
def test_provider_checks_stream_through_the_saved_adapter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    api_format: str | None,
    base_path: str,
    request_path: str,
    auth_header: str,
    auth_value: str,
) -> None:
    import httpx2 as sdk_httpx

    from coscribe.runtime import load_custom_providers

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    seen: list[tuple[httpx.Request, dict[str, Any]]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request, body))
        tools = body.get("tools")
        event: dict[str, Any]
        if api_format == "responses":
            inputs = body["input"]
            output = next((item for item in inputs if item["type"] == "function_call_output"), None)
            if tools and not output:
                event = {
                    "type": "response.output_item.added",
                    "sequence_number": 1,
                    "output_index": 0,
                    "item": {
                        "type": "function_call",
                        "id": "fc_test",
                        "call_id": "call_test",
                        "name": "connection_check",
                        "arguments": "{}",
                    },
                }
            else:
                event = {
                    "type": "response.output_text.delta",
                    "sequence_number": 1,
                    "item_id": "msg_test",
                    "output_index": 0,
                    "content_index": 0,
                    "delta": output["output"] if output else "OK",
                    "logprobs": [],
                }
            if event["type"] == "response.output_item.added":
                final_item = {**event["item"], "status": "completed"}
            else:
                final_item = {
                    "id": event["item_id"],
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": event["delta"], "annotations": []}],
                }
            terminal = {
                "type": "response.completed",
                "sequence_number": 2,
                "response": {
                    "id": "resp_test",
                    "object": "response",
                    "created_at": 0,
                    "model": body["model"],
                    "status": "completed",
                    "output": [final_item],
                },
            }
            data = f"data: {json.dumps(event)}\n\ndata: {json.dumps(terminal)}\n\n"
        else:
            messages = body["messages"]
            delta = {"role": "assistant"}
            if tools and messages[-1]["role"] != "tool":
                delta["tool_calls"] = [
                    {
                        "index": 0,
                        "id": "call_test",
                        "type": "function",
                        "function": {"name": "connection_check", "arguments": "{}"},
                    }
                ]
            else:
                delta["content"] = messages[-1]["content"] if tools else "OK"
            event = {"id": "chatcmpl-test", "choices": [{"index": 0, "delta": delta}]}
            data = f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n"
        return sdk_httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=data,
        )

    transport = sdk_httpx.MockTransport(respond)
    monkeypatch.setattr(
        sdk_httpx.AsyncClient, "_transport_for_url", lambda _client, _url: transport
    )
    provider = {"name": "test-gateway", "base_url": f"https://example.test{base_path}"}
    options = {"api_format": api_format} if api_format else {}
    if api_format == "azure":
        options["api_version"] = "2024-10-21"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        draft = {**provider, **options, "model": "test-model", "api_key": "stored-key"}
        assert client.post("/api/providers/test", json=draft).json() == {"error": None}
        assert client.get("/api/providers").json().get("test-gateway") is None

        saved = client.post(
            "/api/providers",
            json={**provider, **options, "api_key": "stored-key", "default_model": "test-model"},
        )
        assert saved.json()["rejected"] == {}
        config = load_custom_providers(tmp_path / "providers.json")["test-gateway"]
        assert config.get("api_format", "chat_completions") == (api_format or "chat_completions")
        info = client.get("/api/providers").json()["test-gateway"]
        assert info.get("api_format") == config.get("api_format") == api_format

        request = {**draft, "api_key": ""}
        assert client.post("/api/providers/test", json=request).json() == {"error": None}
        different_url = {**request, "base_url": "https://other.example.test"}
        assert client.post("/api/providers/test", json=different_url).json()["error"]

    # Each test is the tool call and then the reply that uses its result.
    assert len(seen) == 4
    assert [bool(body.get("tools")) for _, body in seen] == [True] * 4
    for http_request, body in seen:
        assert http_request.url.path == request_path
        assert http_request.headers[auth_header] == auth_value
        assert body["stream"] is True
        assert body["model"] == "test-model"
        if api_format != "responses":
            assert body["stream_options"] == {"include_usage": True}
        if api_format == "azure":
            assert http_request.url.params["api-version"] == config["api_version"] == "2024-10-21"
        if api_format == "responses":
            assert body["store"] is False


@pytest.mark.parametrize(
    ("base_url", "rejected"),
    [
        ("https://res.openai.azure.com", False),
        ("https://gw.example.test/openai-proxy", False),
        ("https://res.openai.azure.com/openai", True),
        ("https://res.openai.azure.com/openai/v1/", True),
    ],
)
def test_azure_endpoint_rejects_only_an_openai_path_segment(base_url: str, rejected: bool) -> None:
    from coscribe.web.routes.settings.providers import _connection_problem

    problem = _connection_problem(base_url, "azure", "2024-10-21")
    assert (problem is not None) == rejected
    if rejected:
        assert problem is not None and "OpenAI compatible" in problem


@pytest.mark.parametrize(
    ("responses", "expected"),
    [
        ([AIMessage(content="OK")], "supports tool calling"),
        (
            [
                AIMessage(
                    content="",
                    tool_calls=[{"name": "connection_check", "args": {}, "id": "call_1"}],
                ),
                AIMessage(content="I could not read it."),
            ],
            "did not use its result",
        ),
    ],
)
def test_provider_check_names_the_step_a_model_fails(
    monkeypatch: pytest.MonkeyPatch, responses: list[AIMessage], expected: str
) -> None:
    import asyncio

    from coscribe.web.routes.settings import provider_checks

    fake = FakeToolCallingChatModel(responses=responses)
    monkeypatch.setattr(provider_checks, "resolve_chat_model", lambda _model, _config: fake)
    error = asyncio.run(provider_checks.check_provider_connection({}, "test-model"))
    assert error is not None and expected in error


def test_a_custom_providers_extra_headers_are_checked_saved_and_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime import load_custom_providers

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    seen: list[httpx.Request] = []
    listed = httpx.Response(200, json={"data": [{"id": "kimi-k2"}]})
    monkeypatch.setattr(
        settings_provider_routes.httpx, "AsyncClient", _models_transport(seen, listed)
    )
    go = {
        "name": "go",
        "base_url": "https://opencode.ai/inference/go/v1",
        "api_key": "sk-go",
        "default_model": "kimi-k2",
    }
    team = [{"name": "X-Team", "value": " finance "}]
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:

        def rejected(headers: list[dict[str, str]]) -> str:
            response = client.post("/api/providers", json={**go, "extra_headers": headers})
            return response.json()["rejected"].get("go", "")

        assert "Authorization itself" in rejected([{"name": "Authorization", "value": "x"}])
        assert "valid header name" in rejected([{"name": "X Team", "value": "x"}])
        assert "one line" in rejected([{"name": "X-Team", "value": "a\r\nHost: evil"}])
        assert "English letters" in rejected([{"name": "X-Team", "value": "财务"}])
        assert "twice" in rejected([*team, {"name": "x-team", "value": "b"}])
        assert client.get("/api/providers").json().get("go") is None

        assert rejected(team) == ""
        info = client.get("/api/providers").json()["go"]
        # A save that leaves the headers out keeps them.
        assert rejected(None) == ""  # type: ignore[arg-type]
        kept = load_custom_providers(tmp_path / "providers.json")["go"]
        client.post("/api/providers/models", json={"name": "go", "base_url": go["base_url"]})
        assert rejected([]) == ""
        cleared = load_custom_providers(tmp_path / "providers.json")["go"]

    assert info["extra_headers"] == [{"name": "X-Team", "value": "finance"}]
    assert kept["header:X-Team"] == "finance"
    assert not any(key.startswith("header:") for key in cleared)
    request = seen[0]
    assert request.headers["x-team"] == "finance"
    assert len(request.headers["x-opencode-session"]) == 32
    assert request.headers["authorization"] == "Bearer sk-go"


def test_independent_project_and_fallback_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = _install_fake_keyring(monkeypatch)
    app = tmp_path / "app-data"
    app.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    fallback = app / ".env"
    local = project / ".env"
    fallback.write_text("COSCRIBE_THEME=dark\n", encoding="utf-8")
    manual = {"mode": "manual", "address": "proxy.example:8080", "username": "test"}
    key = "GEMINI_API_KEY"
    monkeypatch.chdir(tmp_path)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.put("/api/settings/proxy", json={**manual, "password": "first"}).json()[
            "password_set"
        ]
        assert not client.post("/api/config", json={"updates": {key: "first-provider"}}).json()[
            "rejected"
        ]
    assert not (tmp_path / ".env").exists()
    original = fallback.read_bytes()
    old = dict(vault.store)
    for shared in (False, True):
        local.write_bytes(original if shared else b"COSCRIBE_THEME=light\n")
        monkeypatch.chdir(project)
        with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
            saved = client.put("/api/settings/proxy", json={**manual, "password": "second"})
            assert saved.json()["password_set"]
            result = client.post(
                "/api/providers",
                json={"name": "gemini", "api_key": "second-provider", "default_model": "m-1"},
            )
            assert not result.json()["rejected"]
            assert "second" not in local.read_text(encoding="utf-8")
            prepare_env()
            assert os.environ[key] == "second-provider"
            assert os.environ["HTTPS_PROXY"] == "http://test:second@proxy.example:8080"
            before = dict(vault.store)
            assert client.delete("/api/providers/gemini").status_code == 200
            assert client.put("/api/settings/proxy", json={"mode": "system"}).status_code == 200
            assert not dotenv_values(local)[key] and "HTTPS_PROXY" not in dotenv_values(local)
            assert vault.store == before
        monkeypatch.chdir(tmp_path)
        assert fallback.read_bytes() == original
        assert old.items() <= vault.store.items()
        prepare_env()
        assert os.environ[key] == "first-provider"
        assert os.environ["HTTPS_PROXY"] == "http://test:first@proxy.example:8080"


@pytest.mark.parametrize("failure", ["unavailable", "late", "noop", "publish"])
def test_grouped_settings_failure_keeps_file_vault_and_live_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    vault = _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / ".env"
    path.write_text("COSCRIBE_THEME=dark\n", encoding="utf-8")
    keys = {"GEMINI_API_KEY": "first-provider", "OPENAI_API_KEY": "other-provider"}
    updates = {key: "changed-" + value for key, value in keys.items()}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert not client.post("/api/config", json={"updates": keys}).json()["rejected"]
        before = path.read_bytes()
        old = dict(vault.store)
        if failure == "unavailable":
            monkeypatch.setattr(secrets_module, "keychain_backend_usable", lambda: False)
        elif failure == "publish":
            def refuse(*args: object) -> None:
                raise OSError("fixture")

            monkeypatch.setattr(state_files, "replace_with_retry", refuse)
        else:
            store = vault.set_password

            def set_key(service: str, ref: str, value: str) -> None:
                if value == updates["OPENAI_API_KEY"]:
                    if failure == "noop":
                        return
                    store(service, ref, value)
                    raise keyring.errors.PasswordSetError(value)
                store(service, ref, value)

            monkeypatch.setattr(vault, "set_password", set_key)
        request = {**updates, "COSCRIBE_THEME": "light"}
        result = client.post("/api/config", json={"updates": request})
        assert set(result.json()["rejected"]) == set(request)
        assert "changed-" not in result.text
        assert path.read_bytes() == before
        assert vault.store == old
        assert all(os.environ[k] == v for k, v in keys.items())
        prepare_env()
        assert all(os.environ[k] == v for k, v in keys.items())
        assert os.environ["COSCRIBE_THEME"] == "dark"


def test_editing_other_settings_keeps_legacy_credentials_in_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    vault = _install_fake_keyring(monkeypatch)
    monkeypatch.setattr(secrets_module, "keychain_backend_usable", lambda: False)
    path = tmp_path / ".env"
    original = (
        "GEMINI_API_KEY='legacy-key'\n"
        "COSCRIBE_PROXY_MODE=manual\n"
        "COSCRIBE_PROXY_ADDRESS=http://proxy.example:8080\n"
        "COSCRIBE_PROXY_USERNAME=test\n"
        "HTTPS_PROXY=http://test:legacy-pass@proxy.example:8080\n"
    )
    path.write_text(original, encoding="utf-8")
    manual = {"mode": "manual", "address": "proxy.example:8080", "username": "test"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        request = {"GEMINI_API_KEY": "legacy-key", "COSCRIBE_THEME": "dark"}
        assert not client.post("/api/config", json={"updates": request}).json()["rejected"]
        for password in (None, "legacy-pass"):
            saved = client.put(
                "/api/settings/proxy", json={**manual, "password": password, "bypass": ".corp"}
            )
            assert saved.json()["password_set"] and "legacy-pass" not in saved.text
        assert dotenv_values(path)["COSCRIBE_THEME"] == "dark"
        assert dotenv_values(path)["COSCRIBE_PROXY_BYPASS"] == ".corp"
        assert path.read_text(encoding="utf-8").startswith(original)
        assert path.read_text(encoding="utf-8").count("legacy-pass") == 1
        before = path.read_bytes()
        refused = client.put("/api/settings/proxy", json={**manual, "password": "other"})
        assert refused.status_code == 422 and "other" not in refused.text
        assert path.read_bytes() == before and not vault.store


def test_proxy_and_provider_rejected_publication_preserves_prior_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    vault = _install_fake_keyring(monkeypatch)
    path = tmp_path / ".env"
    path.write_text("COSCRIBE_THEME=dark\n", encoding="utf-8")
    manual = {"mode": "manual", "address": "proxy.example:8080", "username": "test"}
    builtin = {"name": "gemini", "default_model": "m-1"}

    def refuse(*args: object) -> None:
        raise OSError("fixture")

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.put("/api/settings/proxy", json={**manual, "password": "saved"}).is_success
        provider = client.post("/api/providers", json={**builtin, "api_key": "saved-key"})
        assert not provider.json()["rejected"]
        before, old = path.read_bytes(), dict(vault.store)
        monkeypatch.setattr(state_files, "replace_with_retry", refuse)
        assert client.put(
            "/api/settings/proxy", json={**manual, "password": "other"}
        ).status_code == 422
        assert client.put("/api/settings/proxy", json={"mode": "none"}).status_code == 422
        changed = {"name": "gemini", "api_key": "other-key", "default_model": "m-2"}
        result = client.post("/api/providers", json=changed)
        assert set(result.json()["rejected"]) == {"gemini"}
        assert client.delete("/api/providers/gemini").status_code == 503
        assert os.environ["GEMINI_API_KEY"] == "saved-key"
        assert path.read_bytes() == before and vault.store == old
        prepare_env()
        assert os.environ["GEMINI_API_KEY"] == "saved-key"
        assert os.environ["HTTPS_PROXY"] == "http://test:saved@proxy.example:8080"


@pytest.mark.parametrize("route", ["/api/providers", "/api/config"])
@pytest.mark.parametrize("lookup", ["missing", "unreadable"])
def test_reenter_provider_key_when_the_previous_entry_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str, lookup: str
) -> None:
    vault = _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / ".env"
    path.write_text("COSCRIBE_THEME=dark\n", encoding="utf-8")
    key = "GEMINI_API_KEY"
    provider = {"name": "gemini", "default_model": "m-1"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        initial = client.post("/api/providers", json={**provider, "api_key": "first-provider"})
        assert not initial.json()["rejected"]
        old = dict(vault.store)
        read = vault.get_password

        def unavailable(service: str, ref: str) -> str | None:
            if (service, ref) in old:
                if lookup == "missing":
                    return None
                raise keyring.errors.KeyringError("fixture unavailable")
            return read(service, ref)

        monkeypatch.setattr(vault, "get_password", unavailable)
        before = path.read_bytes()
        kept = client.post("/api/providers", json={**provider, "api_key": ""})
        assert not kept.json()["rejected"] and path.read_bytes() == before and vault.store == old
        new = "replacement-provider"
        payload = (
            {**provider, "api_key": new} if route == "/api/providers" else {"updates": {key: new}}
        )
        result = client.post(route, json=payload)
        assert not result.json()["rejected"]
        assert new not in result.text and new not in path.read_text(encoding="utf-8")
        assert old.items() <= vault.store.items() and len(vault.store) == len(old) + 1
        assert os.environ[key] == new
        monkeypatch.delenv(key)
        prepare_env()
        assert os.environ[key] == new and os.environ["COSCRIBE_THEME"] == "dark"
        committed = path.read_bytes()
        assert not client.post(route, json=payload).json()["rejected"]
        assert path.read_bytes() == committed and len(vault.store) == len(old) + 1


@pytest.mark.parametrize("failure", ["readback", "publication"])
def test_reenter_provider_key_still_requires_verified_storage_and_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    vault = _install_fake_keyring(monkeypatch)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / ".env"
    path.write_text("COSCRIBE_THEME=dark\n", encoding="utf-8")
    keys = {"GEMINI_API_KEY": "first-provider", "OPENAI_API_KEY": "other-provider"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert not client.post("/api/config", json={"updates": keys}).json()["rejected"]
        before, old = path.read_bytes(), dict(vault.store)
        read = vault.get_password
        checked: list[str] = []

        def check_fresh(service: str, ref: str) -> str | None:
            if (service, ref) in old:
                return None
            value = read(service, ref)
            if value is not None:
                checked.append(ref)
                if failure == "readback" and len(checked) == 2:
                    raise keyring.errors.KeyringError(value)
            return value

        def refuse(*args: object) -> None:
            raise OSError("fixture")

        with monkeypatch.context() as fault:
            fault.setattr(vault, "get_password", check_fresh)
            if failure == "publication":
                fault.setattr(state_files, "replace_with_retry", refuse)
            request = {key: "changed-" + value for key, value in keys.items()}
            request["COSCRIBE_THEME"] = "light"
            result = client.post("/api/config", json={"updates": request})
            assert set(result.json()["rejected"]) == set(request)
            assert len(set(checked)) == 2 and "changed-" not in result.text
        assert path.read_bytes() == before and vault.store == old
        assert all(os.environ[k] == v for k, v in keys.items())
        prepare_env()
        assert all(os.environ[k] == v for k, v in keys.items())
        assert os.environ["COSCRIBE_THEME"] == "dark"


def test_paid_web_search_setting_is_effective_validated_and_persisted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = "COSCRIBE_PAID_WEB_SEARCH_ENABLED"
    monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / ".env"
    path.write_text("COSCRIBE_USER_NAME=Neighbor\n", encoding="utf-8")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get("/api/config").json()[key] == "true"
        saved = client.post("/api/config", json={"updates": {key: "false"}})
        assert saved.json() == {"restart_required": False, "rejected": {}}
        assert client.get("/api/config").json()[key] == "false"
        assert dotenv_values(path)[key] == "false"
        before = path.read_bytes()
        for invalid in ("", "yes", "0", "TRUE"):
            rejected = client.post("/api/config", json={"updates": {key: invalid}}).json()
            assert key in rejected["rejected"]
            assert client.get("/api/config").json()[key] == "false"
            assert path.read_bytes() == before
        restored = client.post("/api/config", json={"updates": {key: "true"}})
        assert restored.json() == {"restart_required": False, "rejected": {}}
        assert client.get("/api/config").json()[key] == "true"
        assert dotenv_values(path)[key] == "true"
        assert dotenv_values(path)["COSCRIBE_USER_NAME"] == "Neighbor"


def test_paid_web_search_config_get_reports_effective_environment_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = "COSCRIBE_PAID_WEB_SEARCH_ENABLED"
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(f"{key}=true\n", encoding="utf-8")
    monkeypatch.setenv(key, "false")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get("/api/config").json()[key] == "false"


@pytest.mark.parametrize("location", ["first-save", "app-data", "project"])
@pytest.mark.parametrize("inherited", ["true", "false"])
def test_paid_web_search_choice_survives_other_saves_and_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, location: str, inherited: str
) -> None:
    from coscribe.config import Settings

    key = "COSCRIBE_PAID_WEB_SEARCH_ENABLED"
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(data))
    monkeypatch.setenv(key, inherited)
    project, fallback = tmp_path / ".env", data / ".env"
    active = fallback if location == "app-data" else project
    other = project if active == fallback else fallback
    if location == "project":
        fallback.write_text("COSCRIBE_THEME=light\n", encoding="utf-8")
    if location != "first-save":
        active.write_text("COSCRIBE_USER_NAME=Neighbor\n", encoding="utf-8")
        assert prepare_env().resolve() == active
    saved = "false" if inherited == "true" else "true"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get("/api/config").json()[key] == inherited
        result = client.post("/api/config", json={"updates": {key: saved}})
        assert result.json() == {"restart_required": False, "rejected": {}}
        assert client.get("/api/config").json()[key] == saved
        assert dotenv_values(active)[key] == saved
        for mode in ("system", "none"):
            response = client.put("/api/settings/proxy", json={"mode": mode})
            assert response.status_code == 200 and response.json()["restart_required"]
            assert client.get("/api/config").json()[key] == saved
        theme = client.post("/api/config", json={"updates": {"COSCRIBE_THEME": "dark"}})
        assert not theme.json()["rejected"]
        assert client.get("/api/config").json()[key] == saved

    monkeypatch.setenv(key, inherited)
    assert prepare_env().resolve() == active
    assert Settings().paid_web_search_enabled is (saved == "true")
    values = dotenv_values(active)
    assert values[key] == saved and values["COSCRIBE_THEME"] == "dark"
    assert values["COSCRIBE_PROXY_MODE"] == "none" and values["NO_PROXY"] == "*"
    if location != "first-save":
        assert values["COSCRIBE_USER_NAME"] == "Neighbor"
    if location == "project":
        assert other.read_text(encoding="utf-8") == "COSCRIBE_THEME=light\n"
    else:
        assert not other.exists()


@pytest.mark.parametrize("app_data", [True, False], ids=["app-data", "first-save"])
def test_rejected_settings_updates_keep_the_paid_web_search_opt_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, app_data: bool
) -> None:
    from coscribe.config import Settings

    key = "COSCRIBE_PAID_WEB_SEARCH_ENABLED"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(key, "true")
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(data))
    path = (data if app_data else tmp_path) / ".env"
    if app_data:
        path.write_text("COSCRIBE_USER_NAME=Neighbor\n", encoding="utf-8")

    def refuse(*args: object) -> None:
        raise OSError("save unavailable")

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        updates = {key: "false", "COSCRIBE_THEME": "dark"}
        assert not client.post("/api/config", json={"updates": updates}).json()["rejected"]
        previous = path.read_bytes()
        with monkeypatch.context() as fault:
            fault.setattr(state_files, "replace_with_retry", refuse)
            assert client.put("/api/settings/proxy", json={"mode": "none"}).status_code == 422
            result = client.post("/api/config", json={"updates": {key: "true"}})
            assert result.status_code == 200 and key in result.json()["rejected"]
            assert result.json()["restart_required"] is False
        assert client.get("/api/config").json()[key] == "false"
        assert path.read_bytes() == previous
    assert prepare_env().resolve() == path
    assert Settings().paid_web_search_enabled is False
    assert dotenv_values(path)["COSCRIBE_THEME"] == "dark"
