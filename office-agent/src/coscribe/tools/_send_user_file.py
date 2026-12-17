"""SendUserFile: the model names a task's finished files, and the reply ends with them as its
result, apart from the sources and drafts the task also touched. It only checks that each one is
there: the frontend draws the cards from what it returns."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from ..runtime import tool_metadata
from ._check_document import verify_delivery
from ._workspace import WorkspaceScope

# More than this is a folder's listing, not a task's result.
_MOST = 20


def build_send_user_file_tools(
    root: str | Path,
    *,
    extra_readable: Sequence[str | Path] = (),
    checked_workbooks: dict[Path, str | None] | None = None,
) -> list[Callable[..., Any]]:
    scope = WorkspaceScope(root, extra_readable=extra_readable)

    def send_user_file(paths: list[str]) -> dict[str, Any]:
        """Hand the user a task's finished files: the reply ends with them together as its
        result, each opening in its preview or its own program, set apart from the sources and
        drafts the task also touched. Call it once, as the task's last step before the reply,
        with only the files the user asked for, in their final version: not the inputs, a draft,
        a scratch export, a helper script or a file written only to build the result from (the
        data behind a report), unless the user asked for that too. Moves and copies nothing.

        Returns `sent` (each file's `path`, `name` and `size` in bytes) and `missing` (paths
        that name no file; send those again once fixed).

        Args:
            paths: the finished files, relative to the workspace root, in the order to show them
        """
        given = list(dict.fromkeys(paths))
        if not given:
            raise ValueError("Name at least one file to send.")
        if len(given) > _MOST:
            raise ValueError(
                f"Send at most {_MOST} files: the final ones, not every file the task touched."
            )
        sent, missing = [], []
        for path in given:
            target = scope.resolve(path)
            if not target.is_file():
                missing.append(path)
                continue
            if checked_workbooks is not None:
                verify_delivery(target, checked_workbooks)
            shown = (
                target.relative_to(scope.root).as_posix()
                if target.is_relative_to(scope.root)
                else str(target)
            )
            sent.append({"path": shown, "name": target.name, "size": target.stat().st_size})
        if not sent:
            raise ValueError(f"No such file: {', '.join(missing)}")
        return {"sent": sent, "missing": missing}

    return [
        tool_metadata(
            send_user_file, name="SendUserFile", risk_category="READ", category="filesystem"
        )
    ]
