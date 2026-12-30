"""The tool that lets a conversation find what earlier conversations made. The registry is the
Artifacts page's, so it lives here, above the tools package, and the session adds the tool beside
the others it builds."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..config import Settings
from ..runtime import tool_metadata
from ..tools import WorkspaceScope
from .artifacts import ArtifactRegistry, describe_artifact

_KINDS = ("docs", "slides", "design", "dashboard")
_MAX_LISTED = 50


def artifact_mover(state_dir: str | Path) -> Callable[[Path, Path], None]:
    """The file tool commits registered moves against the same registry as ListArtifacts."""
    return ArtifactRegistry(state_dir).mover()


def build_artifact_tools(
    settings: Settings, scope: Callable[[], WorkspaceScope]
) -> list[Callable[..., Any]]:
    """`ListArtifacts`, read only. Deferred like the other non-core tools, so the fixed tool
    list (0001) is unchanged."""
    registry = ArtifactRegistry(settings.state_dir)

    def list_artifacts(
        kind: str | None = None, query: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        """List the Docs, presentations, designs and dashboards the user has made with
        coscribe in any conversation, newest first. Call it only when the user refers to
        something they made before and you do not have its path; never to look around, and not
        for files in this conversation's own folders (use Glob for those). A file with
        "readable": true can be opened with the usual read tools at its "path"; one with false
        lies in folders this conversation was not given, so say so instead of guessing.

        Args:
            kind: only this kind: docs, slides, design or dashboard.
            query: only names containing this text, ignoring case.
            limit: how many to return, at most 50.
        """
        mine = scope()
        wanted = (query or "").strip().lower()
        found = []
        for entry in registry.entries():
            current = registry.current(settings, entry)
            if current is None or registry.get(entry["id"]) != entry:
                continue
            file = describe_artifact(current[0], entry["location"])
            if (
                file is None
                or (kind and file["kind"] != kind)
                or wanted not in file["name"].lower()
            ):
                continue
            try:
                resolved = mine.resolve(file["location"])
                path = (
                    mine.relative(resolved) if resolved.is_relative_to(mine.root) else str(resolved)
                )
                readable = True
            except WorkspaceScope.HeldByRule:
                continue
            except (PermissionError, OSError, ValueError):
                path, readable = file["location"], False
            heading = (file["excerpt"] or {}).get("heading")
            found.append(
                {
                    "name": file["name"],
                    "kind": file["kind"],
                    "path": path,
                    "readable": readable,
                    "modified_at": file["modified_at"],
                    **({"heading": heading} if heading else {}),
                }
            )
        found.sort(key=lambda item: item["modified_at"], reverse=True)
        return found[: max(1, min(limit, _MAX_LISTED))]

    return [
        tool_metadata(
            list_artifacts, name="ListArtifacts", risk_category="READ", category="documents"
        )
    ]
