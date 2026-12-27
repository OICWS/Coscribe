from pathlib import Path

import pytest

from coscribe.needs_permission import NeedsPermission
from coscribe.tools._workspace import WorkspaceScope


def test_resolve_confines_relative_paths_to_root(tmp_path: Path) -> None:
    scope = WorkspaceScope(tmp_path / "ws")

    resolved = scope.resolve("notes/todo.txt")

    assert resolved == (tmp_path / "ws" / "notes" / "todo.txt").resolve()


def test_resolve_rejects_path_traversal_out_of_root(tmp_path: Path) -> None:
    scope = WorkspaceScope(tmp_path / "ws")

    with pytest.raises(PermissionError):
        scope.resolve("../outside.txt")


def test_resolve_rejects_absolute_path_with_no_extra_dirs(tmp_path: Path) -> None:
    scope = WorkspaceScope(tmp_path / "ws")
    outside = tmp_path / "outside.txt"

    with pytest.raises(PermissionError):
        scope.resolve(str(outside))


def test_extra_readable_allows_read_not_write(tmp_path: Path) -> None:
    extra = tmp_path / "extra"
    extra.mkdir()
    scope = WorkspaceScope(tmp_path / "ws", extra_readable=[extra])
    target = extra / "file.txt"

    assert scope.resolve(str(target)) == target.resolve()
    with pytest.raises(PermissionError):
        scope.resolve(str(target), write=True)


def test_extra_writable_allows_both(tmp_path: Path) -> None:
    extra = tmp_path / "extra"
    extra.mkdir()
    scope = WorkspaceScope(tmp_path / "ws", extra_writable=[extra])
    target = extra / "file.txt"

    assert scope.resolve(str(target)) == target.resolve()
    assert scope.resolve(str(target), write=True) == target.resolve()


def test_root_itself_is_always_writable_regardless_of_extra_dirs(tmp_path: Path) -> None:
    scope = WorkspaceScope(tmp_path / "ws", extra_readable=[tmp_path / "extra"])

    resolved = scope.resolve("note.txt", write=True)

    assert resolved == (tmp_path / "ws" / "note.txt").resolve()


def test_relative_reports_a_path_relative_to_whichever_root_it_is_under(tmp_path: Path) -> None:
    extra = tmp_path / "extra"
    extra.mkdir()
    scope = WorkspaceScope(tmp_path / "ws", extra_readable=[extra])

    assert scope.relative((tmp_path / "ws" / "a.txt").resolve()) == "a.txt"
    assert scope.relative((extra / "b.txt").resolve()) == "b.txt"


def test_unrelated_directory_is_rejected_even_with_extra_dirs_configured(tmp_path: Path) -> None:
    extra = tmp_path / "extra"
    extra.mkdir()
    elsewhere = tmp_path / "elsewhere"
    scope = WorkspaceScope(tmp_path / "ws", extra_readable=[extra])

    with pytest.raises(PermissionError):
        scope.resolve(str(elsewhere / "file.txt"))


def test_nested_root_preserves_folder_access_tiers(tmp_path: Path) -> None:
    writable, deletable = tmp_path / "outputs", tmp_path / "scratch"
    scope = WorkspaceScope(
        tmp_path / "new" / "workspace", extra_writable=[writable], extra_deletable=[deletable]
    )
    assert scope.root.is_dir()
    target = str(writable / "a")
    assert scope.resolve(target, write=True) == (writable / "a").resolve()
    with pytest.raises(PermissionError, match="Read, write and delete"):
        scope.resolve(target, delete=True)
    assert scope.resolve(str(deletable / "a"), delete=True) == (deletable / "a").resolve()


def test_relative_office_lock_is_readable_but_cannot_be_replaced(tmp_path: Path) -> None:
    from coscribe.tools.files import FileToolkit

    files = FileToolkit(tmp_path)
    lock = tmp_path / "~$Report.docx"
    lock.write_bytes(b"owner")
    assert files.read_file(lock.name) == "owner"
    with pytest.raises(PermissionError, match="lock file"):
        files.write_file(lock.name, "new")
    assert lock.read_bytes() == b"owner"


@pytest.mark.parametrize("name", ["~/x", "~user/x"])
def test_home_paths_still_expand_before_scope_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    home = tmp_path / "home"
    scope = WorkspaceScope(tmp_path / "workspace", extra_readable=[home])
    original = Path.expanduser

    def expand(path: Path) -> Path:
        return home / "x" if path == Path(name) else original(path)

    monkeypatch.setattr(Path, "expanduser", expand)
    assert scope.resolve(name) == (home / "x").resolve()
    with pytest.raises(PermissionError):
        scope.resolve(name, write=True)


def test_windows_separators_in_a_lock_name_do_not_hide_an_existing_lock(tmp_path: Path) -> None:
    scope = WorkspaceScope(tmp_path)
    folder = tmp_path / "reports"
    folder.mkdir()
    lock = folder / "~$draft.xlsx"
    lock.touch()
    name = r"reports\~$draft.xlsx"
    with pytest.raises(PermissionError, match="Office|Excel") as exc:
        scope.resolve(name, write=True)
    assert name in str(exc.value)
    assert scope.resolve("reports/~$draft.xlsx") == lock.resolve()
    with pytest.raises(PermissionError, match="lock file"):
        scope.resolve("reports/~$missing.xlsx", delete=True)


@pytest.mark.parametrize(
    "write, verb, access", [(False, "read", "read"), (True, "written to", "write")]
)
def test_an_outside_name_requests_only_the_needed_access(
    tmp_path: Path, write: bool, verb: str, access: str
) -> None:
    scope = WorkspaceScope(tmp_path / "workspace")
    outside = tmp_path / "selected"
    outside.mkdir()
    with pytest.raises(NeedsPermission) as caught:
        scope.resolve(str(outside / "new.xlsx"), write=write)
    assert caught.value.target == str(outside.resolve())
    assert f"cannot be {verb}" in caught.value.message
    assert "RequestFolderAccess" in str(caught.value)
    assert f'"access": "{access}"' in str(caught.value)


def test_running_tools_lose_removed_extra_folder_without_changing_root(tmp_path: Path):
    extra = tmp_path / "extra"
    folders = [extra]
    scope = WorkspaceScope(tmp_path / "first", extra_writable=folders)
    path = str(extra / "file.txt")
    with WorkspaceScope.track_extra_folders(folders):
        assert scope.resolve(path, write=True) == Path(path).resolve()
        folders.clear()
        with pytest.raises((PermissionError, NeedsPermission)):
            scope.resolve(path, write=True)
        assert scope.resolve("file.txt", write=True) == scope.root / "file.txt"


def test_mid_turn_grant_and_revocation_cover_both_generations_of_tools(tmp_path: Path):
    first, second = tmp_path / "original", tmp_path / "added"
    folders = [first]
    original = WorkspaceScope(tmp_path / "main", extra_writable=folders)
    with WorkspaceScope.track_extra_folders(folders):
        WorkspaceScope.grant_extra_folder(folders, second)
        refreshed = WorkspaceScope(original.root, extra_writable=folders)
        assert refreshed.resolve(str(second), write=True) == second.resolve()
        folders.clear()
        for scope, folder in [(original, first), (refreshed, first), (refreshed, second)]:
            with pytest.raises((PermissionError, NeedsPermission)):
                scope.resolve(str(folder), write=True)


@pytest.mark.parametrize("operation", ["read", "write"])
def test_workspace_operation_preserves_unrelated_files(tmp_path: Path, operation: str) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    scope = WorkspaceScope(root)
    note = root / "report.txt"
    note.write_text("before")
    other = tmp_path / "unrelated.txt"
    other.write_text("keep")
    target = scope.resolve(note.name, write=operation == "write")
    assert target == note
    if operation == "write":
        target.write_text("after")
    else:
        assert target.read_text() == "before"
    with pytest.raises(PermissionError):
        scope.resolve(str(other), write=operation == "write")
    assert other.read_text() == "keep"
    assert note.read_text() == ("after" if operation == "write" else "before")


@pytest.mark.parametrize("language", ["python", "node"])
def test_cached_script_tools_drop_revoked_grants_on_next_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, language: str
) -> None:
    from coscribe.tools.exec import node_scripts, scripts

    root, removed, kept = (tmp_path / name for name in ("work", "removed", "kept"))
    folders = [removed, kept]
    if language == "python":
        runner, build = scripts, scripts.build_script_tools
        monkeypatch.setattr(scripts, "ensure_script_env", lambda state: state)
    else:
        runner, build = node_scripts, node_scripts.build_node_script_tools
        monkeypatch.setattr(node_scripts, "ensure_node_env", lambda state: state)
    monkeypatch.setattr(runner, "require_capability", lambda *args: None)
    grants = []

    class Captured(Exception):
        pass

    def capture(state, *, writable, readable, **kwargs):
        grants.append((list(writable), list(readable)))
        raise Captured

    monkeypatch.setattr(runner, "for_scripts", capture)
    run = build(root, tmp_path, extra_writable=folders, extra_readable=folders)[0]
    level = "read-write"
    with WorkspaceScope.track_extra_folders(folders, lambda f: level if f in folders else None):
        with pytest.raises(Captured):
            run("", "check")
        folders.remove(removed)
        with pytest.raises(Captured):
            run("", "check")
        level = "read"
        with pytest.raises(Captured):
            run("", "check")
    assert grants == [
        ([root, removed, kept], [removed, kept]),
        ([root, kept], [kept]),
        ([root], [kept]),
    ]


async def test_cached_background_launches_drop_revoked_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.bookkeeping import background_tasks as background

    root, removed, kept = (tmp_path / name for name in ("work", "removed", "kept"))
    folders = [removed, kept]
    tools = {
        tool.__name__: tool
        for tool in background.build_background_task_tools(
            "thread", root, tmp_path, extra_writable=folders, extra_readable=folders
        )
    }
    guards = []
    grants = []

    def prepare(language, script, state, write_roots, env):
        guards.append(write_roots)
        return [], env, tmp_path, []

    async def contained(state, thread_id, root, argv, env, folders, *args):
        grants.append(folders)
        return {"task_id": "test"}

    async def command(state, thread_id, root, folders, *args):
        grants.append(folders)
        raise PermissionError("captured")

    monkeypatch.setattr(background, "_prepare_script", prepare)
    monkeypatch.setattr(background, "_start_contained", contained)
    monkeypatch.setattr(background, "start_command", command)
    level = "read-write"
    with WorkspaceScope.track_extra_folders(folders, lambda f: level if f in folders else None):
        folders.remove(removed)
        await tools["RunScriptInBackground"]("python", "", "check")
        with pytest.raises(PermissionError, match="captured"):
            await tools["RunCommandInBackground"]("check", "check")
        assert grants == [{"writable": [root, kept], "readable": [kept]}] * 2
        assert guards == [background.writable_roots(root, [kept])]
        level = "read"
        await tools["RunScriptInBackground"]("python", "", "check")
        with pytest.raises(PermissionError, match="captured"):
            await tools["RunCommandInBackground"]("check", "check")
    assert grants[2:] == [{"writable": [root], "readable": [kept]}] * 2
    assert guards[-1] == background.writable_roots(root, [])


def test_expanded_home_still_requires_a_grant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for variable in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(variable, str(home))
    scope = WorkspaceScope(tmp_path / "work", extra_readable=[home])
    assert scope.resolve("~/notes.txt") == home.resolve() / "notes.txt"
    with pytest.raises(PermissionError):
        scope.resolve("~/notes.txt", write=True)
