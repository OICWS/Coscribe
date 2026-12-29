"""The bundled model catalog: trimming models.dev, finding a provider, and overrides."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from coscribe.runtime.models import catalog as model_catalog
from coscribe.runtime.models import catalog_provider, model_info

API = {
    "deepseek": {
        "id": "deepseek",
        "name": "DeepSeek",
        "api": "https://api.deepseek.com",
        "npm": "@ai-sdk/openai-compatible",
        "env": ["DEEPSEEK_API_KEY"],
        "models": {
            "deepseek-flash": {
                "name": "DeepSeek Flash",
                "modalities": {"input": ["text", "image"], "output": ["text"]},
                "reasoning": True,
                "reasoning_options": [
                    {"type": "toggle"},
                    {"type": "effort", "values": ["low", "high", "max"]},
                ],
                "tool_call": True,
                "limit": {"context": 1048576, "output": 393216},
                "cost": {"input": 1},
            },
            "deepseek-embed": {"name": "Embed", "type": "embedding", "status": "deprecated"},
            "deepseek-voice": {
                "name": "Voice",
                "modalities": {"input": ["audio"], "output": ["text", "audio"]},
            },
        },
    },
    "moonshotai": {"name": "Moonshot", "api": "https://api.moonshot.ai/v1", "models": {}},
    "moonshotai-cn": {"name": "Moonshot CN", "api": "https://api.moonshot.cn/v1", "models": {}},
    "alibaba": {
        "name": "A",
        "api": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": {},
    },
    "alibaba-x": {"name": "B", "api": "https://dashscope.aliyuncs.com/other/v1", "models": {}},
    "openai": {"name": "OpenAI", "models": {}},
    "google": {"name": "Google", "models": {}},
}


@pytest.fixture
def catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(model_catalog.dumps(model_catalog.trim(API)), encoding="utf-8")
    overrides = tmp_path / "overrides.json"
    overrides.write_text(json.dumps({"models": {}}), encoding="utf-8")
    monkeypatch.setattr(model_catalog, "CATALOG_PATH", catalog_path)
    monkeypatch.setattr(model_catalog, "OVERRIDES_PATH", overrides)
    model_catalog._catalog.cache_clear()
    model_catalog._overrides.cache_clear()
    yield overrides
    model_catalog._catalog.cache_clear()
    model_catalog._overrides.cache_clear()


def test_trim_keeps_only_what_coscribe_reads_one_line_per_model() -> None:
    text = model_catalog.dumps(model_catalog.trim(API))
    assert json.loads(text)["models"]["deepseek/deepseek-flash"] == {
        "name": "DeepSeek Flash",
        "input": ["text", "image"],
        "reasoning": True,
        "tools": True,
        "toggle": True,
        "effort": ["low", "high", "max"],
        "context": 1048576,
        "output": 393216,
    }
    assert json.loads(text)["models"]["deepseek/deepseek-embed"]["kind"] == "embedding"
    voice = json.loads(text)["models"]["deepseek/deepseek-voice"]
    assert voice["input"] == ["audio"] and voice["outputs"] == ["text", "audio"]
    assert any(line.startswith('  "deepseek/deepseek-flash": {') for line in text.splitlines())
    assert "cost" not in text and "DEEPSEEK_API_KEY" not in text


def test_a_provider_is_found_by_host_then_longest_path_then_name(catalog: Path) -> None:
    assert catalog_provider("my-ds", "https://api.deepseek.com/v1") == "deepseek"
    assert catalog_provider("kimi", "https://api.moonshot.cn/v1/") == "moonshotai-cn"
    assert catalog_provider("q", "https://dashscope.aliyuncs.com/compatible-mode/v1") == "alibaba"
    assert catalog_provider("o", "https://api.openai.com/v1") == "openai"
    assert catalog_provider("gemini") == "google"
    assert catalog_provider("deepseek", "https://reseller.example/v1") is None


def test_model_info_reads_the_catalog_and_the_overrides(catalog: Path) -> None:
    info = model_info("deepseek-flash", provider="ds", base_url="https://api.deepseek.com/v1")
    assert info is not None
    assert (info.inputs, info.effort_levels, info.context) == (
        ("text", "image"),
        ("low", "high", "max"),
        1048576,
    )
    assert info.source == "catalog" and info.outputs == ("text",)
    assert info.zero_temperature is None
    voice = model_info("deepseek-voice", provider="ds", base_url="https://api.deepseek.com")
    assert voice is not None and voice.outputs == ("text", "audio")
    assert model_info("unknown", provider="ds", base_url="https://api.deepseek.com") is None

    catalog.write_text(
        json.dumps(
            {
                "models": {
                    "deepseek/deepseek-flash": {
                        "effort": ["low", "medium"],
                        "zero_temperature": False,
                        "source": "https://example.test",
                        "checked": "2026-11-21",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    model_catalog._overrides.cache_clear()
    info = model_info("deepseek-flash", provider="ds", base_url="https://api.deepseek.com")
    assert info is not None and info.effort_levels == ("low", "medium")
    assert info.source == "override"
    assert info.zero_temperature is False


def test_the_bundled_catalog_and_overrides_load() -> None:
    model_catalog._catalog.cache_clear()
    model_catalog._overrides.cache_clear()
    data = json.loads(model_catalog.CATALOG_PATH.read_text(encoding="utf-8"))
    assert data["source"] == model_catalog.SOURCE_URL and len(data["models"]) > 1000
    for key in json.loads(model_catalog.OVERRIDES_PATH.read_text(encoding="utf-8"))["models"]:
        assert key in data["models"], f"override for a model the catalog lacks: {key}"


def test_native_openai_alias_is_selectable_and_has_sol_capability() -> None:
    from coscribe.web.provider_catalog import BUILTIN_PROVIDERS, builtin_models, model_row

    provider = next(p for p in BUILTIN_PROVIDERS if p["key"] == "openai")
    models, default = builtin_models(
        provider,
        {
            "COSCRIBE_OPENAI_MODELS": "gpt-5.6",
            "COSCRIBE_OPENAI_DEFAULT_MODEL": "gpt-5.6",
        },
    )
    assert models == ["gpt-5.6"] and default == "gpt-5.6"
    row = model_row(default, "openai")
    assert row["known"] and row["id"] == "gpt-5.6"
    alias = model_info(default, provider="openai")
    sol = model_info("gpt-5.6-sol", provider="openai")
    assert alias is not None and sol is not None
    assert alias.zero_temperature is sol.zero_temperature is False


def test_the_web_search_rows_name_catalog_providers_and_their_source() -> None:
    from coscribe.runtime.models import provider_web_search
    from coscribe.runtime.models import web_search as web_search_table

    model_catalog._catalog.cache_clear()
    providers = json.loads(model_catalog.CATALOG_PATH.read_text(encoding="utf-8"))["providers"]
    rows = json.loads(web_search_table.WEB_SEARCH_PATH.read_text(encoding="utf-8"))["providers"]
    for pid, row in rows.items():
        assert pid in providers, f"web search row for a provider the catalog lacks: {pid}"
        assert row["source"].startswith("https://") and row["checked"]
        assert row["kind"] == "search_api" and row["search"].startswith("/")

    info = provider_web_search("my deepseek", "https://api.deepseek.com/v1")
    assert info is not None and info.provider == "deepseek" and info.search == "/v1/tools/search"
    assert provider_web_search("anthropic") is None
    assert provider_web_search("local", "http://localhost:11434/v1") is None


def test_the_web_search_source_check_names_what_a_source_stopped_saying() -> None:
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "scripts" / "check_web_search_sources.py"
    spec = importlib.util.spec_from_file_location("check_web_search_sources", path)
    assert spec is not None and spec.loader is not None
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)

    rows = json.loads(check.TABLE_PATH.read_text(encoding="utf-8"))["providers"]
    assert all(row["expect"] for row in rows.values())
    pages = {"https://a.example/doc": "POST /v1/tools/search, $0.75"}

    def fetch(url: str) -> str:
        if url not in pages:
            raise OSError("404")
        return pages[url]

    table = {
        "a": {"source": "https://a.example/doc", "expect": ["/v1/tools/search", "/v1/tools/fetch"]},
        "b": {"source": "https://b.example/doc", "expect": ["x"]},
    }
    assert check.findings(table, fetch) == [
        "- `a`: https://a.example/doc no longer says `/v1/tools/fetch`",
        "- `b`: couldn't read https://b.example/doc (404)",
    ]
    assert check.findings({"a": table["a"] | {"expect": ["$0.75"]}}, fetch) == []
    with_price = {"a": table["a"] | {"expect": ["$0.75"], "price_source": "https://price.example",
                                     "price_expect": ["$0.01"]}}
    assert check.findings(with_price, fetch) == [
        "- `a`: couldn't read https://price.example (404)",
    ]
    separate = {"a": {"source": "https://a.example/doc", "expect": ["/v1/tools/search"],
                      "fetch_source": "https://fetch.example", "fetch": "/v1/tools/fetch"}}
    pages["https://fetch.example"] = "Moved"
    assert check.findings(separate, fetch) == [
        "- `a`: https://fetch.example no longer says `/v1/tools/fetch`",
    ]
