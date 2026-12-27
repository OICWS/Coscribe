import os
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from coscribe.runtime import secret_store
from coscribe.tools import _office_com

# The flaky-test policy (tests/flaky_policy.py): the hooks and the quarantine fixture
# register by being names in this module.
from .flaky_policy import (  # noqa: F401
    _quarantine,
    pytest_collection_modifyitems,
    pytest_runtest_logreport,
    pytest_terminal_summary,
)


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_protocol() -> Iterator[None]:
    # App startup loads its .env into the process, and settings routes can change it live.
    # Mutmut can rerun the same tests in a different order in one process.
    original = os.environ.copy()
    try:
        yield
    finally:
        for name in os.environ.keys() - original:
            del os.environ[name]
        for name, value in original.items():
            if os.environ.get(name) != value:
                os.environ[name] = value


@pytest.fixture(autouse=True)
def _no_carried_over_blanking(monkeypatch: pytest.MonkeyPatch) -> None:
    """What a connector's credentials or sign-in tokens add to the redaction lives for the
    process (`SecretStore.blank_also`); each test starts without what an earlier one connected,
    so no result depends on the order tests run in."""
    monkeypatch.setattr(secret_store, "_OTHER_FORMS", {})
    monkeypatch.setattr(secret_store, "_FORMS_CACHE", {})


@pytest.fixture(autouse=True)
def _isolate_inbox_listeners() -> Iterator[None]:
    """Separate state folders can reuse a thread ID, but inbox listeners are keyed by ID alone."""
    from coscribe.tools.bookkeeping import conversations

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(conversations, "_LISTENERS", {})
        yield


@pytest.fixture
def workbook_rebuild(monkeypatch: pytest.MonkeyPatch) -> None:
    """Send every workbook edit through openpyxl, the way an uncertain one is saved."""
    from coscribe.tools.office.xlsx import build

    monkeypatch.setattr(build, "_patch", lambda *_: None)
    monkeypatch.setattr(build, "_patch_objects", lambda *_: None)


@pytest.fixture
def no_rebuild(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail when an edit of a workbook goes through openpyxl."""
    from coscribe.tools.office.xlsx import build

    def rebuilt(*_: object, **__: object) -> None:
        pytest.fail("the whole workbook was rebuilt")

    monkeypatch.setattr(build, "_save", rebuilt)


@pytest.fixture(autouse=True)
def _allowed_folders_in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Adding to Settings' Allowed folders writes the `.env` the server reads from its working
    directory; a test's goes to its own folder, not the checkout's."""
    from coscribe.conversation import folder_access

    monkeypatch.setattr(folder_access, "ENV_FILE", tmp_path / ".env")


@pytest.fixture(autouse=True)
def _app_data_in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A test that loads `.env` from a folder without one falls back to the app-data folder; on a
    machine with Coscribe installed that is the person's own, with their keys and settings in it."""
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(tmp_path / "app-data"))


@pytest.fixture(autouse=True)
def _no_real_keychain() -> Iterator[None]:
    """No test writes to the Windows Credential Manager of the machine it runs on: on the CI
    runner, entries written there were sometimes missing when read back, failing tests that only
    meant to store a key. Linux CI has no keychain service, so this gives Windows the same
    do-nothing backend; a test of the keychain itself installs a fake on top. The real-Windows
    checks (`COSCRIBE_WINDOWS_REAL=1`) keep the real one."""
    if sys.platform != "win32" or os.environ.get("COSCRIBE_WINDOWS_REAL") == "1":
        yield
        return
    import keyring
    from keyring.backends import fail

    real = keyring.get_keyring()
    keyring.set_keyring(fail.Keyring())
    try:
        yield
    finally:
        keyring.set_keyring(real)


@pytest.fixture(autouse=True)
def _no_office_program(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """No test starts the Microsoft Office or WPS installed on a developer's machine: previews and
    the deck overflow check would open Word or PowerPoint for every file a test writes, slowly and
    differently from CI, which has none. A test of the COM path fakes what it needs on top.

    A test marked `real_libreoffice` gets LibreOffice standing in for the office program, so a
    preview or a conversion is checked end to end; it skips itself where LibreOffice is absent."""
    monkeypatch.setattr(_office_com, "_registered", lambda prog_id: False)
    real_libreoffice = request.node.get_closest_marker("real_libreoffice") is not None
    # Nor the LibreOffice the machine has (a cloud session and CI install one): a preview or a
    # conversion would use it where the test expects no office program. A test that wants one puts a
    # fake on `shutil.which` or in `<state_dir>/libreoffice`.
    if not real_libreoffice:
        real_which = shutil.which
        monkeypatch.setattr(
            shutil,
            "which",
            lambda name, *args, **kwargs: (
                None if name in ("libreoffice", "soffice") else real_which(name, *args, **kwargs)
            ),
        )
    if real_libreoffice:
        from .libreoffice_probe import libreoffice_as_office

        monkeypatch.setattr(_office_com, "convert", libreoffice_as_office)


@pytest.fixture(autouse=True)
def _testserver_is_a_local_host(monkeypatch: pytest.MonkeyPatch) -> None:
    """Starlette's TestClient sends `Host: testserver`; the Host guard (web/local_guard.py) would
    refuse every request of every web test. Its own tests clear this and name hosts explicitly."""
    monkeypatch.setenv("COSCRIBE_ALLOWED_HOSTS", "testserver")


LAUNCH_TOKEN = "test-launch-token"


@pytest.fixture(autouse=True)
def _fixed_launch_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every app a test builds would make its own random token; `tests/web/helpers.TokenClient`
    sends this one on every request and WebSocket."""
    monkeypatch.setenv("COSCRIBE_LAUNCH_TOKEN", LAUNCH_TOKEN)


@pytest.fixture(autouse=True)
def _manual_permission_mode_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Most tests script the model's exact replies, and Auto mode (the
    shipped default) adds a reviewer call before each gated action. Tests
    of the default itself override this."""
    monkeypatch.setenv("COSCRIBE_DEFAULT_PERMISSION_MODE", "manual")


@pytest.fixture(autouse=True)
def _check_chat_websocket_payloads(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every payload the server sends on a chat WebSocket must match
    conversation/wire.py, so a test run is also a conformance run. The browser
    panel's socket speaks its own protocol and is left alone."""
    from starlette.websockets import WebSocket

    from .wire_check import check_event, violations

    violations.clear()
    original = WebSocket.send_json

    async def checked(self: WebSocket, data: object, mode: str = "text") -> None:
        if self.url.path != "/ws/browser":
            check_event(data)
        await original(self, data, mode)

    monkeypatch.setattr(WebSocket, "send_json", checked)
    yield
    assert not violations, violations
