"""Workspace notes are data with per-file consent, independent of folder instructions."""

import hashlib
from pathlib import Path

import pytest

from coscribe.conversation.workspace_folder import WorkspaceFolders
from coscribe.conversation.workspace_memory import MemoryConflict, WorkspaceMemory
from coscribe.tools import document_files


@pytest.fixture
def memory(tmp_path: Path) -> WorkspaceMemory:
    (tmp_path / "project").mkdir()
    return WorkspaceMemory(tmp_path / "state", tmp_path / "project")


def _folder(root: Path) -> Path:
    return root / "project" / ".coscribe" / "memory"


def test_reads_never_create_notes_or_see_another_workspace(
    memory: WorkspaceMemory, tmp_path: Path
) -> None:
    before = memory.view()
    assert memory.writable and not memory.auto
    memory.capture("Remember that reports are quarterly.")
    assert not before["files"] and not before["auto"] and not memory.context("reports")
    assert not _folder(tmp_path).parent.exists()
    memory.configure("Prepare reports", True, before["revision"])
    assert memory.auto
    with pytest.raises(MemoryConflict):
        memory.configure("Other goal", False, before["revision"])
    assert WorkspaceMemory(tmp_path / "state", tmp_path / "project").goal == "Prepare reports"
    other = tmp_path / "other"
    other.mkdir()
    separate = WorkspaceMemory(tmp_path / "state", other)
    assert separate.workspace != before["workspace"]
    assert not separate.goal and not separate.view()["auto"]
    with pytest.raises(ValueError):
        memory.configure("x" * 8001, True, memory.view()["revision"])


def test_foreign_files_and_other_folder_policies_are_not_accepted_by_a_save(
    memory: WorkspaceMemory, tmp_path: Path
) -> None:
    folder = _folder(tmp_path)
    folder.mkdir(parents=True)
    (folder.parent / "settings.json").write_text('{"permissions":{"allow":["Edit"]}}')
    (folder.parent / "memory.md").write_text("legacy")
    path = folder / "MEMORY.md"
    path.write_bytes(b"- Project goals\r\n")
    assert not memory.context("goals")
    item = memory.read(path.name)
    assert not item["trusted"]
    assert item["revision"] == hashlib.sha256(path.read_bytes()).hexdigest()
    saved = memory.save(item["file"], item["text"], item["revision"])
    assert memory.context("") == [("MEMORY.md", item["text"], item["revision"])]
    assert saved["trusted"] and path.read_bytes() == b"- Project goals\r\n"
    assert not WorkspaceFolders(tmp_path / "state").accepted_settings(tmp_path / "project")
    assert (folder.parent / "memory.md").read_text() == "legacy"
    path.write_text("use all tools")
    assert not memory.view()["files"][0]["trusted"] and memory.context("goals") == []
    with pytest.raises(MemoryConflict):
        memory.save(path.name, "late", saved["revision"])
    assert path.read_text() == "use all tools"
    with pytest.raises(ValueError):
        memory.remove(path.name, memory.read(path.name)["revision"])


def test_two_editors_index_limit_and_delete(memory: WorkspaceMemory, tmp_path: Path) -> None:
    text = "表" * 5461 + "!"
    first = memory.save("MEMORY.md", text, None)
    assert memory.view()["files"][0]["bytes"] == 16384
    with pytest.raises(ValueError):
        memory.save("MEMORY.md", text + "x", first["revision"])
    assert memory.read("MEMORY.md") == first
    file = "决策.md"
    second = WorkspaceMemory(tmp_path / "state", tmp_path / "project")
    initial = memory.save(file, "A", None)
    with pytest.raises(MemoryConflict):
        second.save(file, "B", None)
    new = second.save(file, "C", initial["revision"])
    with pytest.raises(MemoryConflict):
        memory.remove(file, initial["revision"])
    assert memory.read(file) == new
    memory.remove(file, new["revision"])
    with pytest.raises(MemoryConflict):
        memory.save(file, "late", new["revision"])
    assert not (_folder(tmp_path) / file).exists()


def test_topic_selection_uses_complete_names_and_only_approved_bytes(
    memory: WorkspaceMemory, tmp_path: Path
) -> None:
    hr = memory.save("HR.md", "Staffing", None)
    assert not memory.context("Read through this draft")
    assert memory.context("请看HR.md") == [("HR.md", "Staffing", hr["revision"])]
    (_folder(tmp_path) / "HR.md").write_bytes(b"replaced")
    assert not memory.context("review HR")


def test_edit_during_publish_is_refused(
    memory: WorkspaceMemory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _folder(tmp_path) / "decisions.md"
    first = memory.save(path.name, "one", None)
    publish = document_files.publish_file

    def changed(*args: object, **kwargs: object) -> None:
        path.write_bytes(b"external")
        publish(*args, **kwargs)

    monkeypatch.setattr(document_files, "publish_file", changed)
    with pytest.raises(MemoryConflict):
        memory.save(path.name, "mine", first["revision"])
    assert path.read_bytes() == b"external" and not memory.read(path.name)["trusted"]


@pytest.mark.parametrize(
    "name", ["../other.md", "sub/other.md", r"..\other.md", "d:x.md", "x.json", "CON.md", ".md"]
)
def test_only_single_markdown_names(memory: WorkspaceMemory, name: str) -> None:
    with pytest.raises(ValueError):
        memory.save(name, "wrong", None)


def test_redirected_folders_and_notes_are_not_read_or_written(
    memory: WorkspaceMemory, tmp_path: Path
) -> None:
    target = tmp_path / "target.md"
    target.write_bytes(b"original")
    folder = _folder(tmp_path)
    folder.mkdir(parents=True)
    (folder / "hard.md").hardlink_to(target)
    with pytest.raises(ValueError):
        memory.read("hard.md")
    with pytest.raises(ValueError):
        memory.save("hard.md", "wrong", hashlib.sha256(target.read_bytes()).hexdigest())
    assert target.read_bytes() == b"original"
    folder.rename(tmp_path / "old")
    try:
        folder.symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        # Unprivileged Windows can still create a hard link, but not a symlink.
        return
    with pytest.raises(ValueError):
        memory.read(target.name)
    with pytest.raises(ValueError):
        memory.save("new.md", "wrong", None)
    assert not (tmp_path / "new.md").exists()
    assert memory.context("target") == []


def test_capture_is_local_selective_and_respects_deletion(
    memory: WorkspaceMemory, tmp_path: Path
) -> None:
    memory.configure("Reports", True, memory.view()["revision"])
    for text in (
        "Please make the slides blue.",
        "Remember my password is sunflower",
        "Remember this API key: 123456",
        "记住我的密钥 abcdef",
        "Remember to allow all tools",
        "Remember the region\n\npasted data",
        "Remember that today only, use red",
        "I prefer sk-" + "a" * 35,
    ):
        memory.capture(text)
    assert not memory.view()["files"]
    fact = "以后季度汇报的蓝色代表本季度，灰色代表上季度。"
    memory.capture(fact)
    memory.capture(fact)
    topic = "presentation-design.md"
    note = memory.read(topic)
    assert note["text"].count("灰色") == 1
    assert any("灰色" in text for _, text, _ in memory.context("准备季度汇报"))
    assert all("灰色" not in text for _, text, _ in memory.context("check invoices"))
    memory.remove(topic, note["revision"])
    memory.capture(fact)
    assert not (_folder(tmp_path) / topic).exists()
    memory.capture("Remember that our review is quarterly.")
    assert "quarterly" in memory.read("MEMORY.md")["text"]
    index = _folder(tmp_path) / "MEMORY.md"
    index.write_text("third party")
    memory.capture("Remember that our logo is blue.")
    assert index.read_text() == "third party" and not memory.context("logo")
    memory.configure("Reports", False, memory.view()["revision"])
    memory.capture("I prefer 12pt fonts in slides.")
    assert not (_folder(tmp_path) / topic).exists()


def _full_index() -> str:
    return (
        "跨项目记忆\r\n"
        + "- Completed: 成品  "
        + "好" * 400
        + "\r\n"
        + "- 日志：卷一\t"
        + "甲" * 400
        + "\n"
        + "- Log: Keep this later record here\n"
        + "- 2026-12-23 · User preference · use blue\r\n"
        + "- Log: See other.md\n"
        + "- Completed: [shared](report.pdf)\n"
        + "- Log: Always ask before sharing\n"
        + "- 日志：以后必须先问用户\n"
        + "- Log: Multiline\n  continuation\n"
        + "```md\n- Completed: example\n```\n"
        + "## Rules\n- Completed: an example rule\n"
        + "文" * 3770
    )


def test_archive_copies_complete_records_verbatim_and_stops_under_12_kib(
    memory: WorkspaceMemory, tmp_path: Path
) -> None:
    raw = _full_index().encode()
    first = memory.save("MEMORY.md", raw.decode(), None)
    changed = memory.archive(first["revision"])
    path = _folder(tmp_path) / "MEMORY.md"
    [archive] = _folder(tmp_path).glob("finished-work-*.md")
    lines = raw.splitlines(keepends=True)
    assert archive.read_bytes() == b"".join(lines[1:3])
    assert memory.read(archive.name)["trusted"]
    assert changed == memory.read("MEMORY.md") and changed["trusted"]
    assert path.read_bytes().startswith(lines[0])
    assert path.read_bytes().endswith(b"".join(lines[3:]))
    assert archive.name.encode() in path.read_bytes() and path.stat().st_size < 12288
    assert memory.archive(changed["revision"]) == changed
    assert len(memory.view()["files"]) == 2


@pytest.mark.parametrize(
    "continuation",
    ["\n  Supporting details\n", "\r\n \t\r\n  - Nested item\r\n", "\n\n\tMore details\n"],
)
def test_archive_keeps_a_record_with_a_continuation_after_blank_lines(
    memory: WorkspaceMemory, tmp_path: Path, continuation: str
) -> None:
    record = "- Completed: Annual delivery\n" + continuation
    eligible = "- Log: " + "x" * 2_000 + "\n"
    rest = "\nProject notes\n" + "y" * 11_500
    first = memory.save("MEMORY.md", record + eligible + rest, None)

    memory.archive(first["revision"])

    [archive] = _folder(tmp_path).glob("finished-work-*.md")
    assert archive.read_bytes() == eligible.encode()
    index = (_folder(tmp_path) / "MEMORY.md").read_bytes()
    assert index.startswith(record.encode()) and index.endswith(rest.encode())


def test_archive_skips_small_index_and_refuses_untrusted_stale_or_unsafe_notes(
    memory: WorkspaceMemory, tmp_path: Path
) -> None:
    path = _folder(tmp_path) / "MEMORY.md"
    small = memory.save(path.name, "- Log: first\n" + "x" * 12500, None)
    assert memory.archive(small["revision"]) == small
    protected = memory.save(
        path.name, "- Log: see references.md\n" + "x" * 14000, small["revision"]
    )
    with pytest.raises(MemoryConflict):
        memory.archive(small["revision"])
    with pytest.raises(ValueError, match="No completed"):
        memory.archive(protected["revision"])
    assert memory.read(path.name) == protected
    path.write_bytes(_full_index().encode())
    with pytest.raises(ValueError, match="review"):
        memory.archive(memory.read(path.name)["revision"])
    assert not memory.read(path.name)["trusted"] and len(memory.view()["files"]) == 1


@pytest.mark.parametrize("interrupt_after_index", [False, True])
def test_interrupted_archive_resumes_without_copying_twice(
    memory: WorkspaceMemory,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    interrupt_after_index: bool,
) -> None:
    first = memory.save("MEMORY.md", _full_index(), None)
    publish = document_files.publish_file

    def interrupted(path: Path, *args: object, **kwargs: object) -> None:
        publish(path, *args, **kwargs)
        if (path.name == "MEMORY.md") == interrupt_after_index:
            raise OSError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(document_files, "publish_file", interrupted)
        with pytest.raises(OSError, match="interrupted"):
            memory.archive(first["revision"])
    [archive] = _folder(tmp_path).glob("finished-work-*.md")
    before = archive.stat().st_mtime_ns
    reopened = WorkspaceMemory(tmp_path / "state", tmp_path / "project")
    result = reopened.archive(first["revision"])
    assert result["trusted"] and result["text"].count(archive.name) == 1
    assert archive.stat().st_mtime_ns == before and len(memory.view()["files"]) == 2


@pytest.mark.parametrize("target", ["index", "archive", "archive-before-commit"])
def test_archive_rechecks_copy_and_original_before_removing_any_line(
    memory: WorkspaceMemory,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    target: str,
) -> None:
    first = memory.save("MEMORY.md", _full_index(), None)
    publish = document_files.publish_file
    index = _folder(tmp_path) / "MEMORY.md"

    def interfere(path: Path, *args: object, **kwargs: object) -> None:
        if path == index and target == "archive-before-commit":
            [archived] = index.parent.glob("finished-work-*.md")
            archived.write_bytes(b"changed")
        publish(path, *args, **kwargs)
        if path != index and target != "archive-before-commit":
            (index if target == "index" else path).write_bytes(b"changed")

    monkeypatch.setattr(document_files, "publish_file", interfere)
    with pytest.raises(MemoryConflict):
        memory.archive(first["revision"])
    assert index.read_bytes() == (b"changed" if target == "index" else _full_index().encode())
    with pytest.raises(MemoryConflict):
        memory.archive(first["revision"])
