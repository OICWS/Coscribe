"""Switches for bundled tools with no skill folder. No connector grants are stored here."""

from pathlib import Path

from ..state_files import read_state, write_state


class PluginSwitches:
    defaults = {"browser": True, "computer-use": False}

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "plugin-switches.json"

    def enabled(self, plugin: str) -> bool:
        values = read_state(self.path, dict)
        if not values and self.path.exists():
            return False
        return values.get(plugin, self.defaults[plugin]) is True

    def set_enabled(self, plugin: str, enabled: bool) -> None:
        if plugin not in self.defaults:
            raise KeyError(plugin)
        values = read_state(self.path, dict, changing=True)
        values[plugin] = enabled
        write_state(self.path, values, indent=1)
