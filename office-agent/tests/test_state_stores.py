"""Every store that changes a JSON record of its own: a record it can't read is left alone, and a
damaged one is kept beside the one that replaces it."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from coscribe import state_files
from coscribe.code_runtime.permissions import CodePermissions
from coscribe.conversation.artifacts import ArtifactRegistry
from coscribe.conversation.board_edits import remember_board_edit
from coscribe.conversation.board_undo import intend_undo
from coscribe.conversation.chat_files import MadeFiles
from coscribe.conversation.connector_offer import OfferLog
from coscribe.conversation.folder_brief import FolderBriefs
from coscribe.conversation.thread_meta import ThreadMetaStore
from coscribe.conversation.workspace_folder import WorkspaceTrust
from coscribe.runtime import Environments, secret_store
from coscribe.runtime.secret_store import SecretStore
from coscribe.runtime_lg.mcp_oauth import _Storage
from coscribe.runtime_lg.workflow_agent import _Answers
from coscribe.state_files import StateUnreadable, keep_damaged, read_state, write_state
from coscribe.tools import document_files
from coscribe.tools.bookkeeping.connector_items import ConnectorItems
from coscribe.tools.bookkeeping.conversations import MessagingStore
from coscribe.tools.bookkeeping.selfwake import _Sequence
from coscribe.tools.bookkeeping.task_memory import TaskMemory
from coscribe.tools.bookkeeping.task_versions import TaskVersions
from coscribe.tools.bookkeeping.tasks import TaskToolkit
from coscribe.tools.bookkeeping.webhook_events import WebhookEvents
from coscribe.tools.connector_permissions import ConnectorPermissions
from coscribe.tools.exec import _private_folders
from coscribe.tools.exec.capabilities import Capabilities
from coscribe.tools.exec.command_sandbox import _read_profiles
from coscribe.tools.exec.isolation import FolderGrants
from coscribe.tools.office.pptx.engine import history
from coscribe.tools.plugin_sources import PluginSources
from coscribe.tools.skill_catalog import set_skill_enabled
from coscribe.web.connector_catalog import SeenTools

SRC = Path(__file__).parents[1] / "src" / "coscribe"
TASK = "0123456789ab"


def _artifact(root: Path, name: str) -> None:
    ArtifactRegistry(root)._adopt([str(root / f"{name}.docx")], [], "chat")


def _secret(root: Path, name: str) -> None:
    from .web.helpers import _install_fake_keyring

    with pytest.MonkeyPatch.context() as patch:
        _install_fake_keyring(patch)
        patch.setattr(secret_store, "keychain_available", lambda: True)
        SecretStore(root).save(name.upper() * 3, "a long value", ["example.com"])


def _made_file(root: Path, name: str) -> None:
    path = root / f"{name}.docx"
    path.write_bytes(b"x")
    MadeFiles(root, "chat").uploaded(path)


def _answers(root: Path, name: str) -> None:
    answers = _Answers(root, "step")
    answers.save({**answers.load(), name: {"answer": name}})


def _board(root: Path) -> Path:
    folder = root / "board.design"
    folder.mkdir(exist_ok=True)
    folder.with_name("board.design.json").write_text("{}", encoding="utf-8")
    page = folder / "a.html"
    page.write_text("<p>a</p>", encoding="utf-8")
    return page


def _profiles(root: Path, name: str) -> None:
    write_state(root / "profiles.json", {**_read_profiles(root), name: {}})


def _ledger(root: Path, name: str) -> None:
    ledger = _private_folders._ledger(root)
    _private_folders._write_ledger(root, {**ledger, name: ["S-1-1"]})


def _grants(root: Path, name: str) -> None:
    grants = FolderGrants(root)
    grants._grants[name] = SimpleNamespace(folder=name)  # type: ignore[assignment]
    grants._save()


def _deck_history(root: Path, name: str) -> None:
    page = root / "01.svg"
    page.write_text(f"<svg>{name}</svg>", encoding="utf-8")
    history.record_state(root, [page], "coscribe")


# Each adds something named so to its record; the record already holds another name.
CHANGES: dict[str, Callable[[Path, str], Any]] = {
    "code permissions": lambda r, n: CodePermissions(r, ("a", "b")).update({n: "allow"}),
    "artifacts": _artifact,
    "design edits": lambda r, n: remember_board_edit(_board(r), n, r / "state"),
    "design undo": lambda r, n: intend_undo(_board(r), "x", "<p>a</p>", n, r / "state"),
    "made files": _made_file,
    "connector offers": lambda r, n: OfferLog(r).mark(n, "gmail", "offered"),
    "folder briefs": lambda r, n: FolderBriefs(r).save(r / n, n, "1"),
    "folder trust": lambda r, n: WorkspaceTrust(r).accept(r / n),
    "thread meta": lambda r, n: ThreadMetaStore(r).update("chat", group=n, pinned=True),
    "groups": lambda r, n: ThreadMetaStore(r).add_group(n),
    "environments": lambda r, n: Environments(r).create({"name": n}, set()),
    "secrets": _secret,
    "oauth": lambda r, n: _Storage(r / "oauth.json", "srv")._save(n, n),
    "workflow answers": _answers,
    "connector items": lambda r, n: ConnectorItems(r).checked(TASK, error=n),
    "messages": lambda r, n: MessagingStore(r).append("chat", "other", n),
    "task memory": lambda r, n: TaskMemory(r).keep(TASK, {n: n}, "you"),
    "task versions": lambda r, n: TaskVersions(r).keep(TASK, {"name": n}, "you"),
    "webhook": lambda r, n: WebhookEvents(r).wait_for_sample(TASK, n == "a"),
    "connector permissions": lambda r, n: ConnectorPermissions(r).update(n, {"t": "ask"}),
    "private folders": _ledger,
    "sandbox profiles": _profiles,
    "folder grants": _grants,
    "capabilities": lambda r, n: Capabilities(r).set("files" if n == "a" else "scripts", False),
    "skills": lambda r, n: set_skill_enabled(r, n, False),
    "seen tools": lambda r, n: SeenTools(r).remember(n, ["t"]),
    "deck history": _deck_history,
    "wake order": lambda r, n: _Sequence(r).next(),
    "task list": lambda r, n: TaskToolkit("chat", r).create(n),
}


def _record_of(root: Path, change: Callable[[Path, str], Any]) -> Path:
    """The JSON file the change writes, holding "a"."""
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    change(root, "a")
    made = [
        p
        for p in root.rglob("*.json")
        if p.name != "board.design.json" and before.get(p) != p.read_bytes()
    ]
    assert len(made) == 1, made
    return made[0]


@pytest.mark.parametrize("name", CHANGES)
def test_a_record_that_cannot_be_read_now_is_not_written_over(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = _record_of(tmp_path, CHANGES[name])
    kept = record.read_bytes()
    read_text = Path.read_text

    def busy(self: Path, *args: Any, **kwargs: Any) -> str:
        if self == record:
            raise PermissionError("held by a scanner")
        return read_text(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", busy)
        try:
            CHANGES[name](tmp_path, "b")
        except OSError as error:
            assert isinstance(error, StateUnreadable) or name == "task list"
    assert record.read_bytes() == kept


@pytest.mark.parametrize("name", [n for n in CHANGES if n != "task list"])
@pytest.mark.parametrize("damage", [b'{"half": ', b"\xff\xfe\x00", b'"text"'])
def test_a_damaged_record_is_kept_beside_the_new_one(
    name: str, damage: bytes, tmp_path: Path
) -> None:
    record = _record_of(tmp_path, CHANGES[name])
    record.write_bytes(damage)
    CHANGES[name](tmp_path, "b")
    copies = list(record.parent.glob(f"{record.name}.damaged-*"))
    assert [c.read_bytes() for c in copies] == [damage]
    assert record.read_bytes() != damage


def test_a_damaged_task_list_is_refused_and_left(tmp_path: Path) -> None:
    record = _record_of(tmp_path, CHANGES["task list"])
    record.write_bytes(b"{")
    with pytest.raises(ValueError):
        CHANGES["task list"](tmp_path, "b")
    assert record.read_bytes() == b"{"


def test_plugin_sources_keep_the_others(tmp_path: Path) -> None:
    sources = PluginSources(tmp_path)
    sources._path.parent.mkdir(parents=True, exist_ok=True)
    sources._path.write_bytes(b"[")
    with pytest.raises(ValueError):
        sources.remove("owner/repo")
    assert [p.read_bytes() for p in sources._path.parent.glob("*.damaged-*")] == [b"["]


@pytest.mark.parametrize(
    ("name", "forget"),
    [
        ("made files", lambda r: MadeFiles(r, "chat").forget()),
        ("thread meta", lambda r: ThreadMetaStore(r).delete("chat")),
        ("messages", lambda r: MessagingStore(r).delete("chat")),
        ("connector items", lambda r: ConnectorItems(r).forget(TASK)),
        ("task memory", lambda r: TaskMemory(r).delete(TASK)),
        ("task versions", lambda r: TaskVersions(r).delete(TASK)),
        ("webhook", lambda r: WebhookEvents(r).forget(TASK)),
        ("oauth", lambda r: _Storage(r / "oauth.json", "srv").clear()),
    ],
)
def test_deleting_the_owner_deletes_the_damaged_copies(
    name: str, forget: Callable[[Path], None], tmp_path: Path
) -> None:
    record = _record_of(tmp_path, CHANGES[name])
    record.write_bytes(b"{")
    CHANGES[name](tmp_path, "b")
    forget(tmp_path)
    assert not list(record.parent.glob(f"{record.name}*"))


def test_a_deck_with_a_damaged_history_keeps_the_pages_and_can_be_built_again(
    tmp_path: Path,
) -> None:
    _deck_history(tmp_path, "a")
    root = tmp_path / history.HISTORY
    (root / "states.json").write_bytes(b"{")
    _deck_history(tmp_path, "b")
    assert (root / "1" / "01.svg").read_text(encoding="utf-8") == "<svg>a</svg>"
    assert [s["dir"] for s in history.read_log(tmp_path)["states"]] == ["2"]


def test_every_store_that_changes_a_record_is_in_the_list_above() -> None:
    """`read_state` without `changing` is for showing: a file that also writes must ask for it."""
    reads = [p for p in SRC.rglob("*.py") if "read_state(" in p.read_text(encoding="utf-8")]
    loose = [
        p.relative_to(SRC).as_posix()
        for p in reads
        if "write_state" in (text := p.read_text(encoding="utf-8")) and "changing=" not in text
    ]
    assert loose == []


# A replace outside the shared helper, and why it is not a state file.
_OWN_REPLACE = {
    "conversation/artifacts.py": "a method of the renames' own store",
    "conversation/connector_files.py": "replaces text",
    "code_runtime/client.py": "moves a full log aside",
    "code_runtime/install.py": "moves an unpacked program into place",
    "tools/_document_commit.py": "moves the person's document aside",
    "tools/_move_doc.py": "renames inside a private copy",
    "tools/document_files.py": "restores the person's document",
    "tools/libreoffice.py": "moves a converted file inside a scratch folder",
    "tools/office/pptx/engine/history.py": "rebuilds a private candidate deck",
    "tools/office/pptx/engine/import_preview.py": "moves a rendered picture",
    "tools/office/xlsx/build.py": "hands a finished workbook to the shared save",
    "tools/office/xlsx/guard.py": "hands a finished workbook to the shared save",
    "tools/office/xlsx/column_layout.py": "rewrites a private candidate workbook",
}


def test_no_module_replaces_a_state_file_its_own_way() -> None:
    """Windows refuses a plain replace while a scanner holds the file, and a plain write can stop
    half way: both are handled once, in `state_files.py`."""
    replaces = re.compile(r"\bos\.replace\(|\w\.replace\(\w+(?:\.\w+)?\)")
    writes = re.compile(r"write_text\(\s*json\.dumps|json\.dump\(")
    own, plain = set(), set()
    for path in SRC.rglob("*.py"):
        name = path.relative_to(SRC).as_posix()
        text = path.read_text(encoding="utf-8")
        if replaces.search(text):
            own.add(name)
        if writes.search(text):
            plain.add(name)
    assert own == {*_OWN_REPLACE, "state_files.py"}
    assert plain == {
        # Writes field IDs, types and locations to the JSON file named on the command line.
        "builtin_skills/pdf/skills/pdf-forms/scripts/extract_form_field_info.py",
        # Writes label, line and checkbox coordinates to the JSON file named on the command line.
        "builtin_skills/pdf/skills/pdf-forms/scripts/extract_form_structure.py",
        "tools/office/doc/comments.py",  # fills the file it then replaces with the shared retry
        "conversation/artifact_files.py",  # the list inside a private rollback folder
        "tools/_move_doc.py",  # a private copy
        "tools/exec/script_guard.py",  # one run's scratch folder
        "tools/plugin_sources.py",  # a staging folder
        "tools/skill_catalog.py",  # a staging folder
    }


def test_a_failed_write_leaves_the_old_record_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "a.json"
    write_state(record, {"a": 1})

    def full(*_: Any) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr(state_files, "os", SimpleNamespace(replace=full))
    with pytest.raises(OSError, match="No space"):
        write_state(record, {"a": 2})
    assert read_state(record, dict) == {"a": 1}
    assert list(tmp_path.iterdir()) == [record]


def test_a_record_that_cannot_be_copied_is_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "a.json"
    record.write_bytes(b"{")

    def refuse(*_: Any) -> None:
        raise PermissionError("no")

    monkeypatch.setattr(state_files, "os", SimpleNamespace(replace=refuse))
    with pytest.raises(StateUnreadable):
        read_state(record, dict, changing=True)
    with pytest.raises(StateUnreadable):
        keep_damaged(record)
    assert record.read_bytes() == b"{"


def test_a_record_with_a_byte_order_mark_is_read(tmp_path: Path) -> None:
    record = tmp_path / "a.json"
    record.write_bytes(b'\xef\xbb\xbf{"a": 1}')
    assert read_state(record, dict, changing=True) == {"a": 1}
    assert list(tmp_path.iterdir()) == [record]


@pytest.mark.parametrize("change", ["rename", "delete"])
def test_a_group_changes_for_all_its_conversations_or_none(
    change: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ThreadMetaStore(tmp_path)
    store.add_group("Incoming")
    for thread_id in ("a", "b", "c"):
        store.update(thread_id, group="Incoming" if thread_id != "c" else None)
    busy_file = store._path("b")
    read_text = Path.read_text

    def busy(self: Path, *args: Any, **kwargs: Any) -> str:
        if self == busy_file:
            raise PermissionError("held by a scanner")
        return read_text(self, *args, **kwargs)

    def run() -> None:
        if change == "rename":
            store.rename_group("Incoming", "Finished")
        else:
            store.delete_group("Incoming")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", busy)
        with pytest.raises(StateUnreadable):
            run()
    assert store.groups() == ["Incoming"]
    assert [store.get(t)["group"] for t in "abc"] == ["Incoming", "Incoming", None]

    run()
    after = "Finished" if change == "rename" else None
    assert store.groups() == ([after] if after else [])
    assert [store.get(t)["group"] for t in "abc"] == [after, after, None]


@pytest.mark.parametrize("change", ["rename", "delete"])
@pytest.mark.parametrize("refused", ["b.meta.json", "groups"])
def test_a_group_change_that_fails_half_way_is_taken_back(
    change: str, refused: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ThreadMetaStore(tmp_path)
    store.add_group("Incoming")
    for thread_id in "abc":
        store.update(thread_id, group="Incoming", kept=True)
    write = document_files.write_state_json
    names = {store._path("b").name: "b.meta.json", store._groups_path.name: "groups"}

    def full(path: Path, data: object, **kwargs: Any) -> None:
        if names.get(path.name) == refused:
            raise OSError("no space left")
        write(path, data, **kwargs)

    monkeypatch.setattr(document_files, "write_state_json", full)
    with pytest.raises(OSError):
        if change == "rename":
            store.rename_group("Incoming", "Finished")
        else:
            store.delete_group("Incoming")
    assert store.groups() == ["Incoming"]
    assert [store.get(t)["group"] for t in "abc"] == ["Incoming"] * 3


def test_a_deck_state_without_its_digest_does_not_stop_the_next_build(tmp_path: Path) -> None:
    _deck_history(tmp_path, "a")
    record = tmp_path / history.HISTORY / "states.json"
    log = json.loads(record.read_text(encoding="utf-8"))
    del log["states"][-1]["digest"]
    record.write_text(json.dumps(log), encoding="utf-8")
    _deck_history(tmp_path, "b")
    assert [s["dir"] for s in history.read_log(tmp_path)["states"]] == ["1", "2"]
