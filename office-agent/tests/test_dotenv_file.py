from pathlib import Path

import pytest

from coscribe.runtime import app_data_dir, dotenv_path


def test_a_copy_on_its_own_data_keeps_its_env_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(tmp_path / "trial"))

    assert app_data_dir() == tmp_path / "trial"
    assert dotenv_path() == tmp_path / "trial" / ".env"


def test_a_env_in_the_working_folder_still_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")

    assert dotenv_path() == Path(".env")
