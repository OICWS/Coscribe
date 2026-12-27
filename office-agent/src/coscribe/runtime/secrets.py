"""Settings credentials in .env require a verified OS keychain write. Keep existing
plaintext and keychain references readable in place. JSON-backed stores still choose
their own fallback policy via store_secret.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from io import StringIO
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from dotenv.main import resolve_variables
from dotenv.parser import parse_stream

from ..state_files import read_bytes_with_retry, write_state_text

try:
    import keyring
    import keyring.errors
except ImportError:  # pragma: no cover -- keyring is a normal dependency,
    # but this keeps the module importable (falling back to plaintext
    # everywhere) if it's ever missing from an environment for some reason.
    keyring = None  # type: ignore[assignment]

SERVICE_NAME = "coscribe"


def service_name() -> str:
    """The keychain service the secrets are filed under. A copy started on its own data
    (`COSCRIBE_APP_DATA_DIR`) gets its own, because the refs are names like
    `custom-provider:<name>` that the installed copy uses too: sharing the service would let one
    overwrite or delete the other's key."""
    override = os.environ.get("COSCRIBE_APP_DATA_DIR")
    return f"{SERVICE_NAME}@{Path(override).resolve()}" if override else SERVICE_NAME


# Sentinel prefix for a keyring-backed value stored in `.env`, which (unlike
# providers.json/mcp.json) is flat KEY=value text and can't hold a
# {"keyring_ref": ...} dict directly.
ENV_KEYRING_PREFIX = "__coscribe_keyring__:"


def _keyring_available() -> bool:
    return keyring is not None


def keychain_backend_usable() -> bool:
    """A successful round trip alone cannot distinguish a plaintext file from a vault."""
    if not _keyring_available():
        return False
    try:
        from keyring.backends.chainer import ChainerBackend

        backend = keyring.get_keyring()
        backends = backend.backends if isinstance(backend, ChainerBackend) else [backend]
        return bool(backends) and all(
            type(item).__module__ in {
                "keyring.backends.Windows", "keyring.backends.SecretService",
                "keyring.backends.libsecret", "keyring.backends.kwallet", "keyring.backends.macOS",
            }
            for item in backends
        )
    except Exception:  # noqa: BLE001 -- a backend can fail while being discovered
        return False


def store_secret(ref: str, value: str) -> str | dict[str, str]:
    """Try to store `value` in the OS keychain under `ref`. Returns what
    the caller should persist in its place: {"keyring_ref": ref} on
    success, or `value` itself unchanged if keyring is unavailable or the
    call fails for any reason (the caller then writes it as plaintext and
    should call harden_file_permissions on the file)."""
    if not _keyring_available():
        return value
    try:
        keyring.set_password(service_name(), ref, value)
    except keyring.errors.KeyringError:
        return value
    return {"keyring_ref": ref}


def stage_secret(ref: str, value: str, *, replacing: bool) -> dict[str, str] | None:
    """Reserve and verify a separate keychain entry before publishing a Settings secret."""
    try:
        service = service_name()
        # A locked backend may report a missing entry. Never target the active slot
        # on replacement, even when the lookup would say it is empty.
        if replacing or keyring.get_password(service, ref) is not None:
            ref = f"{ref}:{uuid4().hex}"
            if keyring.get_password(service, ref) is not None:
                return None
    except Exception:  # noqa: BLE001 -- backend errors can contain credentials
        return None

    staged = {"keyring_ref": ref}
    try:
        if store_secret(ref, value) == staged and resolve_secret(staged) == value:
            return staged
    except Exception:  # noqa: BLE001 -- even a failed write may have stored the value
        pass
    delete_secret(staged)
    return None


def resolve_secret(stored: str | dict[str, Any] | None) -> str | None:
    """Resolve a value previously returned by store_secret (or a legacy
    plain string already on disk) back to the real secret. None-safe."""
    if stored is None:
        return None
    if isinstance(stored, str):
        return stored
    ref = stored.get("keyring_ref")
    if ref is None:
        return None
    if not _keyring_available():
        raise RuntimeError(
            f"Secret {ref!r} was stored in the OS keychain, but keyring is not "
            "available in this environment -- re-enter it via Settings."
        )
    try:
        value = keyring.get_password(service_name(), ref)
    except Exception:  # noqa: BLE001 -- backend diagnostics can contain the secret
        raise RuntimeError(
            f"Secret {ref!r} could not be read back from the OS keychain "
            "-- re-enter it via Settings."
        ) from None
    if value is None:
        raise RuntimeError(
            f"Secret {ref!r} was expected in the OS keychain but is missing -- "
            "re-enter it via Settings."
        )
    return value


def delete_secret(stored: str | dict[str, Any] | None) -> None:
    """Best-effort keyring cleanup when a provider/server/token is removed
    -- a no-op for a plain string (nothing was ever stored in keyring for
    it) or if keyring itself is unavailable. Never raises: a failed
    cleanup shouldn't block the caller's own removal from succeeding."""
    if not isinstance(stored, dict):
        return
    ref = stored.get("keyring_ref")
    if ref is None or not _keyring_available():
        return
    try:
        keyring.delete_password(service_name(), ref)
    except Exception:  # noqa: BLE001 -- cleanup must not undo a committed change
        pass


def harden_file_permissions(path: Path) -> None:
    """chmod 0o600 (owner read/write only) -- best-effort defense in
    depth, called after every write to a secret-bearing file regardless of
    whether keyring is in play (a keyring-unavailable fallback still needs
    this, and a keyring-available file may still hold non-secret
    structural data worth restricting anyway)."""
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


class EnvSaveError(Exception):
    """An update to the selected settings file could not be confirmed."""


def env_value_for_storage(ref: str, value: str) -> str:
    # Even a first save in this folder can share a keychain with another project.
    staged = stage_secret(ref, value, replacing=True) if keychain_backend_usable() else None
    if staged is None:
        raise EnvSaveError("Could not save the credential to the system keychain.")
    return ENV_KEYRING_PREFIX + staged["keyring_ref"]


def env_delete_secret_if_ref(value: str | None) -> None:
    """Roll back only a fresh, unpublished reference. Published ones may be shared."""
    if value is not None and value.startswith(ENV_KEYRING_PREFIX):
        delete_secret({"keyring_ref": value[len(ENV_KEYRING_PREFIX) :]})


def env_resolve_secret_for_display(value: str | None) -> str | None:
    """`.env`-specific counterpart to resolve_secret: unlike
    providers.json/mcp.json (where a keyring ref is a {"keyring_ref": ...}
    dict, distinguishable from a plain string on sight), a value read back
    from `.env` is always a string -- resolve_secret alone can't tell a
    real plaintext value apart from a `.env` sentinel string, since both
    are plain strs. This unwraps the sentinel first; a non-sentinel value
    (real plaintext, or None) passes through unchanged."""
    if value is None or not value.startswith(ENV_KEYRING_PREFIX):
        return value
    return resolve_secret({"keyring_ref": value[len(ENV_KEYRING_PREFIX) :]})


def resolve_env_keyring_refs() -> None:
    """Startup pass: for every os.environ value that's a `.env`-sentinel
    (see env_value_for_storage), replace it in os.environ with the real
    resolved secret -- so every downstream `os.getenv("ANTHROPIC_API_KEY")`
    call (inside the anthropic/openai/google-genai SDKs themselves,
    unmodified) sees the real value, never the sentinel. Call once, right
    after load_dotenv(...), in cli.py's _load_settings() and web/app.py's
    create_app_lg startup -- the same point .env already gets loaded into
    the real process environment today. The agent's script and command tools
    therefore never start a child with os.environ (tools/exec/env_allowlist.py);
    the commands Codex runs in the code module are held to the same in part 2 of
    issue #667."""
    for key, value in list(os.environ.items()):
        if not value.startswith(ENV_KEYRING_PREFIX):
            continue
        os.environ[key] = env_resolve_secret_for_display(value) or ""


_ENV_LOCK = RLock()


class EnvUpdate:
    """Changes to one settings snapshot, including any newly staged credentials."""

    def __init__(self, original: str, rollback: ExitStack) -> None:
        self._rollback = rollback
        self._original = original
        self._lines = list(parse_stream(StringIO(original)))
        if any(line.error for line in self._lines):
            raise EnvSaveError("Could not read the settings file.")
        self.values = {line.key: line.value for line in self._lines if line.key is not None}
        self.changes: dict[str, str | None] = {}

    def resolved_values(self) -> dict[str, str | None]:
        """Compare against what dotenv_values displays, without changing the stored text."""
        # Interpolation depends on file order, including repeated keys.
        pairs = ((line.key, line.value) for line in self._lines if line.key is not None)
        return dict(resolve_variables(pairs, override=True))

    def stage(self, ref: str, value: str) -> str:
        marker = env_value_for_storage(ref, value)
        self._rollback.callback(env_delete_secret_if_ref, marker)
        return marker

    def provider(self, key: str, value: str) -> None:
        if "\x00" in value:
            raise EnvSaveError("The provider key cannot be used in the environment.")
        if not value:
            self.changes[key] = ""
            return
        try:
            previous = env_resolve_secret_for_display(self.values.get(key))
        except RuntimeError:
            # An unreadable entry cannot confirm equality. An explicit replacement
            # can still be verified in a fresh slot without disturbing the old one.
            previous = None
        if previous != value:
            self.changes[key] = self.stage(f"builtin-provider:{key}", value)

    def render(self) -> str:
        # Preserve the original spelling of unrelated lines, including multiline values
        # and interpolation. Never serialize values taken from the running environment.
        pending = {
            k: v for k, v in self.changes.items()
            if v != self.values.get(k) or (k in self.values and v is None)
        }
        if not pending:
            return self._original
        parts = ["\ufeff"] if self._original.startswith("\ufeff") else []
        for line in self._lines:
            if line.key is None or line.key not in pending:
                parts.append(line.original.string)
            else:
                parts.append(_assignment(line.key, pending[line.key]))
        for key, value in pending.items():
            if key not in self.values and value is not None:
                if parts and not parts[-1].endswith(("\r", "\n")):
                    parts.append("\n")
                parts.append(_assignment(key, value))
        return "".join(parts)


def _assignment(key: str, value: str | None) -> str:
    if value is None:
        return ""
    quoted = value.translate(str.maketrans({"\\": "\\\\", "'": "\\'"}))
    return f"{key}='{quoted}'\n"


def _snapshot(path: Path) -> bytes | None:
    try:
        return read_bytes_with_retry(path)
    except FileNotFoundError:
        return None


def _settings_path() -> Path:
    from .dotenv_file import dotenv_path

    # Keep the existing first save local when neither file exists. An existing
    # app-data file must never be shadowed by starting a new project file.
    path = dotenv_path()
    return (path if path.exists() else Path(".env")).absolute()


@contextmanager
def edit_env() -> Iterator[EnvUpdate]:
    """Publish all accepted settings together. Only unpublished staging is disposable."""
    with _ENV_LOCK, ExitStack() as rollback:
        try:
            path = _settings_path()
            before = _snapshot(path)
            original = (before or b"").decode("utf-8")
            update = EnvUpdate(original, rollback)
            yield update
            text = update.render()
            if _settings_path() != path or _snapshot(path) != before:
                raise EnvSaveError("Settings changed while saving. Please try again.")
            if text == original:
                return
            staged = rollback.pop_all()
            try:
                write_state_text(path, text, private=True)
            except OSError:
                # Cleanup may fail after replace. An unreadable or different file could
                # already name our new entries, so require proof before discarding them.
                if _snapshot(path) == before:
                    staged.close()
                raise
            if _snapshot(path) != text.encode("utf-8"):
                raise EnvSaveError("Could not verify the saved settings.")
        except (OSError, UnicodeError, RuntimeError):
            raise EnvSaveError("Could not save settings. Check the file and keychain.") from None
