"""Tests for runtime/secrets.py -- both the keyring-available path (real
keyring mocked out via monkeypatch, so this doesn't depend on a real OS
keychain existing) and the keyring-unavailable/fallback path (forced via a
fake backend that always raises, rather than relying on this sandbox's own
real absence of a backend as the only coverage)."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import keyring.errors
import pytest

from coscribe.runtime import secrets


class _FakeKeyring:
    """In-memory stand-in for the `keyring` module -- just the three
    functions runtime/secrets.py actually calls, backed by a dict."""

    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}
        self.deleted: list[tuple[str, str]] = []
        self.errors = keyring.errors

    def set_password(self, service: str, ref: str, value: str) -> None:
        self.store[(service, ref)] = value

    def get_password(self, service: str, ref: str) -> str | None:
        return self.store.get((service, ref))

    def delete_password(self, service: str, ref: str) -> None:
        self.deleted.append((service, ref))
        self.store.pop((service, ref), None)


class _AlwaysFailingKeyring:
    """Simulates a keyring install with no real backend (this sandbox's
    own actual state, confirmed live: `keyring.backends.fail.Keyring`) --
    every call raises, exercising the fallback path deterministically."""

    def __init__(self) -> None:
        self.errors = keyring.errors
        self.delete_attempts: list[tuple[str, str]] = []

    def set_password(self, service: str, ref: str, value: str) -> None:
        raise keyring.errors.PasswordSetError("no backend available")

    def get_password(self, service: str, ref: str) -> str | None:
        raise keyring.errors.KeyringError("no backend available")

    def delete_password(self, service: str, ref: str) -> None:
        self.delete_attempts.append((service, ref))
        raise keyring.errors.PasswordDeleteError("no backend available")


@pytest.fixture
def fake_keyring(monkeypatch: pytest.MonkeyPatch) -> _FakeKeyring:
    fake = _FakeKeyring()
    monkeypatch.setattr(secrets, "keyring", fake)
    monkeypatch.setattr(secrets, "keychain_backend_usable", lambda: True)
    return fake


@pytest.fixture
def failing_keyring(monkeypatch: pytest.MonkeyPatch) -> _AlwaysFailingKeyring:
    fake = _AlwaysFailingKeyring()
    monkeypatch.setattr(secrets, "keyring", fake)
    return fake


# -- store_secret / resolve_secret round trip --


def test_store_then_resolve_round_trips_when_keyring_available(fake_keyring: _FakeKeyring) -> None:
    stored = secrets.store_secret("custom-provider:deepseek", "sk-real-value")

    assert stored == {"keyring_ref": "custom-provider:deepseek"}
    assert secrets.resolve_secret(stored) == "sk-real-value"
    # The real secret never ends up in what gets persisted.
    assert "sk-real-value" not in str(stored)


def test_store_falls_back_to_plaintext_when_keyring_unavailable(
    failing_keyring: _AlwaysFailingKeyring,
) -> None:
    stored = secrets.store_secret("custom-provider:deepseek", "sk-real-value")

    assert stored == "sk-real-value"
    assert secrets.resolve_secret(stored) == "sk-real-value"


def test_resolve_secret_none_safe() -> None:
    assert secrets.resolve_secret(None) is None


def test_resolve_secret_legacy_plaintext_passthrough() -> None:
    # A value already on disk from before this module existed, or written
    # by the keyring-unavailable fallback -- same shape, same handling.
    assert secrets.resolve_secret("sk-already-on-disk") == "sk-already-on-disk"


def test_resolve_secret_raises_clearly_when_ref_cannot_be_resolved(
    failing_keyring: _AlwaysFailingKeyring,
) -> None:
    with pytest.raises(RuntimeError, match="re-enter it via Settings"):
        secrets.resolve_secret({"keyring_ref": "custom-provider:deepseek"})


def test_resolve_secret_raises_when_ref_present_but_backend_has_nothing(
    fake_keyring: _FakeKeyring,
) -> None:
    # Backend works, but this specific ref was never actually stored there
    # (e.g. the keychain was cleared out from under the app).
    with pytest.raises(RuntimeError) as raised:
        secrets.resolve_secret({"keyring_ref": "never-stored"})

    assert str(raised.value) == (
        "Secret 'never-stored' was expected in the OS keychain but is missing -- "
        "re-enter it via Settings."
    )


def test_resolve_secret_says_keyring_is_missing_when_the_package_is_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(secrets, "keyring", None)

    with pytest.raises(RuntimeError) as raised:
        secrets.resolve_secret({"keyring_ref": "custom-provider:deepseek"})

    assert str(raised.value) == (
        "Secret 'custom-provider:deepseek' was stored in the OS keychain, but keyring is not "
        "available in this environment -- re-enter it via Settings."
    )


# -- keychain_backend_usable --


def test_keychain_backend_is_not_usable_without_the_keyring_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(secrets, "keyring", None)

    assert secrets.keychain_backend_usable() is False


def test_keychain_backend_is_not_usable_with_the_do_nothing_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from keyring.backends import fail

    monkeypatch.setattr(secrets.keyring, "get_keyring", lambda: fail.Keyring())

    assert secrets.keychain_backend_usable() is False


def test_keychain_backend_is_usable_with_a_real_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from keyring.backends.Windows import WinVaultKeyring

    monkeypatch.setattr(secrets.keyring, "get_keyring", lambda: WinVaultKeyring())

    assert secrets.keychain_backend_usable() is True


def test_keychain_backend_is_not_usable_when_probing_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _boom() -> object:
        raise RuntimeError("backend probe crashed")

    monkeypatch.setattr(secrets.keyring, "get_keyring", _boom)

    assert secrets.keychain_backend_usable() is False


# -- delete_secret --


def test_delete_secret_removes_from_keyring(fake_keyring: _FakeKeyring) -> None:
    stored = secrets.store_secret("custom-provider:deepseek", "sk-real-value")

    secrets.delete_secret(stored)

    with pytest.raises(RuntimeError):
        secrets.resolve_secret(stored)


def test_delete_secret_is_a_noop_for_a_plain_string(fake_keyring: _FakeKeyring) -> None:
    assert secrets.delete_secret("sk-plaintext") is None
    assert fake_keyring.deleted == []


def test_delete_secret_is_a_noop_for_none(fake_keyring: _FakeKeyring) -> None:
    assert secrets.delete_secret(None) is None
    assert fake_keyring.deleted == []


def test_delete_secret_is_a_noop_for_a_ref_when_the_keyring_package_is_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(secrets, "keyring", None)

    assert secrets.delete_secret({"keyring_ref": "custom-provider:deepseek"}) is None


def test_delete_secret_swallows_keyring_errors(failing_keyring: _AlwaysFailingKeyring) -> None:
    assert secrets.delete_secret({"keyring_ref": "whatever"}) is None
    # The delete was attempted and its error swallowed, not skipped.
    assert failing_keyring.delete_attempts == [(secrets.service_name(), "whatever")]


def test_a_copy_on_its_own_data_files_its_secrets_apart(
    fake_keyring: _FakeKeyring, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("COSCRIBE_APP_DATA_DIR")
    secrets.store_secret("custom-provider:deepseek", "installed-key")
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(tmp_path / "trial"))
    secrets.store_secret("custom-provider:deepseek", "trial-key")
    secrets.delete_secret({"keyring_ref": "custom-provider:deepseek"})

    assert fake_keyring.store == {("coscribe", "custom-provider:deepseek"): "installed-key"}


# -- .env-specific helpers --


def test_env_value_for_storage_and_display_round_trip(fake_keyring: _FakeKeyring) -> None:
    stored = secrets.env_value_for_storage("builtin-provider:ANTHROPIC_API_KEY", "sk-ant-real")

    assert stored.startswith(secrets.ENV_KEYRING_PREFIX)
    assert "sk-ant-real" not in stored
    assert secrets.env_resolve_secret_for_display(stored) == "sk-ant-real"


def test_env_value_for_storage_refuses_when_keyring_unavailable(
    failing_keyring: _AlwaysFailingKeyring,
) -> None:
    with pytest.raises(secrets.EnvSaveError):
        secrets.env_value_for_storage("builtin-provider:ANTHROPIC_API_KEY", "sk-ant-real")
    assert secrets.env_resolve_secret_for_display("sk-ant-real") == "sk-ant-real"


def test_env_resolve_secret_for_display_passthrough_for_non_sentinel() -> None:
    assert secrets.env_resolve_secret_for_display("sk-plain") == "sk-plain"
    assert secrets.env_resolve_secret_for_display(None) is None


def test_env_delete_secret_if_ref_cleans_up_keyring(fake_keyring: _FakeKeyring) -> None:
    stored = secrets.env_value_for_storage("builtin-provider:ANTHROPIC_API_KEY", "sk-ant-real")

    secrets.env_delete_secret_if_ref(stored)

    with pytest.raises(RuntimeError):
        secrets.env_resolve_secret_for_display(stored)


def test_env_delete_secret_if_ref_is_a_noop_for_plain_value(fake_keyring: _FakeKeyring) -> None:
    assert secrets.env_delete_secret_if_ref("sk-plain") is None
    assert secrets.env_delete_secret_if_ref(None) is None
    assert fake_keyring.deleted == []


def test_resolve_env_keyring_refs_replaces_sentinels_in_os_environ(
    fake_keyring: _FakeKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = secrets.env_value_for_storage("builtin-provider:ANTHROPIC_API_KEY", "sk-ant-real")
    monkeypatch.setenv("ANTHROPIC_API_KEY", stored)
    monkeypatch.setenv("UNRELATED_VAR", "plain-value")

    secrets.resolve_env_keyring_refs()

    assert os.environ["ANTHROPIC_API_KEY"] == "sk-ant-real"
    assert os.environ["UNRELATED_VAR"] == "plain-value"


def test_resolve_env_keyring_refs_keeps_an_empty_secret_empty(
    fake_keyring: _FakeKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = secrets.env_value_for_storage("builtin-provider:OPTIONAL_KEY", "")
    monkeypatch.setenv("OPTIONAL_KEY", stored)

    assert stored.startswith(secrets.ENV_KEYRING_PREFIX)
    ref = stored.removeprefix(secrets.ENV_KEYRING_PREFIX)
    assert ref.startswith("builtin-provider:OPTIONAL_KEY:")
    assert fake_keyring.store == {(secrets.service_name(), ref): ""}

    secrets.resolve_env_keyring_refs()

    assert os.environ["OPTIONAL_KEY"] == ""


# -- harden_file_permissions --


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
def test_harden_file_permissions_sets_owner_only_mode(tmp_path: Path) -> None:
    path = tmp_path / "providers.json"
    path.write_text("{}", encoding="utf-8")
    os.chmod(path, 0o644)

    secrets.harden_file_permissions(path)

    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode == 0o600


def test_harden_file_permissions_swallows_errors_for_a_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist.json"
    assert secrets.harden_file_permissions(missing) is None
    assert not missing.exists()


@pytest.mark.parametrize("outcome", ["published", "uncertain"])
def test_env_error_keeps_both_usable_entries(
    tmp_path: Path, fake_keyring: _FakeKeyring, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / ".env"
    key = "GEMINI_API_KEY"
    with secrets.edit_env() as update:
        update.provider(key, "original")
    old = update.changes[key]
    write = secrets.write_state_text

    def fail_after_write(path: Path, text: str, *, private: bool) -> None:
        write(path, text, private=private)
        if outcome == "uncertain":
            monkeypatch.setattr(secrets, "read_bytes_with_retry", unavailable)
        raise OSError("fixture")

    def unavailable(path: Path) -> bytes:
        raise OSError("fixture")

    monkeypatch.setattr(secrets, "write_state_text", fail_after_write)
    with pytest.raises(secrets.EnvSaveError):
        with secrets.edit_env() as replacement:
            replacement.provider(key, "replacement")
    marker = replacement.changes[key]
    assert marker and marker != old and marker in path.read_text(encoding="utf-8")
    assert secrets.env_resolve_secret_for_display(old) == "original"
    assert secrets.env_resolve_secret_for_display(marker) == "replacement"
    assert fake_keyring.deleted == []


def test_env_preserves_unrelated_text_and_rejects_stale_edits(
    tmp_path: Path, fake_keyring: _FakeKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / ".env"
    raw = b"# note\r\nOTHER='two\r\nlines'\r\nNAME=${OTHER}\r\n"
    path.write_bytes(raw)
    with secrets.edit_env() as update:
        update.changes["COSCRIBE_USER_NAME"] = "O'Brien"
    assert path.read_bytes().startswith(raw)
    with pytest.raises(secrets.EnvSaveError):
        with secrets.edit_env() as edit:
            assert edit.values["COSCRIBE_USER_NAME"] == "O'Brien"
            edit.provider("OPENAI_API_KEY", "new-key")
            path.write_bytes(raw)
    assert path.read_bytes() == raw and not fake_keyring.store
