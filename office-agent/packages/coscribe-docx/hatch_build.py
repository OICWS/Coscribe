"""Include the portable Word runs and schema validator from their single sources."""

from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

_TRACKS = ("__init__.py", "_constants.py", "tracks.py", "spans.py", "LICENSE.docx-mcp", "NOTICE.md")
_SCHEMA = ("__init__.py", "_pictures.py", "_ooxml_schemas")


class WordSources(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        # A wheel may be built in this workspace (including editable installs)
        # or from an unpacked sdist, where neither the app nor PowerPoint exists.
        root = Path(self.root)
        folder = "coscribe_docx_tracks"
        runs = root / folder
        validator = runs / "_ooxml"
        if not runs.is_dir():
            runs = root.parents[1] / "src/coscribe/tools/_native_docx_tracks"
            validator = root.parent / "coscribe-pptx/src/coscribe_ooxml"
        include = build_data["force_include"]
        for name in _TRACKS:
            include[str(runs / name)] = f"{folder}/{name}"
        for name in _SCHEMA:
            include[str(validator / name)] = f"{folder}/_ooxml/{name}"
        if self.target_name == "wheel":
            include[str(root / "src/coscribe_docx/py.typed")] = f"{folder}/py.typed"
