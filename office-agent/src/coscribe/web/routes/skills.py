"""Skills routes."""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import (
    APIRouter,
    UploadFile,
)
from fastapi.responses import JSONResponse, Response

from ...tools import (
    SKILL_SOURCE_MARKER,
    PluginSources,
    PluginSwitches,
    SkillCatalogError,
    SkillInfo,
    SkillInventory,
    SkillUploadError,
    WorkspaceScope,
    build_browser_tools,
    disabled_skill_names,
    get_plugin,
    install_plugin,
    load_catalog,
    plugin_file,
    remove_skill,
    set_skill_enabled,
)
from ..schemas import (
    PluginSourceAdd,
    SkillEnabledUpdate,
    SkillSourceSelection,
)
from ..state import AppState
from .shared import MAX_UPLOAD_BYTES


def _skill_row(skill: SkillInfo, source: str, enabled: bool) -> dict[str, Any]:
    updated = datetime.fromtimestamp((skill.dir / "SKILL.md").stat().st_mtime, UTC)
    return {
        "name": skill.name,
        "description": skill.description,
        "source": source,
        "enabled": enabled,
        "updated": updated.isoformat(),
        "plugin": skill.plugin,
        "plugin_info": skill.plugin_info(),
    }


def _source_plugin(source: dict[str, Any], plugin: dict[str, Any]) -> dict[str, Any]:
    """A plugin of a source the person added, shaped as Discover's catalog shapes its own."""
    owner, name = source["repo"].split("/", 1)
    return {
        **{key: plugin[key] for key in ("title", "author", "version", "description", "skills")},
        "id": f"gh:{owner}:{name}:{plugin['name']}",
        "repo": source["repo"],
        "license": plugin.get("license", ""),
        "requirements": plugin.get("requirements", []),
        "skill_details": [
            {**detail, "path": path}
            for detail, path in zip(
                plugin.get("skill_details", []), plugin.get("skill_paths", []), strict=False
            )
        ],
        "components": plugin.get("components", []),
        "commit": source["commit"],
        "updated": source["updated"][:10],
        "files": plugin["files"],
        "source": source["repo"],
    }


def _find_plugin(state_dir: Path, plugin_id: str) -> dict[str, Any]:
    if not plugin_id.startswith("gh:"):
        return get_plugin(plugin_id)
    return _source_plugin(*PluginSources(state_dir).plugin(plugin_id))


def _plugin_file(state_dir: Path, plugin: dict[str, Any], path: str) -> bytes:
    if plugin.get("source"):
        return PluginSources(state_dir).file(plugin["id"], path, plugin["commit"])
    return plugin_file(plugin["id"], path)


def _install_plugin(
    state_dir: Path, skills_dir: Path, plugin_id: str, commit: str | None
) -> list[str]:
    if plugin_id.startswith("gh:"):
        return PluginSources(state_dir).install(skills_dir, plugin_id, commit)
    return install_plugin(skills_dir, plugin_id)


def _source_routes(router: APIRouter, state: AppState) -> None:
    """A source the person adds to Discover: a GitHub repository with a marketplace.json."""

    def sources() -> PluginSources:
        return PluginSources(state.settings.state_dir)

    async def list_sources() -> list[dict[str, Any]]:
        return [_source_row(s) for s in await asyncio.to_thread(sources().discover)]

    async def add_source(payload: PluginSourceAdd) -> JSONResponse:
        try:
            source = await asyncio.to_thread(sources().add, payload.address)
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Check the repository address and its marketplace file."}, status_code=400
            )
        return JSONResponse(_source_row(source))

    async def remove_source(repo: str) -> JSONResponse:
        try:
            sources().remove(repo)
        except SkillCatalogError:
            return JSONResponse({"error": "Source not found. Refresh Discover."}, status_code=404)
        return JSONResponse({"removed": repo})

    router.add_api_route("/api/skills/sources", list_sources, methods=["GET"])
    router.add_api_route("/api/skills/sources", add_source, methods=["POST"])
    router.add_api_route("/api/skills/sources/{repo:path}", remove_source, methods=["DELETE"])


def _archive(folder: Path) -> bytes:
    """`folder` as a .zip holding that one folder, which Add -> Upload takes back as it is."""
    root = folder.resolve()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob("*")):
            relative = path.relative_to(folder)
            # A link can point anywhere on the computer; the zip goes to whoever it is sent to.
            if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
                continue
            if path.name == SKILL_SOURCE_MARKER or "__pycache__" in relative.parts:
                continue
            archive.write(path, (Path(folder.name) / relative).as_posix())
    return buffer.getvalue()


def _export_routes(router: APIRouter, state: AppState) -> None:
    """A skill, or with `plugin` the plugin of that name, as a .zip to keep or share."""

    async def export_skill(
        name: str, plugin: bool = False, source_id: str | None = None
    ) -> Response:
        folder = SkillInventory(state.settings.skills_dir, state.settings.state_dir).folder(
            name, plugin, source_id
        )
        if folder is None:
            message = "Plugin not found." if plugin else "Skill not found."
            return JSONResponse({"error": message}, status_code=404)
        data = await asyncio.to_thread(_archive, folder)
        name = f"{folder.name}.zip"
        return Response(
            data,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
        )

    router.add_api_route("/api/skills/{name}/export", export_skill, methods=["GET"])


def _source_row(source: dict[str, Any]) -> dict[str, Any]:
    return {
        "repo": source["repo"],
        "name": source["name"],
        "commit": source["commit"],
        "updated": source["updated"],
        "plugins": len(source["plugins"]),
        "elsewhere": source["elsewhere"],
        "unsupported": source.get("unsupported", []),
    }


_SKILL_FILE_PREVIEW_MAX_BYTES = 500_000


def _plugin_summary(plugin: dict[str, Any], installed: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if plugin.get("source"):
        matches = [installed[plugin["id"]]] if plugin["id"] in installed else []
        added = len(plugin["skills"]) if matches else 0
    else:
        matches = [installed[n] for n in plugin["skills"] if n in installed]
        added = len(matches)
    return {
        "id": plugin["id"],
        "title": plugin["title"],
        "author": plugin["author"],
        "repo": plugin["repo"],
        "version": plugin["version"],
        "description": plugin["description"],
        "license": plugin["license"],
        "updated": plugin["updated"],
        "skills": plugin["skills"],
        "added": added,
        "installed": bool(matches) and added == len(plugin["skills"]),
        "update_available": any(
            m.get("commit") and m["commit"] != plugin.get("commit") for m in matches
        ),
        "requirements": plugin.get("requirements", []),
        "components": plugin.get("components", []),
        "commit": plugin.get("commit"),
        "source": plugin.get("source"),
    }


def _builtin_routes(router: APIRouter, state: AppState) -> None:
    switches = PluginSwitches(state.settings.state_dir)

    async def builtin_plugins() -> list[dict[str, Any]]:
        names = [tool.__name__ for tool in build_browser_tools("__settings__")]
        return [
            {
                "id": key,
                "enabled": switches.enabled(key),
                "tools": names if key == "browser" else [],
            }
            for key in switches.defaults
        ]

    async def set_builtin(plugin_id: str, payload: SkillEnabledUpdate) -> JSONResponse:
        if plugin_id not in switches.defaults:
            return JSONResponse({"error": "Unknown built-in plugin."}, status_code=404)
        switches.set_enabled(plugin_id, payload.enabled)
        return JSONResponse({"id": plugin_id, "enabled": payload.enabled})

    router.add_api_route("/api/skills/builtins", builtin_plugins, methods=["GET"])
    router.add_api_route("/api/skills/builtins/{plugin_id}/enabled", set_builtin, methods=["POST"])


def _inventory_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings

    def inventory() -> SkillInventory:
        return SkillInventory(settings.skills_dir, settings.state_dir)

    @router.get("/api/skills/packages")
    async def packages() -> list[dict[str, Any]]:
        return list(inventory().packages().values())

    @router.get("/api/skills")
    async def get_skills() -> list[dict[str, Any]]:
        current = inventory()
        packages = current.packages()
        disabled = disabled_skill_names(settings.state_dir)
        rows = []
        for skill in current.candidates:
            selected = skill.dir == current.selected[skill.name].dir
            info = current.provenance(skill.plugin_dir or skill.dir)
            rows.append(
                {
                    **_skill_row(skill, info["source"], selected and skill.name not in disabled),
                    **info,
                    "source_id": current.key(skill.dir),
                    "conflict": len(current.groups[skill.name]) > 1,
                    "selected": selected,
                    "plugin_info": packages.get(skill.plugin_dir) if skill.plugin_dir else None,
                }
            )
        return rows

    @router.post("/api/skills/{name}/select")
    async def select(name: str, payload: SkillSourceSelection) -> JSONResponse:
        try:
            inventory().select(name, payload.source_id)
        except SkillCatalogError:
            return JSONResponse({"error": "Skill source not found."}, status_code=404)
        return JSONResponse({"name": name, "source_id": payload.source_id})

    @router.post("/api/skills/{name}/enabled")
    async def update_skill_enabled(
        name: str, payload: SkillEnabledUpdate, source_id: str | None = None
    ) -> JSONResponse:
        current = inventory() if source_id is not None else None
        selected = (current.selected if current else state.skills_by_name()).get(name)
        if not selected:
            return JSONResponse(
                {"error": "Skill not found. Refresh your installed skills."}, status_code=404
            )
        if current and current.key(selected.dir) != source_id:
            return JSONResponse(
                {"error": "The selected skill changed. Refresh your installed skills."},
                status_code=409,
            )
        set_skill_enabled(settings.state_dir, name, payload.enabled)
        return JSONResponse({"name": name, "enabled": payload.enabled})

    @router.delete("/api/skills/{name}")
    async def delete_skill(
        name: str, plugin: bool = False, source_id: str | None = None
    ) -> JSONResponse:
        try:
            removed = await asyncio.to_thread(
                remove_skill,
                settings.skills_dir,
                settings.state_dir,
                name,
                plugin=plugin,
                source_id=source_id,
            )
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Check that the skill is installed. Turn off built-in skills instead."},
                status_code=400,
            )
        return JSONResponse({"removed": name, "skills": removed})


def _discover_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings

    def inventory() -> SkillInventory:
        return SkillInventory(settings.skills_dir, settings.state_dir)

    @router.get("/api/skills/plugins")
    async def get_skill_plugins() -> list[dict[str, Any]]:
        sources = await asyncio.to_thread(PluginSources(settings.state_dir).discover)
        added = [_source_plugin(s, p) for s in sources for p in s["plugins"]]
        installed = inventory().installed()
        return [_plugin_summary(p, installed) for p in [*load_catalog()["plugins"], *added]]

    @router.get("/api/skills/plugins/{plugin_id}")
    async def get_skill_plugin(plugin_id: str) -> JSONResponse:
        try:
            if plugin_id.startswith("gh:"):
                plugin = _source_plugin(
                    *await asyncio.to_thread(PluginSources(settings.state_dir).describe, plugin_id)
                )
            else:
                plugin = _find_plugin(settings.state_dir, plugin_id)
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Plugin not found. Refresh Discover and try again."}, status_code=404
            )
        descriptions = {s["name"]: s["description"] for s in load_catalog()["skills"]}
        return JSONResponse(
            {
                **_plugin_summary(plugin, inventory().installed()),
                "files": [f["path"] for f in plugin["files"]],
                "skill_details": plugin.get("skill_details")
                or [{"name": n, "description": descriptions.get(n, "")} for n in plugin["skills"]],
            }
        )

    @router.get("/api/skills/plugins/{plugin_id}/files/{path:path}")
    async def get_skill_plugin_file(
        plugin_id: str, path: str, commit: str | None = None
    ) -> JSONResponse:
        try:
            plugin = _find_plugin(settings.state_dir, plugin_id)
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Plugin not found. Refresh Discover and try again."}, status_code=404
            )
        if commit is not None and commit != plugin.get("commit"):
            return JSONResponse({"error": "Source changed. Refresh Discover."}, status_code=409)
        entry = next((f for f in plugin["files"] if f["path"] == path), None)
        if entry is None:
            return JSONResponse(
                {"error": "File not found. Refresh the file list."}, status_code=404
            )
        if entry["size"] > _SKILL_FILE_PREVIEW_MAX_BYTES:
            return JSONResponse(
                {"error": f"File is {entry['size']:,} bytes -- too large to preview here."},
                status_code=413,
            )
        try:
            data = await asyncio.to_thread(_plugin_file, settings.state_dir, plugin, path)
            return JSONResponse({"path": path, "content": data.decode("utf-8")})
        except UnicodeDecodeError:
            return JSONResponse(
                {"error": "This file isn't UTF-8 text -- can't preview it here."}, status_code=415
            )
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Could not load the plugin file. Refresh Discover and try again."},
                status_code=502,
            )

    @router.post("/api/skills/plugins/{plugin_id}")
    async def add_skill_plugin(plugin_id: str, commit: str | None = None) -> JSONResponse:
        try:
            previous = inventory()
            added = await asyncio.to_thread(
                _install_plugin, settings.state_dir, settings.skills_dir, plugin_id, commit
            )
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Could not add the plugin. Check its source and installed skills."},
                status_code=400,
            )
        inventory().keep_choices(previous)
        return JSONResponse({"added": added})


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    settings = state.settings
    _source_routes(router, state)
    _inventory_routes(router, state)
    _builtin_routes(router, state)
    _discover_routes(router, state)

    def inventory() -> SkillInventory:
        return SkillInventory(settings.skills_dir, settings.state_dir)

    @router.get("/api/skills/{name}/files")
    async def get_skill_files(
        name: str, plugin: bool = False, source_id: str | None = None
    ) -> JSONResponse:
        folder = inventory().folder(name, plugin, source_id)
        if folder is None:
            return JSONResponse(
                {"error": "Skill not found. Refresh your installed skills."}, status_code=404
            )
        files = sorted(
            path.relative_to(folder).as_posix()
            for path in folder.rglob("*")
            if path.is_file()
            and path.name != SKILL_SOURCE_MARKER
            and path.resolve().is_relative_to(folder.resolve())
        )
        return JSONResponse({"files": files})

    # A skill's own files are typically short prose/scripts meant to be
    # read whole, not paginated -- this cap exists only to stop a genuinely
    # huge file (an accidentally-included data dump) from being sent whole
    # to the browser, matching Grep's and Glob's own "bounded, not
    # unlimited" caps elsewhere in this codebase.

    @router.get("/api/skills/{name}/files/{path:path}")
    async def get_skill_file_content(
        name: str, path: str, plugin: bool = False, source_id: str | None = None
    ) -> JSONResponse:
        folder = inventory().folder(name, plugin, source_id)
        if folder is None:
            return JSONResponse(
                {"error": "Skill not found. Refresh your installed skills."}, status_code=404
            )
        scope = WorkspaceScope(folder)
        try:
            file_path = scope.resolve(path)
        except PermissionError:
            return JSONResponse(
                {"error": "Path is outside this skill's own directory."}, status_code=400
            )
        if file_path.name == SKILL_SOURCE_MARKER or not file_path.is_file():
            return JSONResponse(
                {"error": "File not found. Refresh the file list."}, status_code=404
            )
        size = file_path.stat().st_size
        if size > _SKILL_FILE_PREVIEW_MAX_BYTES:
            return JSONResponse(
                {"error": f"File is {size:,} bytes -- too large to preview here."}, status_code=413
            )
        try:
            content = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return JSONResponse(
                {"error": "This file isn't UTF-8 text -- can't preview it here."}, status_code=415
            )
        return JSONResponse({"path": path, "content": content})

    @router.post("/api/skills/upload")
    async def upload_skill(file: UploadFile) -> JSONResponse:
        # The real half of Settings > Skills > Add > Upload skill (see
        # tools/skills.py's save_uploaded_plugin for the accepted shapes).
        # Always writes into settings.skills_dir, i.e.
        # always a "custom" skill -- there's no UI path to add a builtin
        # one, those only ever come from the package itself.
        content = await file.read()
        if len(content) > MAX_UPLOAD_BYTES:
            return JSONResponse({"error": "file too large (max 25MB)"}, status_code=413)
        try:
            previous = inventory()
            skill = previous.upload(file.filename or "", content)
        except SkillUploadError as exc:
            if str(exc).startswith("Unsupported file type"):
                message = "Unsupported file type. Use .md, .zip, .skill or .plugin."
            elif "already exists" in str(exc):
                message = "A skill or plugin with that name is already installed."
            elif (file.filename or "").lower().endswith(".md"):
                message = "Check the SKILL.md frontmatter and upload a valid skill."
            else:
                message = "Upload a valid skill archive with a SKILL.md file."
            return JSONResponse({"error": message}, status_code=400)
        current = inventory()
        current.keep_choices(previous)
        if isinstance(skill, Path):
            return JSONResponse(current.packages()[skill])
        return JSONResponse(
            _skill_row(
                skill,
                "custom",
                current.selected[skill.name].dir == skill.dir
                and skill.name not in disabled_skill_names(settings.state_dir),
            )
        )

    _export_routes(router, state)
    return router
