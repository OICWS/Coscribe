"""Browser is held at the call boundary even when a previously bound tool is reused."""

import inspect
import json
from pathlib import Path

import pytest

from coscribe.runtime import NetworkGuard, get_tool_metadata
from coscribe.tools.web.browser import BrowserUnavailableError, build_browser_tools

from .environment_helpers import in_environment
from .test_browser_tool import _FakeHost
from .test_builtin_plugins import _session
from .web.helpers import FakeToolCallingChatModel, _client_lg


def test_switches_preserve_browser_grants_and_never_register_lab_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = _FakeHost({"snapshot": {"snapshot": "ready"}})
    state = tmp_path / "state"
    levels = {"docs.example.com": "allow", "private.example.com": "off"}
    in_environment(state, "test", network={"mode": "full", "domains": [], "browser": levels})
    network = NetworkGuard(state, "test")

    def browser():
        return {
            t.__name__: t
            for t in build_browser_tools("test", host, state_dir=state, network=network)
        }

    tools = browser()
    url = "/api/skills/builtins"
    with _client_lg(
        tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[]), browser_host_token="test"
    ) as client:
        response = client.get(url)
        assert response.status_code == 200
        by_id = {p["id"]: p for p in response.json()}
        assert by_id["browser"]["enabled"] and set(by_id["browser"]["tools"]) == set(tools)
        assert by_id["computer-use"] == {"id": "computer-use", "enabled": False, "tools": []}
        assert client.post(url + "/unknown/enabled", json={"enabled": True}).status_code == 404
        assert client.post(url + "/browser/enabled", json={"enabled": False}).is_success
        assert client.post(url + "/computer-use/enabled", json={"enabled": True}).is_success
        assert json.loads((state / "plugin-switches.json").read_text()) == {
            "browser": False,
            "computer-use": True,
        }
        assert "ReadPage" not in {t["name"] for t in client.get("/api/tools").json()["tools"]}
        for name, tool in browser().items():
            assert inspect.signature(tool) == inspect.signature(tools[name])
            assert get_tool_metadata(tool) == get_tool_metadata(tools[name])
            assert tool.__doc__ == tools[name].__doc__
            with pytest.raises(BrowserUnavailableError, match="turned off"):
                tools[name]()
        assert not host.calls
        assert network.browser_levels() == levels
        assert client.post(url + "/browser/enabled", json={"enabled": True}).is_success
        tools["ReadPage"]()
        assert len(host.calls) == 1
        assert host.calls[0][1]["browser_sites"] == levels
        assert "ReadPage" in {t["name"] for t in client.get("/api/tools").json()["tools"]}


def test_disabled_browser_uses_existing_deferred_and_fixed_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COSCRIBE_BROWSER_HOST_TOKEN", "test")
    state = tmp_path / "state"
    state.mkdir()
    _, on = _session(tmp_path, monkeypatch, set())
    assert "OpenPage" in on[-1]
    (state / "plugin-switches.json").write_text('{"browser":false}')
    _, off = _session(tmp_path, monkeypatch, set())
    assert "OpenPage" not in off[-1]
    ds = {"ds": {"base_url": "https://api.deepseek.com/v1"}}
    _, fixed = _session(tmp_path, monkeypatch, set(), ds, model="ds:deepseek-flash")
    assert "OpenPage" in fixed[-1]


def test_workflows_do_not_rediscover_disabled_plugins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime_lg import build_search_tools_tool
    from coscribe.tools import PluginSwitches

    monkeypatch.setenv("COSCRIBE_BROWSER_HOST_TOKEN", "test")
    PluginSwitches(tmp_path / "state").set_enabled("browser", False)
    session, _ = _session(tmp_path, monkeypatch, set())
    tools = session.workflow_context(None).tools
    assert "OpenPage" in tools
    search = build_search_tools_tool([tools["OpenPage"]])
    assert json.loads(search("OpenPage")) == []
