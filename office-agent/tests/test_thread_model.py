"""The saved model of a conversation: what reading a damaged or older file gives."""

from pathlib import Path

import pytest

from coscribe.conversation.thread_meta import ThreadModelStore


@pytest.mark.parametrize(
    "text",
    ["not json", "[]", '{"model": "no-provider", "effort": "low"}', '{"model": "a:b"}'],
)
def test_a_file_that_does_not_hold_a_choice_reads_as_none(tmp_path: Path, text: str) -> None:
    (tmp_path / "t.model.json").write_text(text, encoding="utf-8")
    assert ThreadModelStore(tmp_path).get("t") is None


def test_a_choice_reads_back_and_forget_removes_it(tmp_path: Path) -> None:
    store = ThreadModelStore(tmp_path)
    store.set("t", "a:b", "high")
    assert store.get("t") == ("a:b", "high")
    store.forget("t")
    store.forget("t")
    assert store.get("t") is None
