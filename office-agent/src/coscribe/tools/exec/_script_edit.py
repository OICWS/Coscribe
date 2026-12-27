"""The child edits one private copy. Only the host verifies and publishes (0076, 0084)."""

from __future__ import annotations

import json
import stat
from collections.abc import Callable, Sequence
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PureWindowsPath
from typing import Any
from uuid import uuid4

from ...runtime import current_agent
from .. import document_files
from .._document_commit import CommitFiles, SingleFileCommit, reserve_files
from .._file_locks import file_lock
from .._output_truncation import truncate_script_output
from .._revisions import OFFICE_SUFFIXES, Revisions, observations
from .._what_changed import after_a_tool
from .._workspace import WorkspaceScope
from . import _edit_scope, isolation
from ._edit_scope import Target
from .capabilities import Capabilities, require_capability
from .isolation import Isolation, IsolationRefused, edit_isolation, new_scratch_dir
from .running import Detachable, run_to_end, stop_with_turn
from .script_guard import blocked_write, without_guard_warnings

Command = Callable[[Path, Path], tuple[list[str], dict[str, str]]]


def _file(root: Path, name: str) -> Path:
    path = root / name
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or path.resolve(strict=True) != path
    ):
        raise ValueError("Expected one regular, unlinked file.")
    return path


class _ScriptEdit(SingleFileCommit):
    def __init__(
        self,
        root: Path,
        state: Path,
        thread: str | None,
        action: str,
        script: str,
        name: str,
        edits: list[Target],
        revisions: Revisions | None,
    ) -> None:
        self.root, self.state, self.thread = root.absolute(), state.resolve(), thread
        self.binding = self.root.resolve()
        self.name = name
        self.edits = edits
        self.observed = observations(revisions) if revisions is not None else {}
        args = {
            "path": name,
            "script_sha256": sha256(script.encode()).hexdigest(),
            "scope": [item.model_dump() for item in edits],
            "thread": thread,
        }
        identity = {"action": action, "actor": current_agent.get()}
        key = sha256(json.dumps([self.root.as_posix(), identity, args], sort_keys=True).encode())
        self.record = self.state / "script-commits" / (key.hexdigest() + ".json")
        super().__init__(args, {**identity, "operation_id": uuid4().hex}, self._persist_claim)
        self.report: dict[str, Any] = {
            "operation_id": self.evidence["operation_id"],
            "outcome": "refused",
            "base_sha256": None,
            "candidate_sha256": None,
            "requested": [],
            "allowed_consequences": [],
            "collateral": [],
            "unverified": [],
        }

    def resolve(self) -> CommitFiles:
        require_capability(self.state, "scripts", self.thread)
        workspace = WorkspaceScope(self.root, create_root=False)
        if not Capabilities(self.state).get()["files"] or self.binding != workspace.root:
            raise ValueError("Permission to edit this file is unavailable.")
        target = workspace.resolve(self.name, write=True)
        if target != _file(workspace.root, self.name):
            raise ValueError(self.changed)
        return CommitFiles({}, target)

    def _persist_claim(self, evidence: dict[str, Any]) -> None:
        # Until claim, a crash loses only a private draft. Never replace an interrupted
        # claim with the next capture before checking the live bytes under reservation.
        if "expected" in evidence:
            document_files.write_state_json(self.record, evidence, root=self.state)

    def begin(self) -> bool:
        self.files = self.resolve()
        path = self.files.target
        with file_lock(path), reserve_files(path):
            self.capture()
            self.original = path.read_bytes()
            digest = sha256(self.original)
            self.report["base_sha256"] = digest.hexdigest()
            if digest.hexdigest() != self.evidence["base"]["target"]:
                raise ValueError(self.changed)
            if document_files.state_path(self.state, self.record).exists():
                prior = json.loads(self.record.read_bytes())
                if not prior.get("verified") and prior["base"] != self.evidence["base"]:
                    self.evidence = prior
                    self.report = dict(prior["report"])
                    self.report = self.reconcile()
                    self.observed[path] = bytes.fromhex(prior["expected"])
                    return True
            if self.observed.get(path, digest.digest()) != digest.digest():
                raise ValueError("The document changed since you read it. Read it again.")
        self.compare = _edit_scope.bind(path.suffix.lower(), self.original, self.edits)
        return False

    def publish(self, work: Path) -> None:
        self.candidate = _file(work, self.name).read_bytes()
        self.report["candidate_sha256"] = sha256(self.candidate).hexdigest()
        self.report.update(self.compare(self.candidate))
        if self.report["collateral"] or self.report["unverified"] or not self.report["requested"]:
            raise ValueError("The candidate failed the edit comparison.")
        with file_lock(self.files.target):
            self.report = self.commit(self.files)
            self.observed[self.files.target] = bytes.fromhex(self.evidence["expected"])

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        stage.write_bytes(self.candidate)
        return {**self.report, "outcome": "verified"}

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return sha256(data.getbuffer()).hexdigest() == str(report["candidate_sha256"])


def run_edit(
    root: Path,
    state: Path,
    *,
    name: str | None,
    scope: list[Target] | None,
    action: str,
    script: str,
    description: str,
    timeout: float,
    detachable: Detachable | None,
    revisions: Revisions | None,
    command: Command,
    runtime: Sequence[Path] = (),
) -> dict[str, object]:
    if (
        not name
        or not scope
        or PureWindowsPath(name).anchor
        or ":" in name
        or any(
            part in {"", ".", ".."} or part.endswith((" ", "."))
            for part in name.replace("\\", "/").split("/")
        )
        or Path(name).suffix.lower() not in OFFICE_SUFFIXES
    ):
        raise ValueError("Specify one relative XLSX, PPTX or DOCX path and a non-empty scope.")
    thread = detachable.thread_id if detachable else None
    edit = _ScriptEdit(
        root,
        state,
        thread,
        action,
        script,
        name.replace("\\", "/"),
        _edit_scope.targets.validate_python(scope, strict=True),
        revisions,
    )
    result: dict[str, object] = {
        "exit_code": None,
        "stdout": "",
        "stderr": "",
        "timed_out": False,
    }
    with stop_with_turn(thread, edit.stop):
        try:
            if not edit.begin():
                _run(edit, script, description, timeout, detachable, command, runtime, result)
            result.update(files_written=[edit.name], files_created=[])
            path = edit.files.target
            after_a_tool(result, edit.name, edit.original, path, path)
        except Exception as exc:
            # Package parser errors can include document contents.
            if "expected" in edit.evidence:
                edit.report["outcome"] = "pending"
                result["error"] = edit.unknown
            elif isinstance(exc, ValueError):
                result["error"] = str(exc)
            else:
                result["error"] = "Could not verify this edit. No changes were published."
        result["receipt"] = edit.report
    return result


def _run(
    edit: _ScriptEdit,
    script: str,
    description: str,
    timeout: float,
    detachable: Detachable | None,
    command: Command,
    runtime: Sequence[Path],
    result: dict[str, object],
) -> None:
    spec = isolation.for_scripts(edit.state, writable=(), runtime=runtime, thread_id=edit.thread)
    if spec is None:
        raise IsolationRefused("This edit requires working Windows script isolation.")
    scratch = new_scratch_dir(edit.state, "edit_", private=True)
    try:
        work = scratch / "work"
        copy = work / edit.name
        copy.parent.mkdir(parents=True)
        copy.write_bytes(edit.original)
        python = edit.evidence["action"] == "RunPython"
        source = Isolation.script_inputs(scratch) / ("script.py" if python else "script.js")
        source.write_bytes(script.encode())
        argv, env = command(source, scratch)
        env.update(dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(scratch)))
        with edit_isolation(spec, scratch, edit.files.target) as private:
            ran = run_to_end(
                argv,
                str(work),
                env,
                timeout,
                language="python" if python else "node",
                description=description,
                script=script,
                scratch_dir=scratch,
                detachable=detachable,
                isolation=private,
            )
        stderr = ran.stderr if python else without_guard_warnings(ran.stderr)
        blocked, stderr = blocked_write(stderr)
        result.update(
            exit_code=ran.returncode,
            stdout=truncate_script_output(ran.stdout),
            stderr=truncate_script_output(stderr),
            timed_out=ran.timed_out,
        )
        if blocked or ran.returncode != 0 or ran.timed_out or ran.detached is not None:
            raise ValueError("The script did not complete a permitted foreground edit.")
        edit.publish(work)
    finally:
        Isolation.remove_run_dirs(scratch)
