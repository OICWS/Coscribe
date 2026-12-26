from pathlib import Path

import pytest

from coscribe.web.comment_author import person_name, reply_author


def test_a_person_is_named_as_in_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USER", "account")
    assert person_name() == ""
    assert reply_author(False) == {"author": "", "by": "person"}
    (tmp_path / ".env").write_text('COSCRIBE_USER_NAME=" Coscribe "\n', encoding="utf-8")
    assert person_name() == "Coscribe"
    assert reply_author(False) == {"author": "Coscribe", "by": "person"}
    assert reply_author(True) == {"author": "Coscribe", "by": "coscribe"}
