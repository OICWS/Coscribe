"""Saving a provider or connector must not hide the settings read on startup."""

from pathlib import Path

import pytest

pytest.importorskip("langgraph")

from coscribe.web import app as web_app  # noqa: E402

from .helpers import FakeToolCallingChatModel, _client_lg, _install_fake_keyring  # noqa: E402


@pytest.mark.parametrize("project", [False, True], ids=["app-data", "project"])
@pytest.mark.parametrize("operation", ["provider-path", "first-model", "connector-path"])
def test_web_settings_survive_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, project: bool, operation: str
) -> None:
    monkeypatch.chdir(tmp_path)
    app_data = tmp_path / "app-data"
    app_data.mkdir(exist_ok=True)
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(app_data))
    app_env, project_env = app_data / ".env", tmp_path / ".env"
    active = project_env if project else app_env
    inactive_contents = b"# application defaults, not the project's settings\n"
    if project:
        app_env.write_bytes(inactive_contents)
    model = "" if operation == "first-model" else "fake:prior"
    providers = tmp_path / "providers.json"
    initial = (
        "# keep this deliberate selection\n"
        "COSCRIBE_PAID_WEB_SEARCH_ENABLED=false\n"
        f"COSCRIBE_DEFAULT_MODEL={model}\n"
    )
    if operation == "first-model":
        initial += f"COSCRIBE_PROVIDERS_CONFIG_PATH='{providers.as_posix()}'\n"
    active.write_text(initial, encoding="utf-8")
    _install_fake_keyring(monkeypatch)
    fake = FakeToolCallingChatModel(responses=[])
    with _client_lg(
        tmp_path,
        monkeypatch,
        fake,
        default_model=model,
        providers_config_path=providers if operation == "first-model" else None,
        paid_web_search_enabled=False,
    ) as client:
        if operation == "connector-path":
            # _client_lg stubs connection; this command never runs.
            reply = client.post("/api/mcp/servers", json={"name": "fixture", "command": "fixture"})
        else:
            reply = client.post(
                "/api/providers",
                json={
                    "name": "example",
                    "base_url": "https://example.invalid/v1",
                    "api_key": "synthetic-fixture-value",
                    "default_model": "alpha",
                },
            )
        assert reply.status_code == 200 and reply.json()["rejected"] == {}
    # Eliminate values left by the live process before reloading from disk.
    for key in (
        "PAID_WEB_SEARCH_ENABLED",
        "DEFAULT_MODEL",
        "PROVIDERS_CONFIG_PATH",
        "MCP_CONFIG_PATH",
    ):
        monkeypatch.delenv("COSCRIBE_" + key, raising=False)
    loaded = web_app._load_settings_or_none()
    assert loaded is not None and loaded.paid_web_search_enabled is False
    assert loaded.default_model == (model or "example:alpha")
    if operation == "connector-path":
        assert loaded.mcp_config_path == tmp_path / "mcp.json"
    else:
        assert loaded.providers_config_path == providers
        assert "synthetic-fixture-value" not in providers.read_text(encoding="utf-8")
    assert "# keep this deliberate selection" in active.read_text(encoding="utf-8")
    if project:
        assert app_env.read_bytes() == inactive_contents
    else:
        assert not project_env.exists()
    assert not fake.received


@pytest.mark.parametrize("connector", [False, True], ids=["provider", "connector"])
def test_unwritable_settings_do_not_activate_a_new_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, connector: bool
) -> None:
    monkeypatch.chdir(tmp_path)
    app_data = tmp_path / "app-data"
    app_data.mkdir(exist_ok=True)
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(app_data))
    invalid = b"COSCRIBE_PAID_WEB_SEARCH_ENABLED=false\ninvalid = 'unterminated\n"
    (app_data / ".env").write_bytes(invalid)
    _install_fake_keyring(monkeypatch)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        if connector:
            reply = client.post("/api/mcp/servers", json={"name": "fixture", "command": "fixture"})
            assert reply.json()["connected"] is False
            assert client.get("/api/mcp/servers").json() == {}
        else:
            reply = client.post(
                "/api/providers",
                json={
                    "name": "fixture",
                    "base_url": "https://example.invalid/v1",
                    "api_key": "synthetic-fixture-value",
                    "default_model": "alpha",
                },
            )
            assert "fixture" not in client.get("/api/providers").json()
        assert reply.status_code == 200 and reply.json()["rejected"].get("fixture")
    assert (app_data / ".env").read_bytes() == invalid
    assert not (tmp_path / ".env").exists()
