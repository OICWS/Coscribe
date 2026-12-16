"""Tests for loading user-added OpenAI-compatible LLM provider configs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coscribe.conversation.agent_assembly import provider_session_id
from coscribe.runtime import load_custom_providers, request_headers
from coscribe.runtime.provider_config import extra_headers


def _write_config(tmp_path: Path, providers: dict[str, object]) -> Path:
    config_path = tmp_path / "providers.json"
    config_path.write_text(json.dumps({"providers": providers}))
    return config_path


def test_load_custom_providers_happy_path(tmp_path: Path) -> None:
    config_path = _write_config(
        tmp_path,
        {
            "deepseek": {
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-test",
                "default_model": "deepseek-v4-flash",
            }
        },
    )

    providers = load_custom_providers(config_path)

    assert providers == {
        "deepseek": {"base_url": "https://api.deepseek.com/v1", "api_key": "sk-test"}
    }


def test_load_custom_providers_missing_file_returns_empty(tmp_path: Path) -> None:
    # A configured-but-never-created path (COSCRIBE_PROVIDERS_CONFIG_PATH
    # set before any provider was ever added through the Settings UI, the
    # only thing that actually creates the file) must not crash startup --
    # live-hit: FileNotFoundError from create_app_lg's own unconditional
    # call, see runtime/provider_config.py's docstring.
    config_path = tmp_path / "providers.json"

    assert load_custom_providers(config_path) == {}


def test_load_custom_providers_requires_providers_key(tmp_path: Path) -> None:
    config_path = tmp_path / "providers.json"
    config_path.write_text(json.dumps({"servers": {}}))

    with pytest.raises(ValueError, match="providers"):
        load_custom_providers(config_path)


def test_load_custom_providers_rejects_entry_missing_base_url(tmp_path: Path) -> None:
    config_path = _write_config(tmp_path, {"deepseek": {"api_key": "sk-test"}})

    with pytest.raises(ValueError, match="deepseek"):
        load_custom_providers(config_path)


def test_load_custom_providers_rejects_entry_missing_api_key(tmp_path: Path) -> None:
    config_path = _write_config(tmp_path, {"deepseek": {"base_url": "https://api.deepseek.com/v1"}})

    with pytest.raises(ValueError, match="deepseek"):
        load_custom_providers(config_path)


def test_a_providers_extra_headers_load_as_settings(tmp_path: Path) -> None:
    config_path = _write_config(
        tmp_path,
        {
            "gateway": {
                "base_url": "https://gateway.example/v1",
                "api_key": "sk-test",
                "extra_headers": [
                    {"name": "X-Team", "value": "finance"},
                    {"name": "X-Trace", "value": "{session_id}"},
                    {"value": "no name"},
                    "not a header",
                ],
            }
        },
    )

    config = load_custom_providers(config_path)["gateway"]

    assert config["header:X-Team"] == "finance"
    assert extra_headers(config) == {"X-Team": "finance", "X-Trace": "{session_id}"}
    assert request_headers(config, "abc") == {"X-Team": "finance", "X-Trace": "abc"}


@pytest.mark.parametrize(
    ("base_url", "preset"),
    [
        ("https://opencode.ai/inference/go", True),
        ("https://opencode.ai/inference/go/", True),
        ("https://opencode.ai/inference/go/openai/v1", True),
        ("https://OpenCode.ai/inference/go/v1", True),
        ("https://opencode.ai/inference/gopher", False),
        ("https://opencode.ai/zen/v1", False),
        ("https://opencode.ai.example/inference/go", False),
        ("opencode.ai/inference/go", False),
    ],
)
def test_opencode_go_gets_its_session_header_by_itself(base_url: str, preset: bool) -> None:
    headers = request_headers({"base_url": base_url, "api_key": "k"}, "conv")
    assert headers == ({"x-opencode-session": "conv"} if preset else {})


def test_a_persons_own_header_replaces_the_preset_of_the_same_name() -> None:
    config = {
        "base_url": "https://opencode.ai/inference/go/v1",
        "api_key": "k",
        "header:X-OpenCode-Session": "fixed",
        "header:User-Agent": "coscribe",
    }
    assert request_headers(config, "conv") == {
        "X-OpenCode-Session": "fixed",
        "User-Agent": "coscribe",
    }


def test_a_conversations_provider_id_is_stable_and_says_nothing_of_it() -> None:
    first = provider_session_id("a1b2c3d4")
    assert first == provider_session_id("a1b2c3d4")
    assert first != provider_session_id("a1b2c3d5")
    assert len(first) == 32 and "a1b2c3d4" not in first
