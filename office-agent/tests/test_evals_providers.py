"""The eval runner's model providers: DeepSeek directly, or through OpenCode Go."""

from __future__ import annotations

import pytest

from evals import run


def test_opencode_runs_deepseek_with_its_reasoning_and_the_service_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENCODE_GO_API", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "test-key")

    assert run.has_key("opencode:deepseek-v4.1-flash")
    assert not run.has_key("deepseek:deepseek-flash")
    assert run.eval_providers()["opencode"]["base_url"] == run.OPENCODE_GO_URL

    model = run._opencode_model("opencode:deepseek-v4.1-flash")
    assert type(model).__name__ == "ChatDeepSeek"
    assert model.model_name == "deepseek-v4.1-flash"
    assert model.openai_api_base == run.OPENCODE_GO_URL
    assert model.default_headers == run.OPENCODE_HEADERS
    assert run.OPENCODE_HEADERS["x-opencode-session"].startswith("coscribe-eval-")


def test_without_its_key_opencode_is_not_offered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENCODE_GO_API", raising=False)
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")

    assert "opencode" not in run.eval_providers()
    assert not run.has_key("opencode:deepseek-v4.1-flash")
    assert run.has_key("deepseek:deepseek-flash")


@pytest.mark.parametrize("repeated", [True, False])
def test_opencode_stream_counts_the_last_usage_once(
    monkeypatch: pytest.MonkeyPatch, repeated: bool
) -> None:
    from contextlib import nullcontext

    from coscribe.conversation import session

    monkeypatch.setenv("OPENCODE_GO_API_KEY", "test-key")
    chunks = []
    for tokens in (1, 13, 51):
        usage = {
            "prompt_tokens": 12758,
            "completion_tokens": tokens,
            "total_tokens": 12758 + tokens,
            "prompt_tokens_details": {"cached_tokens": 512},
            "completion_tokens_details": {"reasoning_tokens": tokens // 2},
        }
        chunks.append({
            "choices": [{"index": 0, "delta": {"role": "assistant", "content": "x"}}],
            "usage": usage if repeated or tokens == 51 else None,
        })
    usage_record = run.Usage()
    token = run._CURRENT_USAGE.set(usage_record)
    try:
        with run.measured_models():
            model = session.resolve_chat_model("opencode:deepseek-v4.1-flash")
            monkeypatch.setattr(model.client, "create", lambda **kw: nullcontext(iter(chunks)))
            list(model.stream("test"))
    finally:
        run._CURRENT_USAGE.reset(token)
    assert usage_record == run.Usage(
        model_calls=1, input_tokens=12758, cached_tokens=512, output_tokens=51, reasoning_tokens=25
    )
