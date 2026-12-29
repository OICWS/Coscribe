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

from ...state_files import read_state
from ...tools import (
    SKILL_SOURCE_MARKER,
    PluginSources,
    SkillCatalogError,
    SkillInfo,
    SkillUploadError,
    WorkspaceScope,
    all_skills,
    build_browser_tools,
    enabled_skill_names,
    get_plugin,
    install_plugin,
    load_catalog,
    load_mcp_server_configs,
    plugin_file,
    remove_skill,
    save_uploaded_skill,
    set_skill_enabled,
    skill_source,
)
from ..connector_catalog import MCP_CATALOG
from ..schemas import (
    PluginSourceAdd,
    SkillEnabledUpdate,
)
from ..state import AppState
from .shared import MAX_UPLOAD_BYTES


def _skill_row(skill: SkillInfo, source: str, enabled: bool) -> dict[str, Any]:
    updated = datetime.fromtimestamp((skill.dir / "SKILL.md").stat().st_mtime, UTC)
    return {
        "name": skill.name,
        "identity": skill.identity,
        "conflict": skill.ambiguous,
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
    remote = "repo" in plugin
    return {
        **{key: plugin[key] for key in ("title", "author", "version", "description", "skills")},
        **{key: plugin[key] for key in ("revision", "status", "license_file") if plugin.get(key)},
        **({"source_path": plugin.get("path", "")} if remote else {}),
        "id": f"gh:{owner}:{name}:{plugin['name']}",
        "repo": plugin.get("repo", source["repo"]),
        "license": plugin.get("license", ""),
        "components": plugin.get("components", []),
        "commit": plugin.get("commit") if remote else source["commit"],
        "marketplace_commit": source["commit"] if remote else None,
        "updated": "" if remote else source["updated"][:10],
        "files": plugin["files"],
        "skill_paths": plugin["skill_paths"],
        "source": source["repo"],
    }


def _official_install(root: Path, name: str) -> bool:
    marker = read_state(root / name / SKILL_SOURCE_MARKER, dict)
    return marker.get("name") == name and bool(marker.get("repo"))


def _matches_source(plugin: dict[str, Any], marker: dict[str, Any]) -> bool:
    return (
        marker.get("marketplace", marker.get("repo")) == plugin["source"]
        and marker.get("repo") == plugin["repo"]
        and marker.get("path") == plugin.get("source_path")
        and marker.get("plugin") == plugin["id"].split(":", 3)[3]
    )


def _added_count(plugin: dict[str, Any], installed: dict[str, SkillInfo], folder: Path) -> int:
    # Folder names survive a change to the name declared in front matter.
    paths = {
        s.dir.relative_to(folder).as_posix()
        for s in installed.values()
        if s.dir == folder or s.plugin_dir == folder
    }
    return len(paths.intersection(plugin["skill_paths"]))


def _find_plugin(state_dir: Path, plugin_id: str) -> dict[str, Any]:
    if not plugin_id.startswith("gh:"):
        return get_plugin(plugin_id)
    return _source_plugin(*PluginSources(state_dir).plugin(plugin_id))


def _plugin_file(state_dir: Path, plugin: dict[str, Any], path: str) -> bytes:
    if plugin.get("source"):
        return PluginSources(state_dir).file(
            plugin["id"], path, commit=plugin.get("revision", plugin["commit"])
        )
    return plugin_file(plugin["id"], path)


def _install_plugin(
    state_dir: Path, skills_dir: Path, plugin_id: str, commit: str | None = None
) -> list[str]:
    if plugin_id.startswith("gh:"):
        return PluginSources(state_dir).install(skills_dir, plugin_id, commit=commit)
    return install_plugin(skills_dir, plugin_id)


def _source_routes(router: APIRouter, state: AppState) -> None:
    """A source the person adds to Discover: a GitHub repository with a marketplace.json."""

    def sources() -> PluginSources:
        return PluginSources(state.settings.state_dir)

    async def list_sources() -> list[dict[str, Any]]:
        return [_source_row(s) for s in sources().sources()]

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

    async def resolve_skill_plugin(plugin_id: str) -> JSONResponse:
        try:
            source, plugin = await asyncio.to_thread(sources().resolve, plugin_id)
        except SkillCatalogError:
            return JSONResponse(
                {"error": "The source changed. Refresh the plugin."}, status_code=409
            )
        return _plugin_detail(state, _source_plugin(source, plugin))

    router.add_api_route(
        "/api/skills/plugins/{plugin_id}/resolve", resolve_skill_plugin, methods=["POST"]
    )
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
        folder = all_skills(state.settings.skills_dir).folder(name, plugin, source_id)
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
    }


def _connector_draft(
    parts: list[dict[str, Any]], path: str, kind: str, name: str
) -> dict[str, Any] | None:
    if kind not in ("connector", "mcp"):
        return None
    for part in parts:
        if (part["path"], part["kind"], part["name"]) != (path, kind, name):
            continue
        if url := part.get("endpoint"):
            return {"server_url": url}
        args = part.get("args", [])
        if (
            part.get("command")
            and isinstance(args, list)
            and all(isinstance(arg, str) for arg in args)
        ):
            return {"command": part["command"], "args": args}
    return None


def _package_routes(router: APIRouter, state: AppState) -> None:
    def builtin_plugins() -> list[dict[str, Any]]:
        tools = [tool.__name__ for tool in build_browser_tools("__settings__")]
        return [{"id": "browser", "tools": tools}]

    def packages() -> list[dict[str, Any]]:
        settings = state.settings
        items = all_skills(settings.skills_dir).packages()
        path = settings.mcp_config_path
        configured = (
            load_mcp_server_configs(path, settings.state_dir, fill_secrets=False)
            if path and path.is_file()
            else {}
        )
        catalog = {
            entry["server_url"]: entry["name"] for entry in MCP_CATALOG if entry.get("server_url")
        }
        for package in items:
            for part in package["components"]:
                if part["kind"] not in ("mcp", "connector"):
                    continue
                name = part["name"]
                config = configured.get(name, {})
                url = part.pop("endpoint", None)
                command = part.pop("command", None)
                args = part.pop("args", [])
                service = catalog.get(url)
                if (url and url == config.get("server_url")) or (
                    command and command == config.get("command") and args == config.get("args", [])
                ):
                    part["server"] = name
                elif service and service not in configured:
                    part["catalog"] = service
                elif service and configured[service].get("server_url") == url:
                    part["server"] = service
                elif url or command:
                    part["setup"] = True
        return items

    def connector_setup(source_id: str, path: str, kind: str, name: str) -> JSONResponse:
        """Read one declaration for confirmation. Never copy headers, env or saved credentials."""
        inventory = all_skills(state.settings.skills_dir)
        for package in inventory.packages():
            if package["source_id"] == source_id:
                draft = _connector_draft(package["components"], path, kind, name)
                if draft:
                    return JSONResponse(draft)
        return JSONResponse({"error": "Connector declaration unavailable."}, status_code=404)

    router.add_api_route("/api/skills/connector-setup", connector_setup, methods=["GET"])
    router.add_api_route("/api/skills/builtins", builtin_plugins, methods=["GET"])
    router.add_api_route("/api/skills/packages", packages, methods=["GET"])


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    settings = state.settings
    _source_routes(router, state)
    _package_routes(router, state)

    @router.get("/api/skills")
    async def get_skills() -> list[dict[str, Any]]:
        inventory = all_skills(settings.skills_dir)
        enabled = enabled_skill_names(settings.skills_dir, settings.state_dir)
        return [
            {
                **_skill_row(skill, skill_source(skill, set()), skill.call_name in enabled),
                **inventory.provenance(skill.plugin_dir or skill.dir),
                "source_id": inventory.key(skill.dir),
                "package_id": inventory.key(skill.plugin_dir) if skill.plugin_dir else None,
            }
            for skill in inventory
        ]

    @router.post("/api/skills/{name}/enabled")
    async def update_skill_enabled(
        name: str, payload: SkillEnabledUpdate, source_id: str | None = None
    ) -> JSONResponse:
        inventory = all_skills(settings.skills_dir)
        skill = inventory.lookup().get(name)
        if skill is None or (source_id is not None and inventory.key(skill.dir) != source_id):
            return JSONResponse(
                {"error": "Skill not found. Refresh your installed skills."}, status_code=404
            )
        set_skill_enabled(settings.state_dir, skill.identity, payload.enabled, legacy=skill.name)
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

    _catalog_routes(router, state)
    _file_routes(router, state)
    _export_routes(router, state)
    return router


_SKILL_FILE_PREVIEW_MAX_BYTES = 500_000


def _plugin_summary(
    root: Path, plugin: dict[str, Any], installed: dict[str, SkillInfo]
) -> dict[str, Any]:
    update = False
    if plugin.get("source"):
        folder = root / plugin["id"].split(":", 3)[3]
        marker = read_state(folder / SKILL_SOURCE_MARKER, dict)
        same = _matches_source(plugin, marker)
        added = _added_count(plugin, installed, folder) if same else 0
        # The marketplace can select different skills from the same upstream
        # tree. Its pin is known even before a branch in that tree is resolved.
        update = (
            same
            and plugin.get("status") in (None, "pending")
            and (
                marker.get("marketplace_commit") != plugin.get("marketplace_commit")
                or (plugin.get("commit") is not None and marker.get("commit") != plugin["commit"])
            )
        )
    else:
        added = sum(1 for name in plugin["skills"] if _official_install(root, name))
        same = bool(added) and added == len(plugin["skills"])
    return {
        "id": plugin["id"],
        **{
            k: plugin[k]
            for k in ("status", "revision", "source_path", "license_file")
            if k in plugin
        },
        "components": plugin.get("components", []),
        "commit": plugin.get("commit"),
        "installed": same,
        "update_available": update,
        "title": plugin["title"],
        "author": plugin["author"],
        "repo": plugin["repo"],
        "version": plugin["version"],
        "description": plugin["description"],
        "license": plugin["license"],
        "updated": plugin["updated"],
        "skills": plugin["skills"],
        "added": added,
        "source": plugin.get("source"),
    }


def _plugin_detail(state: AppState, plugin: dict[str, Any]) -> JSONResponse:
    descriptions = {s["name"]: s["description"] for s in load_catalog()["skills"]}
    paths = {
        Path(p).name or plugin["id"].split(":")[-1]: (Path(p) / "SKILL.md").as_posix()
        for p in plugin.get("skill_paths", [])
    }
    return JSONResponse(
        {
            **_plugin_summary(state.settings.skills_dir, plugin, state.skills_by_name()),
            "files": [f["path"] for f in plugin["files"]],
            "skill_details": [
                {
                    "name": n,
                    "description": "" if plugin.get("source") else descriptions.get(n, ""),
                    "path": paths.get(n, f"skills/{n}/SKILL.md"),
                }
                for n in plugin["skills"]
            ],
        }
    )


def _catalog_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings
    _skills_by_name = state.skills_by_name

    @router.get("/api/skills/plugins")
    async def get_skill_plugins() -> list[dict[str, Any]]:
        sources = await asyncio.to_thread(PluginSources(settings.state_dir).discover)
        added = [_source_plugin(s, p) for s in sources for p in s["plugins"]]
        installed = _skills_by_name()
        return [
            _plugin_summary(settings.skills_dir, p, installed)
            for p in [*load_catalog()["plugins"], *added]
        ]

    @router.get("/api/skills/plugins/{plugin_id}")
    async def get_skill_plugin(plugin_id: str) -> JSONResponse:
        try:
            plugin = await asyncio.to_thread(_find_plugin, settings.state_dir, plugin_id)
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Plugin not found. Refresh Discover and try again."}, status_code=404
            )
        return _plugin_detail(state, plugin)

    @router.get("/api/skills/plugins/{plugin_id}/files/{path:path}")
    async def get_skill_plugin_file(
        plugin_id: str, path: str, commit: str | None = None
    ) -> JSONResponse:
        try:
            plugin = await asyncio.to_thread(_find_plugin, settings.state_dir, plugin_id)
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Plugin not found. Refresh Discover and try again."}, status_code=404
            )
        if (commit or plugin.get("revision")) and commit != plugin.get(
            "revision", plugin.get("commit")
        ):
            return JSONResponse(
                {"error": "The source changed. Refresh the plugin."}, status_code=409
            )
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
            added = await asyncio.to_thread(
                _install_plugin, settings.state_dir, settings.skills_dir, plugin_id, commit
            )
        except SkillCatalogError:
            return JSONResponse(
                {"error": "Could not add the plugin. Check its source and installed skills."},
                status_code=400,
            )
        return JSONResponse({"added": added})


def _file_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings

    @router.get("/api/skills/{name}/files")
    async def get_skill_files(
        name: str, source_id: str | None = None, plugin: bool = False
    ) -> JSONResponse:
        # Backs the Skills settings tab's own file-tree browser (a skill
        # is a real directory -- SKILL.md plus whatever reference docs/
        # scripts it needs -- so "click a skill to see its folder" is a
        # real filesystem listing, not a database query). Flat list of
        # relative posix paths, same shape files.py's own Glob tool
        # already returns -- the frontend folds path segments into a tree
        # client-side rather than this endpoint building nested JSON.
        folder = all_skills(settings.skills_dir).folder(name, plugin, source_id)
        if folder is None:
            return JSONResponse(
                {"error": "Skill not found. Refresh your installed skills."}, status_code=404
            )
        files = sorted(
            path.relative_to(folder).as_posix()
            for path in folder.rglob("*")
            if path.is_file() and not path.is_symlink() and path.name != SKILL_SOURCE_MARKER
        )
        return JSONResponse({"files": files})

    # A skill's own files are typically short prose/scripts meant to be
    # read whole, not paginated -- this cap exists only to stop a genuinely
    # huge file (an accidentally-included data dump) from being sent whole
    # to the browser, matching Grep's and Glob's own "bounded, not
    # unlimited" caps elsewhere in this codebase.

    @router.get("/api/skills/{name}/files/{path:path}")
    async def get_skill_file_content(
        name: str, path: str, source_id: str | None = None, plugin: bool = False
    ) -> JSONResponse:
        folder = all_skills(settings.skills_dir).folder(name, plugin, source_id)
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

    _upload_route(router, state)


def _upload_route(router: APIRouter, state: AppState) -> None:
    settings = state.settings

    @router.post("/api/skills/upload")
    async def upload_skill(file: UploadFile) -> JSONResponse:
        # The real half of Settings > Skills > Add > Upload skill (see
        # tools/skills.py's save_uploaded_skill for the accepted shapes).
        # Always writes into settings.skills_dir, i.e.
        # always a "custom" skill -- there's no UI path to add a builtin
        # one, those only ever come from the package itself.
        content = await file.read()
        if len(content) > MAX_UPLOAD_BYTES:
            return JSONResponse({"error": "file too large (max 25MB)"}, status_code=413)
        try:
            skill = save_uploaded_skill(
                settings.skills_dir, file.filename or "", content, plugin=True
            )
        except SkillUploadError as exc:
            if str(exc).startswith("Unsupported file type"):
                message = "Unsupported file type. Use .md, .zip, .skill or .plugin."
            elif "already exists" in str(exc):
                message = "A skill or plugin with that name is already installed."
            elif "has no skill" in str(exc):
                message = "Not supported yet. This plugin has no usable skills or connectors."
            elif (file.filename or "").lower().endswith(".md"):
                message = "Check the SKILL.md frontmatter and upload a valid skill."
            else:
                message = "Upload a valid skill archive with a SKILL.md file."
            return JSONResponse({"error": message}, status_code=400)
        if isinstance(skill, Path):
            return JSONResponse({"name": skill.name, "description": "", "source": "custom"})
        return JSONResponse(_skill_row(skill, "custom", True))
