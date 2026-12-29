"""Desktop bundle identity, checked without publishing or packaging a release."""

from __future__ import annotations

import json
import runpy
from pathlib import Path

import pytest

from coscribe import __desktop_update_channel__, __version__

_SCRIPT = Path(__file__).resolve().parents[2] / "office-agent-desktop/scripts/build_version.py"


@pytest.fixture
def build_version():
    return runpy.run_path(str(_SCRIPT))


def _checkout(root: Path) -> None:
    """Only the version-bearing files are needed to simulate build staging."""
    paths = {
        "office-agent-desktop/package.json": {
            "version": "0.1.0",
            "name": "coscribe-desktop",
            "coscribeUpdateChannel": "unknown",
        },
        "office-agent-desktop/package-lock.json": {
            "version": "0.1.0",
            "packages": {"": {"version": "0.1.0"}, "node_modules/a": {"version": "3.2.1"}},
        },
    }
    for rel, document in paths.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document), encoding="utf-8")
    server = root / "office-agent/src/coscribe/__init__.py"
    server.parent.mkdir(parents=True, exist_ok=True)
    server.write_text(
        '"""Module."""\n\n__version__ = "0.1.0"\n__desktop_update_channel__ = "unknown"\n',
        encoding="utf-8",
    )


def test_default_build_keeps_the_checked_in_version_and_files(
    tmp_path: Path, build_version
) -> None:
    _checkout(tmp_path)
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    assert build_version["stage"](tmp_path) == "0.1.0"
    assert all(path.read_bytes() == contents for path, contents in before.items())


@pytest.mark.parametrize("version, channel", [("1.2.3", "stable"), ("1.2.4-beta.1", "unknown")])
def test_two_selected_builds_stage_the_same_desktop_and_server_version(
    tmp_path: Path, version: str, channel: str, build_version
) -> None:
    _checkout(tmp_path)
    assert build_version["stage"](tmp_path, version, channel) == version
    manifest = json.loads(
        (tmp_path / "office-agent-desktop/package.json").read_text(encoding="utf-8")
    )
    lock = json.loads(
        (tmp_path / "office-agent-desktop/package-lock.json").read_text(encoding="utf-8")
    )
    server = (tmp_path / "office-agent/src/coscribe/__init__.py").read_text(encoding="utf-8")
    assert manifest["version"] == lock["version"] == lock["packages"][""]["version"] == version
    assert lock["packages"]["node_modules/a"]["version"] == "3.2.1"
    assert f'__version__ = "{version}"' in server
    assert manifest["coscribeUpdateChannel"] == channel
    assert f'__desktop_update_channel__ = "{channel}"' in server
    assert build_version["stage"](tmp_path, version, channel) == version
    # A default/unversioned build never inherits prior stable eligibility.
    assert build_version["stage"](tmp_path) == version
    assert (
        json.loads((tmp_path / "office-agent-desktop/package.json").read_text(encoding="utf-8"))[
            "coscribeUpdateChannel"
        ]
        == "unknown"
    )


def test_version_mismatch_fails_before_staging(tmp_path: Path, build_version) -> None:
    _checkout(tmp_path)
    server = tmp_path / "office-agent/src/coscribe/__init__.py"
    server.write_text('__version__ = "0.1.1"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="version differ"):
        build_version["stage"](tmp_path, "1.2.3")


@pytest.mark.parametrize("version", ["", "beta", "1.2", "01.2.3", "1.2.3-beta.01", "1.2.3+build"])
def test_non_version_or_non_orderable_input_is_rejected(version: str, build_version) -> None:
    with pytest.raises(ValueError, match="Expected"):
        build_version["validate"](version)


def test_settings_reads_the_running_server_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.web.helpers import FakeToolCallingChatModel, _client_lg

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get("/api/app-version").json() == {
            "version": __version__,
            "update_channel": __desktop_update_channel__,
        }


@pytest.mark.parametrize("version, channel", [("1.2.3", "stable"), ("1.2.4-beta.1", "unknown")])
def test_version_route_uses_the_staged_server_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str, channel: str, build_version
) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from coscribe.web.routes.settings import version as version_route

    _checkout(tmp_path)
    build_version["stage"](tmp_path, version, channel)
    staged = runpy.run_path(str(tmp_path / "office-agent/src/coscribe/__init__.py"))
    monkeypatch.setattr(version_route, "__version__", staged["__version__"])
    monkeypatch.setattr(
        version_route, "__desktop_update_channel__", staged["__desktop_update_channel__"]
    )
    app = FastAPI()
    app.include_router(version_route.router(None))
    assert TestClient(app).get("/api/app-version").json() == {
        "version": version,
        "update_channel": channel,
    }


def test_standalone_update_route_is_silent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coscribe.web.routes.settings import updates
    from tests.web.helpers import FakeToolCallingChatModel, _client_lg

    monkeypatch.setattr(updates, "_PACKAGED_DESKTOP", False)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get("/api/app-update").json() == {"enabled": False, "update": None}


@pytest.mark.parametrize(
    "version, channel",
    [("", "stable"), ("1.2.4-beta.1", "stable"), ("beta", "stable"), ("1.2.3", "preview")],
)
def test_inconsistent_channel_input_fails_before_writes(
    tmp_path: Path, build_version, version: str, channel: str
) -> None:
    _checkout(tmp_path)
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    with pytest.raises(ValueError):
        build_version["stage"](tmp_path, version, channel)
    assert all(path.read_bytes() == contents for path, contents in before.items())


def test_channel_mismatch_fails_before_staging(tmp_path: Path, build_version) -> None:
    _checkout(tmp_path)
    package = tmp_path / "office-agent-desktop/package.json"
    data = json.loads(package.read_text(encoding="utf-8"))
    data["coscribeUpdateChannel"] = "stable"
    package.write_text(json.dumps(data), encoding="utf-8")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    with pytest.raises(ValueError, match="channel differ"):
        build_version["stage"](tmp_path, "1.2.3", "stable")
    assert all(path.read_bytes() == contents for path, contents in before.items())
