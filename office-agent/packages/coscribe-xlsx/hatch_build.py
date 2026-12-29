"""Package the repository's unmodified Ecma schemas with the standalone Excel engine."""

from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class ExcelSchemas(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        # Keep the notice and the complete relative import tree. An unpacked sdist
        # already contains both and can build a wheel outside the workspace.
        root = Path(self.root)
        folder = "coscribe_xlsx_schemas"
        schemas = root / folder
        if not schemas.is_dir():
            schemas = root.parent / "coscribe-pptx/src/coscribe_ooxml/_ooxml_schemas"
        build_data["force_include"][str(schemas)] = folder
