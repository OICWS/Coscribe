"""Synthetic public-release checks: no real account or network access."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from coscribe.web.routes.settings import updates


def release(tag: str, *, prerelease: bool = False, draft: bool = False, notes: str = ""):
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "body": notes}


@pytest.mark.parametrize(
    "current,rows,expected",
    [
        ("1.2.3", [release("1.2.3"), release("v1.2.2")], None),
        ("1.2.3", [release("v1.2.4-beta.1", prerelease=True)], None),
        ("1.2.3", [release("v1.2.4-beta.1")], None),
        ("1.2.3", [release("v1.2.4", prerelease=True)], None),
        ("1.2.3", [release("beta", prerelease=True, notes="Beta Version 9.9.9")], None),
        ("1.2.3", [release("1.2.4", draft=True)], None),
        ("1.2.3", [release("v1.2.4"), release("v1.10.0")], "1.10.0"),
        ("1.2.3-beta.2", [release("v1.2.3-beta.10", prerelease=True)], None),
        ("1.2.3-beta.2", [release("v1.2.3")], None),
        ("1.2.3", [release("v01.3.4"), release("2.0.0/elsewhere"), {}], None),
        ("beta", [release("9.9.9")], None),
    ],
)
def test_select_newer_ordered_release(current: str, rows: list[Any], expected: str | None):
    found = updates.newest_release(current, rows)
    assert (found["version"] if found else None) == expected


def test_notes_are_bounded_and_the_link_is_the_fixed_project_release_page():
    item = release("v1.2.4", notes="<b>plain text</b>" * 100)
    item["html_url"] = "https://example.invalid/not-the-project"
    found = updates.newest_release("1.2.3", [item])
    assert found == {
        "version": "1.2.4",
        "tag": "v1.2.4",
        "notes": item["body"][:400],
        "url": "https://github.com/OICWS/Coscribe/releases/tag/v1.2.4",
    }


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    env = tmp_path / ".env"
    monkeypatch.setattr(updates, "_PACKAGED_DESKTOP", True)
    monkeypatch.setattr(updates, "dotenv_path", lambda: env)
    monkeypatch.setattr(updates, "__version__", "1.2.3")
    monkeypatch.setattr(updates, "__desktop_update_channel__", "stable")
    monkeypatch.setattr(updates, "_DESKTOP_UPDATE_VERSION", "1.2.3")
    return env


async def test_default_on_one_fetch_and_disabled_switch_before_any_fetch(
    desktop: Path, monkeypatch: pytest.MonkeyPatch
):
    seen = 0

    async def fetch():
        nonlocal seen
        seen += 1
        return [release("v1.2.4")]

    monkeypatch.setattr(updates, "_fetch_releases", fetch)
    check = updates.ReleaseCheck()
    desktop.write_text("COSCRIBE_UPDATE_CHECK=false\n", encoding="utf-8")
    assert await check.status() == {"enabled": False, "update": None}
    assert seen == 0
    desktop.write_text("", encoding="utf-8")
    a, b = await asyncio.gather(check.status(), check.status())
    assert a == b and a["enabled"] and a["update"]["version"] == "1.2.4"
    assert seen == 1
    desktop.write_text("COSCRIBE_UPDATE_CHECK=false\n", encoding="utf-8")
    assert await check.status() == {"enabled": False, "update": None}
    assert seen == 1


async def test_standalone_server_does_not_check(desktop: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(updates, "_PACKAGED_DESKTOP", False)

    async def forbidden():
        raise AssertionError("release check must not run")

    monkeypatch.setattr(updates, "_fetch_releases", forbidden)
    assert await updates.ReleaseCheck().status() == {"enabled": False, "update": None}


@pytest.mark.parametrize("problem", ["offline", "slow", "broken"])
async def test_offline_slow_or_broken_metadata_is_silent(
    desktop: Path, monkeypatch: pytest.MonkeyPatch, problem: str
):
    calls = 0

    async def fetch():
        nonlocal calls
        calls += 1
        if problem == "offline":
            raise httpx.ConnectError("synthetic offline")
        if problem == "slow":
            await asyncio.Event().wait()
        raise ValueError("synthetic malformed response")

    monkeypatch.setattr(updates, "_fetch_releases", fetch)
    monkeypatch.setattr(updates, "_TIMEOUT", 0.01)
    check = updates.ReleaseCheck()
    assert await check.status() == {"enabled": True, "update": None}
    assert await check.status() == {"enabled": True, "update": None}
    assert calls == 1


async def test_public_request_is_fixed_bounded_and_uses_saved_proxy(
    monkeypatch: pytest.MonkeyPatch,
):
    options = []
    requests = []
    urls = []
    original = httpx.AsyncClient

    def proxy(url: str):
        urls.append(url)
        return "http://synthetic-proxy.invalid:8080"

    def respond(request: httpx.Request):
        requests.append(request)
        return httpx.Response(200, json=[release("v1.2.4")])

    def client(**kwargs):
        options.append(kwargs)
        # Mock the actual HTTP request without contacting even the synthetic proxy.
        return original(transport=httpx.MockTransport(respond), trust_env=False)

    monkeypatch.setattr(updates, "configured_proxy", proxy)
    monkeypatch.setattr(updates.httpx, "AsyncClient", client)
    rows = await updates._fetch_releases()
    assert rows == [release("v1.2.4")]
    fixed = "https://api.github.com/repos/OICWS/Coscribe/releases?per_page=100"
    assert urls == [fixed]
    assert options == [
        {
            "proxy": "http://synthetic-proxy.invalid:8080",
            "trust_env": False,
            "follow_redirects": False,
            "timeout": 5.0,
        }
    ]
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "GET" and str(request.url) == fixed
    assert request.content == b""
    assert request.headers["user-agent"] == "Coscribe"
    assert request.headers["accept"] == "application/vnd.github+json"
    assert not any(key in request.headers for key in ("authorization", "cookie", "referer"))


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"x" * (256 * 1024 + 1)),
        httpx.Response(302, headers={"location": "https://example.invalid/redirect"}),
        httpx.Response(200, content=b"not json"),
    ],
)
async def test_large_redirect_or_broken_http_reply_is_silent(
    desktop: Path, monkeypatch: pytest.MonkeyPatch, response: httpx.Response
):
    original = httpx.AsyncClient

    def client(**kwargs):
        return original(
            transport=httpx.MockTransport(lambda request: response),
            trust_env=False,
            follow_redirects=kwargs["follow_redirects"],
        )

    monkeypatch.setattr(updates.httpx, "AsyncClient", client)
    monkeypatch.setattr(updates, "configured_proxy", lambda url: None)
    assert await updates.ReleaseCheck().status() == {"enabled": True, "update": None}


async def test_switch_off_during_request_discards_pending_result(
    desktop: Path, monkeypatch: pytest.MonkeyPatch
):
    started = asyncio.Event()
    finished = asyncio.Event()

    async def fetch():
        started.set()
        await finished.wait()
        return [release("v1.2.4")]

    monkeypatch.setattr(updates, "_fetch_releases", fetch)
    check = updates.ReleaseCheck()
    pending = asyncio.create_task(check.status())
    await started.wait()
    desktop.write_text("COSCRIBE_UPDATE_CHECK=false\n", encoding="utf-8")
    finished.set()
    assert await pending == {"enabled": False, "update": None}
    assert check.update is None


def test_settings_switch_is_saved_and_validated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from tests.web.helpers import FakeToolCallingChatModel, _client_lg

    monkeypatch.chdir(tmp_path)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get("/api/config").json()["COSCRIBE_UPDATE_CHECK"] is None
        rejected = client.post(
            "/api/config", json={"updates": {"COSCRIBE_UPDATE_CHECK": "invalid"}}
        )
        assert rejected.status_code == 200
        assert "COSCRIBE_UPDATE_CHECK" in rejected.json()["rejected"]
        saved = client.post("/api/config", json={"updates": {"COSCRIBE_UPDATE_CHECK": "false"}})
        assert saved.status_code == 200
        assert "COSCRIBE_UPDATE_CHECK" not in saved.json()["rejected"]
        assert client.get("/api/config").json()["COSCRIBE_UPDATE_CHECK"] == "false"


def test_packaged_default_checks_the_actual_local_route_with_stub(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from tests.web.helpers import FakeToolCallingChatModel, _client_lg

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(updates, "_PACKAGED_DESKTOP", True)
    monkeypatch.setattr(updates, "__version__", "1.2.3")
    monkeypatch.setattr(updates, "__desktop_update_channel__", "stable")
    monkeypatch.setattr(updates, "_DESKTOP_UPDATE_VERSION", "1.2.3")
    calls = 0

    async def fetch():
        nonlocal calls
        calls += 1
        return [release("v1.2.4")]

    monkeypatch.setattr(updates, "_fetch_releases", fetch)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        first = client.get("/api/app-update").json()
        assert first["enabled"] is True and first["update"]["version"] == "1.2.4"
        assert client.get("/api/app-update").json() == first
        assert calls == 1
        assert (
            client.post(
                "/api/config", json={"updates": {"COSCRIBE_UPDATE_CHECK": "false"}}
            ).status_code
            == 200
        )
        assert client.get("/api/app-update").json() == {"enabled": False, "update": None}
        assert calls == 1


@pytest.mark.parametrize(
    "contents, enabled",
    [
        (None, True),
        ("", True),
        ("# comment\nOTHER='synthetic\nvalue'\n", True),
        ("COSCRIBE_UPDATE_CHECK=true\n", True),
        ("COSCRIBE_UPDATE_CHECK='true'\n", True),
        ("COSCRIBE_UPDATE_CHECK=false\n", False),
        ("COSCRIBE_UPDATE_CHECK=\n", False),
        ("COSCRIBE_UPDATE_CHECK\n", False),
        ("COSCRIBE_UPDATE_CHECK='true\n", False),
        ("COSCRIBE_UPDATE_CHECK=maybe\n", False),
        ("COSCRIBE_UPDATE_CHECK=false\nCOSCRIBE_UPDATE_CHECK=true\n", False),
        ("not an env assignment\n", False),
        ("OTHER='unterminated\n", False),
        (b"broken\xff", False),
    ],
)
async def test_saved_update_switch_is_conservative(
    desktop: Path, monkeypatch: pytest.MonkeyPatch, contents: str | bytes | None, enabled: bool
):
    calls = 0

    async def fetch():
        nonlocal calls
        calls += 1
        return [release("v1.2.4")]

    if isinstance(contents, bytes):
        desktop.write_bytes(contents)
    elif contents is not None:
        desktop.write_text(contents, encoding="utf-8")
    monkeypatch.setattr(updates, "_fetch_releases", fetch)
    result = await updates.ReleaseCheck().status()
    assert result["enabled"] is enabled
    assert calls == int(enabled)
    assert (result["update"] is not None) is enabled


async def test_existing_nonfile_or_read_failure_never_checks(
    desktop: Path, monkeypatch: pytest.MonkeyPatch
):
    async def forbidden():
        raise AssertionError("bad config must not trigger metadata")

    monkeypatch.setattr(updates, "_fetch_releases", forbidden)
    desktop.mkdir()
    assert await updates.ReleaseCheck().status() == {"enabled": False, "update": None}
    desktop.rmdir()
    desktop.write_text("COSCRIBE_UPDATE_CHECK=false\n", encoding="utf-8")
    original = Path.open

    def denied(path, *args, **kwargs):
        if path == desktop:
            raise PermissionError("synthetic unreadable file")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    assert await updates.ReleaseCheck().status() == {"enabled": False, "update": None}


async def test_damaged_config_during_pending_request_discards_result(
    desktop: Path, monkeypatch: pytest.MonkeyPatch
):
    started = asyncio.Event()
    complete = asyncio.Event()

    async def fetch():
        started.set()
        await complete.wait()
        return [release("v1.2.4")]

    monkeypatch.setattr(updates, "_fetch_releases", fetch)
    desktop.write_text("COSCRIBE_UPDATE_CHECK=true\n", encoding="utf-8")
    check = updates.ReleaseCheck()
    pending = asyncio.create_task(check.status())
    await started.wait()
    desktop.unlink()
    desktop.mkdir()
    complete.set()
    assert await pending == {"enabled": False, "update": None}
    assert check.update is None


@pytest.mark.parametrize(
    "embedded, channel, desktop_version",
    [
        ("0.1.0", "unknown", "0.1.0"),
        ("0.1.0", "unknown", None),
        ("1.2.3", "unknown", "1.2.3"),
        ("1.2.3-beta.1", "unknown", "1.2.3-beta.1"),
        ("1.2.3-beta.1", "stable", "1.2.3-beta.1"),
        ("1.2.3", "stable", "1.2.2"),
        ("1.2.3", "stable", None),
    ],
)
async def test_unknown_preview_or_mismatched_bundle_keeps_preference_but_never_checks(
    desktop: Path,
    monkeypatch: pytest.MonkeyPatch,
    embedded: str,
    channel: str,
    desktop_version: str | None,
):
    monkeypatch.setattr(updates, "__version__", embedded)
    monkeypatch.setattr(updates, "__desktop_update_channel__", channel)
    if desktop_version is None:
        monkeypatch.setattr(updates, "_DESKTOP_UPDATE_VERSION", None)
    else:
        monkeypatch.setattr(updates, "_DESKTOP_UPDATE_VERSION", desktop_version)

    async def forbidden():
        raise AssertionError("unknown bundle must not fetch")

    monkeypatch.setattr(updates, "_fetch_releases", forbidden)
    check = updates.ReleaseCheck()
    assert await check.status() == {"enabled": True, "update": None}
    desktop.write_text("COSCRIBE_UPDATE_CHECK=false\n", encoding="utf-8")
    assert await check.status() == {"enabled": False, "update": None}


async def test_explicit_stable_releases_only_and_no_stable_release_is_quiet(
    desktop: Path, monkeypatch: pytest.MonkeyPatch
):
    legacy = {**release("beta", prerelease=True), "name": "Beta Version 0.1.0"}
    no_stable = [
        legacy,
        release("v2.0.0-beta.1", prerelease=True),
        release("v3.0.0-beta.1"),
        release("9.9.9", draft=True),
        release("1.2.3"),
        release("1.2.2"),
    ]
    rows = no_stable

    async def fetch():
        return rows

    monkeypatch.setattr(updates, "_fetch_releases", fetch)
    assert await updates.ReleaseCheck().status() == {"enabled": True, "update": None}
    rows = [*no_stable, release("v1.2.4")]
    selected = await updates.ReleaseCheck().status()
    assert selected["update"]["version"] == "1.2.4"


def test_actual_legacy_packaged_route_preserves_preference_without_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from tests.web.helpers import FakeToolCallingChatModel, _client_lg

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(updates, "_PACKAGED_DESKTOP", True)
    monkeypatch.setattr(updates, "_DESKTOP_UPDATE_VERSION", None)
    monkeypatch.setattr(updates, "__desktop_update_channel__", "unknown")
    monkeypatch.setattr(updates, "__version__", "0.1.0")

    async def forbidden():
        raise AssertionError("legacy build must not fetch")

    monkeypatch.setattr(updates, "_fetch_releases", forbidden)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get("/api/app-update").json() == {"enabled": True, "update": None}
        assert (
            client.post(
                "/api/config", json={"updates": {"COSCRIBE_UPDATE_CHECK": "false"}}
            ).status_code
            == 200
        )
        assert client.get("/api/app-update").json() == {"enabled": False, "update": None}


async def test_editable_dotenv_cannot_supply_desktop_launcher_identity(
    desktop: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(updates, "_DESKTOP_UPDATE_VERSION", None)
    # prepare_env(overrides) can load these into os.environ, but they were
    # not delivered by the independently verified desktop launcher.
    desktop.write_text(
        "COSCRIBE_UPDATE_CHECK=true\nCOSCRIBE_DESKTOP_UPDATES=1\nCOSCRIBE_DESKTOP_UPDATE_VERSION=1.2.3\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("COSCRIBE_DESKTOP_UPDATES", "1")
    monkeypatch.setenv("COSCRIBE_DESKTOP_UPDATE_VERSION", "1.2.3")

    async def forbidden():
        raise AssertionError("editable config is not build provenance")

    monkeypatch.setattr(updates, "_fetch_releases", forbidden)
    assert await updates.ReleaseCheck().status() == {"enabled": True, "update": None}
    monkeypatch.setattr(updates, "_PACKAGED_DESKTOP", False)
    assert await updates.ReleaseCheck().status() == {"enabled": False, "update": None}
