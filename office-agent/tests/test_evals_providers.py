"""The eval runner's model providers: DeepSeek's own API only."""

from __future__ import annotations

import pytest

from evals import run


def test_an_opencode_go_key_offers_no_second_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "test-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")

    assert list(run.eval_providers()) == ["deepseek"]
    assert run.eval_providers()["deepseek"]["base_url"] == run.DEEPSEEK_URL
    assert not hasattr(run, "OPENCODE_HEADERS")


def test_a_run_needs_the_deepseek_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert not run.has_key("deepseek:deepseek-flash")

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    assert run.has_key("deepseek:deepseek-flash")
