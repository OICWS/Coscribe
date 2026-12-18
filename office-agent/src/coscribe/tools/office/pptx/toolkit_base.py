"""The toolkit's shared base: workspace scope, path checks and slide opening."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..._workspace import WorkspaceScope
from ..markdown_blocks import Block
from .edit_commit import DeckEdit

if TYPE_CHECKING:
    from pptx.presentation import Presentation as PresentationType



class ToolkitBase:
    def __init__(
        self,
        root: str | Path,
        *,
        state_dir: str | Path | None = None,
        custom_templates_dir: str | Path | None = None,
        extra_readable: Sequence[str | Path] = (),
        extra_writable: Sequence[str | Path] = (),
    ) -> None:
        self._scope = WorkspaceScope(
            root, extra_readable=extra_readable, extra_writable=extra_writable
        )
        self._state_dir = state_dir
        self._custom_templates_dir = custom_templates_dir

    def _check_readable(self, path: str) -> Path:
        file_path = self._scope.resolve(path)
        if not file_path.exists():
            raise ValueError(f"File does not exist: {path}")
        if not file_path.is_file():
            raise ValueError(f"Path is not a file: {path}")
        return file_path

    def _check_writable(self, path: str, overwrite: bool) -> Path:
        file_path = self._scope.resolve(path, write=True)
        if file_path.exists() and file_path.is_dir():
            raise ValueError(f"Path is a directory: {path}")
        if file_path.exists() and not overwrite:
            raise FileExistsError(f"File already exists: {path}")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        return file_path

    @staticmethod
    def _require_single_table(table_blocks: list[Block]) -> None:
        if len(table_blocks) > 1:
            raise ValueError("A slide can have at most one table.")

    def _open_slide(self, path: str, slide: int) -> tuple[PresentationType, Path, Any]:
        """Load `path`, validate `slide` is in range, and return (prs,
        file_path, target_slide) -- the load-validate-locate sequence every
        tool that modifies one existing slide repeats."""
        from pptx import Presentation

        file_path = self._check_readable(path)
        prs = Presentation(str(file_path))
        return prs, file_path, self._slide_in(prs, slide)

    def _edit_slide(self, path: str, slide: int) -> tuple[DeckEdit, Path, Any]:
        self._check_readable(path)
        edit = DeckEdit(self._scope, path)
        return edit, edit.files.target, self._slide_in(edit.prs, slide)

    @staticmethod
    def _slide_in(prs: Any, slide: int) -> Any:
        slide_count = len(prs.slides)
        if not 1 <= slide <= slide_count:
            raise ValueError(f"Slide {slide} out of range: deck has {slide_count} slides")
        return prs.slides[slide - 1]

    def _edit_targets(
        self,
        path: str,
        edits: str,
        change: Callable[..., dict[str, object]],
        single: dict[str, Any] | None,
    ) -> tuple[Any, Path, dict[str, object]]:
        """One in-memory deck. A bad target discards all preceding edits before save."""
        import json

        from pydantic import ConfigDict, validate_call

        if edits != "" and single is not None:
            raise ValueError("Give edits or a single target, not both.")
        if edits == "" and single is None:
            raise ValueError("Give a slide and its edit, or a non-empty edits array.")
        self._check_readable(path)
        edit = DeckEdit(self._scope, path)
        prs, file_path = edit.prs, edit.files.target
        if single is not None:
            result = change(edit, path, **single)
        else:
            from coscribe_pptx._ooxml_validate import assert_ooxml_valid

            entries = json.loads(edits)
            if not isinstance(entries, list) or not entries:
                raise ValueError("edits must be a non-empty JSON array of objects.")
            # The outer tool schema sees a string. Validate the same typed arguments
            # for every object inside it, without coercing e.g. a string to a boolean.
            checked = validate_call(config=ConfigDict(strict=True))(change)
            results = []
            changed: set[int] = set()
            for i, entry in enumerate(entries):
                if not isinstance(entry, dict):
                    raise ValueError(f"edits[{i}] must be an object.")
                try:
                    results.append(checked(edit, path, **entry))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"edits[{i}]: {exc}") from exc
                if entry["slide"]:
                    changed.add(entry["slide"])
                else:
                    # A deck-wide find returns the slides on which the phrase occurred.
                    matches = results[-1]["replaced"]
                    if isinstance(matches, list):
                        changed.update(match["slide"] for match in matches)
            for number in sorted(changed):
                assert_ooxml_valid(prs.slides[number - 1].element, f"edits on slide {number}")
            result = {"edited": len(results), "edits": results}
        result.update(edit.commit(edit.files))
        return prs, file_path, {"path": self._scope.relative(file_path), **result}
