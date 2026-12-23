"""The two parts of the current workspace dialog share a folder, never a grant."""

from pathlib import Path

from .workspace_memory import MemoryConflict as MemoryConflict
from .workspace_memory import WorkspaceMemory
from .workspace_rules import WorkspaceRules


class WorkspacePanel:
    def __init__(self, state_dir: Path, folder: Path) -> None:
        self.memory = WorkspaceMemory(state_dir, folder)
        self.rules = WorkspaceRules(state_dir, folder)
