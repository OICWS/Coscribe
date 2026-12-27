"""Global secrets the user adds in Settings > Secrets, and what each session
is allowed to use.

A secret is a name, a value and the hosts it may be sent to. The value goes
to the OS keychain and nowhere else; no API returns it, and a machine with no
keychain refuses to save one rather than fall back to a plaintext file (as
the provider and connector keys do), since these are meant to stay out of
reach. What the model gets to see of a secret is its name and hosts; the
value is put in place by coscribe at the moment a request is made.

The guarantee is that the model cannot SEE a value, not that it is defended
against code that goes digging: with no sandbox, a script runs as the same
user and could read the keychain itself.
"""

from __future__ import annotations

import base64
import json
import re
import threading
from collections.abc import Callable, Iterable
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..state_files import read_state, read_text_with_retry, write_state
from . import secrets as _secrets

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_HOST_LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"(\*\.)?{_HOST_LABEL}(\.{_HOST_LABEL})+")
MAX_HOSTS = 20
MIN_VALUE = 8
MAX_VALUE = 16384
MAX_VARIABLES = 100
MAX_VARIABLE_VALUE = 4096
MAX_USERNAME = 256

# A save can itself trigger a lookup of the still-published secret.
_LOCK = threading.RLock()


class SecretError(ValueError):
    """A request the store refuses, worded for the person who made it."""


class KeychainUnavailable(SecretError):
    pass


def keychain_available() -> bool:
    return _secrets.keychain_backend_usable()


def _ref(name: str) -> str:
    return f"secret:{name}"


def clean_hosts(hosts: Any) -> list[str]:
    if not isinstance(hosts, list) or not all(isinstance(h, str) for h in hosts):
        raise SecretError("hosts must be a list of host names.")
    cleaned: list[str] = []
    for host in hosts:
        host = host.strip().lower()
        if not _HOST.fullmatch(host):
            raise SecretError(
                f"{host!r} isn't a host name: give just the host, like api.example.com "
                "or *.example.com, with no https:// or path."
            )
        if host not in cleaned:
            cleaned.append(host)
    if not cleaned:
        raise SecretError("A secret needs at least one host it may be sent to.")
    if len(cleaned) > MAX_HOSTS:
        raise SecretError(f"At most {MAX_HOSTS} hosts per secret.")
    return cleaned


def host_allowed(pattern: str, host: str) -> bool:
    """Whether `host` is covered by `pattern` ("a.b.com" or "*.b.com", which
    covers subdomains but not b.com itself)."""
    host = host.lower()
    if pattern.startswith("*."):
        return host.endswith(pattern[1:]) and host != pattern[2:]
    return host == pattern


class SecretStore:
    """Names, hosts and keychain references in `secrets.json`; values in the
    keychain."""

    def __init__(self, state_dir: str | Path) -> None:
        self.path = Path(state_dir) / "secrets.json"
        self.state_dir = Path(state_dir)

    def _read(self, *, changing: bool = False) -> dict[str, dict[str, Any]]:
        return read_state(self.path, dict, changing=changing)

    def _write(self, data: dict[str, dict[str, Any]]) -> None:
        write_state(self.path, data, indent=2, private=True)

    def _reconcile_failed_save(
        self,
        name: str,
        value: str,
        before: dict[str, dict[str, Any]],
        replacement: dict[str, Any],
    ) -> None:
        # Cleanup can raise after the atomic replace. A failed read must not look like an
        # empty store here, so avoid the normal display fallback in read_state.
        _FORMS_CACHE.pop(str(self.path), None)
        try:
            try:
                current = json.loads(read_text_with_retry(self.path).removeprefix("\ufeff"))
            except FileNotFoundError:
                if self.path.exists():
                    return
                current = {}
            if current == before:
                _secrets.delete_secret(replacement["ref"])
            elif current == {**before, name: replacement}:
                if _secrets.resolve_secret(replacement["ref"]) == value:
                    _secrets.delete_secret((before.get(name) or {}).get("ref"))
        except (OSError, ValueError, RuntimeError):
            # Keep both entries when the file or keychain cannot confirm the outcome.
            return

    def entries(self) -> list[dict[str, Any]]:
        """Names, hosts and a login's user name, never values."""
        return [_public(name, entry) for name, entry in sorted(self._read().items())]

    def names(self) -> set[str]:
        return set(self._read())

    @staticmethod
    def blank_also(owner: str, values: Iterable[str]) -> None:
        """Have every `redactor` blank `values` too: keys kept like a secret but stored
        elsewhere (a connector's credentials, its sign-in tokens). Adds to what `owner` gave
        before, for the life of the process: a refreshed token's predecessor may still be
        echoed."""
        _blank_also(owner, values)

    def hosts_of(self, name: str) -> list[str] | None:
        entry = self._read().get(name)
        return None if entry is None else list(entry.get("hosts", []))

    def username_of(self, name: str) -> str:
        """A login's user name (decision 0064); empty for any other secret."""
        return str((self._read().get(name) or {}).get("username") or "")

    def save(
        self, name: str, value: str | None, hosts: Any, username: str | None = None
    ) -> dict[str, Any]:
        """Add a secret, or change an existing one's hosts and, when `value`
        is given, its value. A `username` makes it a login (decision 0064); an
        empty one makes it a plain secret again, and None keeps what it was."""
        if not NAME.fullmatch(name):
            raise SecretError(
                "A secret's name is letters, digits and underscores, not starting with a digit."
            )
        cleaned = clean_hosts(hosts)
        user = _clean_username(username)
        with _LOCK, ExitStack() as rollback:
            data = self._read(changing=True)
            entry = data.get(name)
            previous = (entry or {}).get("ref")
            if value is None:
                if entry is None:
                    raise SecretError("A new secret needs a value.")
                entry["hosts"] = cleaned
            else:
                if not isinstance(value, str) or not value:
                    raise SecretError("The value can't be empty.")
                if len(value) < MIN_VALUE:
                    raise SecretError(
                        f"A value is at least {MIN_VALUE} characters: a shorter one can't be told "
                        "from ordinary text, so it could not be kept out of what the model reads."
                    )
                if len(value) > MAX_VALUE:
                    raise SecretError(f"A value is at most {MAX_VALUE} characters.")
                if not keychain_available():
                    raise KeychainUnavailable(
                        "This computer has no keychain to keep a secret in, and secrets are "
                        "never written to a plain file. On Windows that is Credential Manager; "
                        "on Linux it needs a Secret Service such as GNOME Keyring."
                    )
                stored = _secrets.stage_secret(_ref(name), value, replacing=entry is not None)
                if stored is None:
                    raise KeychainUnavailable("The keychain refused to store this secret.")
                entry = {
                    **({"username": entry["username"]} if entry and entry.get("username") else {}),
                    "ref": stored,
                    "hosts": cleaned,
                    "created_at": (entry or {}).get("created_at") or datetime.now(UTC).isoformat(),
                }
            if user:
                entry["username"] = user
            elif user == "":
                entry.pop("username", None)
            if value is not None:
                rollback.callback(self._reconcile_failed_save, name, value, data.copy(), entry)
            data[name] = entry
            self._write(data)
            rollback.pop_all()
            if value is not None:
                _secrets.delete_secret(previous)
            # A value replaced within one timestamp tick of the last write
            # leaves the file's stamp as it was.
            _FORMS_CACHE.pop(str(self.path), None)
        return _public(name, entry)

    def resolve(self, name: str) -> str:
        """The value, for coscribe's own use at request time. Raises
        SecretError, naming the secret, when it can't be read back."""
        # A replacement must not retire this reference between selection and lookup.
        with _LOCK:
            entry = self._read().get(name)
            if entry is None:
                raise SecretError(f"There is no secret named {name}.")
            try:
                value = _secrets.resolve_secret(entry.get("ref"))
            except RuntimeError as exc:
                raise SecretError(
                    f"The secret {name} can't be read from the keychain ({exc}). "
                    "Enter it again in Settings > Secrets."
                ) from exc
        if value is None:
            raise SecretError(f"The secret {name} has no value. Enter it again in Settings.")
        return value

    def delete(self, name: str) -> bool:
        """Remove it, its keychain entry, and its place in every environment's
        list."""
        with _LOCK:
            data = self._read(changing=True)
            entry = data.pop(name, None)
            if entry is None:
                return False
            self._write(data)
            _secrets.delete_secret(entry.get("ref"))
            _FORMS_CACHE.pop(str(self.path), None)
        from .environments import Environments  # environments imports this module

        Environments(self.state_dir).detach_secret(name)
        return True


def _public(name: str, entry: dict[str, Any]) -> dict[str, Any]:
    shown = {"name": name, "hosts": entry.get("hosts", []), "created_at": entry.get("created_at")}
    if entry.get("username"):
        shown["username"] = entry["username"]
    return shown


def _clean_username(username: Any) -> str | None:
    if username is None:
        return None
    if not isinstance(username, str):
        raise SecretError("A user name is text.")
    username = username.strip()
    if len(username) > MAX_USERNAME or any(ord(c) < 32 for c in username):
        raise SecretError(f"A user name is one line of at most {MAX_USERNAME} characters.")
    return str(username)


class SessionEnvironments:
    """A conversation's plain variables (the model can see them) and the secrets it may use: its
    environment's (`environments.py`)."""

    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir)

    def get(self, thread_id: str | None) -> dict[str, Any]:
        from .environments import Environments  # environments imports this module

        env = Environments(self.state_dir).for_thread(thread_id)
        return {"variables": dict(env["variables"]), "secrets": list(env["secrets"])}


PLACEHOLDER = re.compile(r"\{\{secret:([A-Za-z_][A-Za-z0-9_]{0,63})\}\}")


def placeholders_in(text: str) -> set[str]:
    return set(PLACEHOLDER.findall(text))


def substitute(text: str, values: dict[str, str]) -> str:
    """`text` with each `{{secret:NAME}}` replaced by `values[NAME]`."""
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], text)


def _forms(value: str) -> set[str]:
    """The value as it might come back in a response: as is, URL-encoded,
    base64 (standard and URL-safe, padded or not), hex, and JSON-escaped."""
    raw = value.encode("utf-8")
    forms = {value, quote(value, safe=""), quote(value), raw.hex(), raw.hex().upper()}
    forms.add(json.dumps(value)[1:-1])
    for encoder in (base64.b64encode, base64.urlsafe_b64encode):
        encoded = encoder(raw).decode("ascii")
        forms.update({encoded, encoded.rstrip("=")})
    return {f for f in forms if len(f) >= MIN_VALUE}


_REDACTION_MARK = "[REDACTED SECRET]"
_FORMS_CACHE: dict[str, tuple[tuple[int, int, int], list[str]]] = {}
# Keys that are not in Settings > Secrets but are kept like one -- a connector's own env and
# header values, its sign-in tokens -- by owner, as their forms. They live only in this process,
# put here as each connection is prepared, since the files holding them are not under `state_dir`.
_OTHER_FORMS: dict[str, frozenset[str]] = {}
_other_version = 0
_AUTH_SCHEME = re.compile(r"(?i)(?:bearer|basic|token|bot)\s+(\S+)")


def _blank_also(owner: str, values: Iterable[str]) -> None:
    """`SecretStore.blank_also`. A header value such as `Bearer abc...` also has its token
    blanked on its own, as a server would echo the token, not the header."""
    global _other_version
    forms: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value:
            continue
        forms |= _forms(value)
        if scheme := _AUTH_SCHEME.fullmatch(value.strip()):
            forms |= _forms(scheme.group(1))
    if not forms:
        return
    with _LOCK:
        _OTHER_FORMS[owner] = _OTHER_FORMS.get(owner, frozenset()) | forms
        _other_version += 1


def _redaction_forms(state_dir: Path) -> list[str]:
    """Every stored secret's forms and those `blank_also` was given, longest first. Re-read
    when `secrets.json` changes, so a value added a moment ago is already covered."""
    path = state_dir / "secrets.json"
    try:
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size, _other_version)
    except OSError:
        stat = None
        stamp = (0, -1, _other_version)
    cached = _FORMS_CACHE.get(str(path))
    if cached is not None and cached[0] == stamp:
        return cached[1]
    forms: set[str] = set()
    if stat is not None:
        store = SecretStore(state_dir)
        for name in store.names():
            try:
                forms |= _forms(store.resolve(name))
            except SecretError:
                continue  # unreadable now, so it can't be in anything either
    with _LOCK:
        for other in _OTHER_FORMS.values():
            forms |= other
    ordered = sorted(forms, key=len, reverse=True)
    _FORMS_CACHE[str(path)] = (stamp, ordered)
    return ordered


def redactor(state_dir: str | Path) -> Callable[[str], str]:
    """A function that blanks every stored secret's value, and its common
    encodings, out of a text. Best effort: it cannot see a value the code
    that produced the text has transformed some other way."""
    directory = Path(state_dir)

    def redact(text: str) -> str:
        if not text:
            return text
        for form in _redaction_forms(directory):
            if form in text:
                text = str.replace(text, form, _REDACTION_MARK)
        return text

    return redact
