from pathlib import Path

from coscribe.tools import PluginSwitches, page_screenshot

from .test_browser_tool import _FakeHost


def test_browser_off_prevents_workflow_screenshots(tmp_path: Path) -> None:
    host = _FakeHost({"screenshot": {"png": "UE5H"}})
    switches = PluginSwitches(tmp_path)
    switches.set_enabled("browser", False)
    for scheduled in (False, True):
        assert page_screenshot("t", tmp_path, host, saved_workflow=scheduled) is None
    assert not host.calls
    assert not (tmp_path / "screenshots").exists()
    switches.set_enabled("browser", True)
    assert page_screenshot("t", tmp_path, host)
    assert len(host.calls) == 1
