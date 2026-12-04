"""A saved login (decision 0064): a secret with a user name, whose password browser_type puts in
only through the desktop app, for the login's own hosts; no other browser tool takes one."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from coscribe.runtime import SecretError, SecretStore, secrets
from coscribe.tools.web.browser import build_browser_tools
from coscribe.tools.web.http_request import build_http_tools
from tests.environment_helpers import in_environment

from .test_browser_tool import _FakeHost
from .test_http_request import _FakeKeyring

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def keychain(monkeypatch: pytest.MonkeyPatch) -> _FakeKeyring:
    fake = _FakeKeyring()
    monkeypatch.setattr(secrets, "keyring", fake)
    monkeypatch.setattr(secrets, "keychain_backend_usable", lambda: True)
    return fake


def _setup(tmp_path: Path) -> tuple[_FakeHost, dict[str, Any]]:
    store = SecretStore(tmp_path)
    store.save("OA_LOGIN", PASSWORD, ["oa.example.com"], username="collins")
    store.save("API_KEY", "sk-live-abcdef123456", ["api.example.com"])
    in_environment(tmp_path, "t1", secrets=["OA_LOGIN", "API_KEY"])
    host = _FakeHost({"type_secret": {"element": "Password"}})
    tools = {t.__name__: t for t in build_browser_tools("t1", host, state_dir=tmp_path)}
    return host, tools


def test_a_login_keeps_its_user_name_until_it_is_cleared(tmp_path: Path) -> None:
    store = SecretStore(tmp_path)

    saved = store.save("OA_LOGIN", PASSWORD, ["oa.example.com"], username="  collins ")
    store.save("OA_LOGIN", None, ["oa.example.com", "sso.example.com"])
    kept = store.username_of("OA_LOGIN")
    store.save("OA_LOGIN", "another-password", ["oa.example.com"])
    kept_on_new_value = store.username_of("OA_LOGIN")
    store.save("OA_LOGIN", None, ["oa.example.com"], username="")

    assert saved["username"] == "collins"
    assert kept == kept_on_new_value == "collins"
    assert store.username_of("OA_LOGIN") == ""
    assert "username" not in store.entries()[0]
    assert PASSWORD not in (tmp_path / "secrets.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("username", ["a\nb", "x" * 257, 5])
def test_a_user_name_is_one_short_line_of_text(tmp_path: Path, username: Any) -> None:
    with pytest.raises(SecretError):
        SecretStore(tmp_path).save("OA_LOGIN", PASSWORD, ["oa.example.com"], username=username)


def test_list_secrets_shows_a_logins_user_name_never_its_password(tmp_path: Path) -> None:
    _setup(tmp_path)
    tools = {fn.__name__: fn for fn in build_http_tools(tmp_path, "t1")}

    listed = tools["list_secrets"]()

    assert listed == [
        {"name": "OA_LOGIN", "hosts": ["oa.example.com"], "username": "collins"},
        {"name": "API_KEY", "hosts": ["api.example.com"]},
    ]
    assert PASSWORD not in json.dumps(listed)


def test_browser_type_hands_the_password_and_its_hosts_to_the_desktop_app(
    tmp_path: Path,
) -> None:
    host, tools = _setup(tmp_path)

    said = tools["browser_type"]("e7", "{{secret:OA_LOGIN}}", submit=True)

    [(action, args, thread)] = host.calls
    assert (action, thread) == ("type_secret", "t1")
    assert args["secret"] == {"name": "OA_LOGIN", "value": PASSWORD, "hosts": ["oa.example.com"]}
    assert "text" not in args and args["submit"] is True
    assert said.startswith("Typed the secret OA_LOGIN into Password.")
    assert PASSWORD not in said


@pytest.mark.parametrize(
    ("text", "refused"),
    [
        ("pw: {{secret:OA_LOGIN}}", "whole text"),
        ("{{secret:API_KEY}}", "isn't a saved login"),
        ("{{secret:NOPE}}", "isn't one of this conversation's"),
    ],
)
def test_browser_type_refuses_a_secret_it_cant_type(
    tmp_path: Path, text: str, refused: str
) -> None:
    host, tools = _setup(tmp_path)

    with pytest.raises(SecretError, match=refused):
        tools["browser_type"]("e7", text)

    assert host.calls == []


def test_a_browser_without_the_secrets_types_none(tmp_path: Path) -> None:
    _setup(tmp_path)
    host = _FakeHost({})
    tools = {t.__name__: t for t in build_browser_tools("t1", host)}

    with pytest.raises(SecretError, match="can't be typed"):
        tools["browser_type"]("e7", "{{secret:OA_LOGIN}}")

    assert host.calls == []


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("browser_fill_form", {"fields": [{"ref": "e7", "text": "{{secret:OA_LOGIN}}"}]}),
        ("browser_steps", {"steps": [{"type": "e7", "text": "{{secret:OA_LOGIN}}"}]}),
        ("browser_evaluate", {"expression": "'{{secret:OA_LOGIN}}'"}),
        ("browser_navigate", {"url": "https://oa.example.com/?p={{secret:OA_LOGIN}}"}),
        ("browser_type", {"ref": "{{secret:OA_LOGIN}}", "text": "{{secret:OA_LOGIN}}"}),
    ],
)
def test_no_other_browser_tool_takes_a_secret(
    tmp_path: Path, tool: str, args: dict[str, Any]
) -> None:
    host, tools = _setup(tmp_path)

    with pytest.raises(SecretError, match="only by browser_type"):
        tools[tool](**args)

    assert host.calls == []
