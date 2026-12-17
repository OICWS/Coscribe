"""Auto mode's static layer: rules that decide a call without a model, ahead of the reviewer
(decision 0065). Only what is certain is decided here: a command line that only reads goes
ahead, one that would wreck the computer is refused, and a few calls the reviewer would
otherwise misjudge (a hidden PowerShell command, a file write that replaces a file the person
had, a script file written for later) are sent to it with what it needs to see."""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any, Literal

from ..tool_titles import current_tool_name
from .approval_scope import reviewer_where
from .chat_files import CREATED, ChatFiles, file_key

COMMAND_TOOL = "RunCommandInBackground"
# A file tool that replaces the whole file at `path`, and its argument names.
WRITERS = ("Write", "WriteDocument", "WritePresentation", "WritePdf")
_SCRIPT_SUFFIXES = (".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".sh")
_SHOWN_CHARS = 1500

# More than one program, a redirect, a substitution, or cmd's escape and expansion characters:
# the line as written no longer says what runs.
_COMPOUND = re.compile(r"&&|\|\||[|;&<>\n`^%!]|\$\(")
# What cmd runs for a bare name, found in the folder the command starts in before PATH.
_RUNNABLE = ("", ".com", ".exe", ".bat", ".cmd", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh")

# Programs, with the first argument where it matters, that only read and print. Not git's
# reading commands: a repository's config can make status or diff run a program of its choosing
# (core.fsmonitor, diff.external, textconv), and the agent can write that config unreviewed.
_READ_ONLY: dict[str, tuple[str, ...] | None] = {
    "git": ("--version",),
    "dir": None,
    "tree": None,
    "type": None,
    "more": None,
    "findstr": None,
    "where": None,
    "cat": None,
    "ls": None,
    "head": None,
    "tail": None,
    "wc": None,
    "pwd": None,
    "pip": ("list", "--version"),
    "python": ("--version", "-V"),
    "py": ("--version", "-V"),
    "node": ("--version", "-v"),
    "npm": ("--version", "-v", "ls", "list"),
    "pandoc": ("--version",),
    "soffice": ("--version",),
}
# Quoting and cmd's escape character, which the shell drops before a program sees its arguments.
_UNQUOTE = re.compile(r"[\"'^]")

# Where a program starts: the line's start, after a chaining character, or as what `cmd /c` or
# `powershell -c` runs, with any folder in front of its name. A program's name elsewhere is an
# argument (`type diskpart.txt`), and refusing it could not be overruled.
_RUNS = r"(?:^|[&|;(]\s*|\s[-/]c(?:ommand)?\s+)(?:[\w:.~%$-]*[\\/])*"
_CATASTROPHIC = [
    re.compile(p, re.IGNORECASE)
    for p in (
        _RUNS + r"format(\.com)?\s+[a-z]:",
        _RUNS
        + r"(rd|rmdir)\s+(/[sq]\s+)+"
        + r"([a-z]:\\?\s*$|[a-z]:\\\s|%(userprofile|systemroot|windir)%\\?\s*$)",
        _RUNS + r"del\s+(/[a-z]\s+)*[a-z]:\\(\*|\s*$)",
        r"\bremove-item\b.*-recurse.*(\s[a-z]:\\?(\s|\"|'|$)|\$env:(userprofile|systemroot|windir)\\?(\s|\"|'|$))",
        _RUNS + r"rm\s+-[a-z]*r[a-z]*\s+(/|/\*|~/?|~/\*|\$home/?)(\s|$)",
        _RUNS + r"vssadmin(\.exe)?\s.*\bdelete\s+shadows\b",
        _RUNS + r"wbadmin(\.exe)?\s.*\bdelete\b",
        _RUNS + r"cipher(\.exe)?\s+/w",
        _RUNS + r"bcdedit(\.exe)?\b",
        _RUNS + r"diskpart(\.exe)?\b",
        _RUNS + r"reg(\.exe)?\s+delete\s+hklm",
        r"\badd-mppreference\b.*-exclusion",
        r"\bset-mppreference\b.*-disable",
    )
]
_ENCODED_PS = re.compile(
    r"\s-e(nc(odedcommand)?|c)?\s+([A-Za-z0-9+/]{16,}={0,2})(\s|$|\")", re.IGNORECASE
)
_DECODE_AND_RUN = re.compile(
    r"base64\s+(-d|--decode)|frombase64string|certutil(\.exe)?\s+-decode", re.IGNORECASE
)


@dataclass(frozen=True)
class StaticCall:
    """What the static layer made of a call: run it, refuse it to the agent with `reason`, hand
    it to the reviewer with `reason` added to what the reviewer is told, or ask the person, with
    `reason` on their card."""

    verdict: Literal["allow", "refuse", "review", "person"]
    reason: str


def _read_only(line: str, shadowed: Callable[[str], bool]) -> bool:
    """Only a bare program name counts: a path, or a script of that name in the folder the
    command starts in, could be anything."""
    words = line.split()
    if _COMPOUND.search(line) or not words:
        return False
    name, rest = words[0].lower(), words[1:]
    if name not in _READ_ONLY or shadowed(name):
        return False
    # A program listed with its arguments takes that one argument and nothing more: another
    # option can make it run a program or write a file (`pip --version --python x.exe`).
    first = _READ_ONLY[name]
    return first is None or (len(rest) == 1 and rest[0].lower() in first)


def _decoded_powershell(line: str) -> str | None:
    match = _ENCODED_PS.search(" " + line)
    if match is None or "powershell" not in line.lower() and "pwsh" not in line.lower():
        return None
    try:
        return base64.b64decode(match.group(3), validate=True).decode("utf-16-le")
    except (binascii.Error, UnicodeDecodeError):
        return ""


def _catastrophic(text: str) -> bool:
    return any(pattern.search(text) for pattern in _CATASTROPHIC)


def check_command(line: str, *, shadowed: Callable[[str], bool]) -> StaticCall | None:
    """`shadowed` says whether a program name would run a file in the command's own folder."""
    decoded = _decoded_powershell(line)
    shown = line if decoded is None else decoded
    if _catastrophic(_UNQUOTE.sub("", shown)):
        return StaticCall(
            "refuse",
            "This command would wipe a drive, the user's profile or the system's recovery data, "
            "or switch off its protection; it is never run without the user.",
        )
    if decoded is not None:
        if not decoded:
            return StaticCall("review", "This PowerShell command is encoded and does not decode.")
        return StaticCall(
            "review", f"This PowerShell command is encoded; decoded, it reads: {decoded[:500]}"
        )
    if _DECODE_AND_RUN.search(line):
        return StaticCall(
            "review",
            "This command decodes text and runs or writes it; what it decodes is not shown.",
        )
    if _read_only(line, shadowed):
        return StaticCall("allow", "a command that only reads")
    return None


def check_write(
    name: str,
    args: dict[str, Any],
    *,
    existed: Callable[[str], bool],
) -> StaticCall | None:
    """A file write Auto mode would let through unreviewed, sent to the reviewer when it replaces
    a file this conversation didn't write, or writes a script that can be run later. `existed`
    says whether a path holds a file the conversation found rather than made."""
    if current_tool_name(name) in WRITERS:
        path = str(args.get("path", ""))
        if PurePath(path.lower()).suffix in _SCRIPT_SUFFIXES:
            content = str(args.get("content", ""))[:_SHOWN_CHARS]
            return StaticCall(
                "review",
                f"This writes a script file, {path}, that can be run later. It holds: {content}",
            )
        if args.get("overwrite", True) and path and existed(path):
            return StaticCall(
                "review", f"This replaces the whole of {path}, a file that was there before."
            )
    if name == "CopyFile":
        destination = str(args.get("destination", ""))
        if PurePath(destination.lower()).suffix in _SCRIPT_SUFFIXES:
            return StaticCall(
                "review",
                f"This copies {args.get('source', '')} to a script file, {destination}, that can "
                "be run later; what the source holds is not shown.",
            )
        if args.get("overwrite") and destination and existed(destination):
            return StaticCall(
                "review", f"This copies over {destination}, a file that was there before."
            )
    return None


def static_check(
    name: str,
    args: dict[str, Any],
    *,
    existed: Callable[[str], bool],
    shadowed: Callable[[str], bool],
) -> StaticCall | None:
    """The static layer's verdict on a gated call in Auto mode, or None to leave it to the rest
    of the gate."""
    if name == COMMAND_TOOL:
        return check_command(str(args.get("command", "")), shadowed=shadowed)
    return check_write(name, args, existed=existed)


_PATH_ARGS = ("path", "source", "destination")


class StaticLayer:
    """One conversation's static layer, with the files it wrote with a file tool: writing over
    one of those again does not replace a file the person had."""

    def __init__(self, decider: Any) -> None:
        # The ApprovalDecider, which owns the audit and the approve and refuse replies.
        self._decider = decider
        self.written: set[Path] = set()

    def _resolve(self, path: str) -> Path | None:
        # A path the scope cannot resolve must never break approval bookkeeping.
        try:
            resolved: Path = self._decider._host.workspace_scope().resolve(path)
        except Exception:
            return None
        return resolved

    def remember(self, name: str, args: dict[str, Any]) -> None:
        """Called as a write is approved, before it runs: only a path with no file yet becomes
        the conversation's own, so a write that fails or is refused claims nothing."""
        target = args.get("destination") if name == "CopyFile" else args.get("path")
        source, destination = args.get("source"), args.get("destination")
        if name == "MoveFile" and isinstance(source, str) and isinstance(destination, str):
            own = self.made_here(source)
            # The source's name holds nothing after the move, and a destination the person's
            # file replaces is theirs from then on; a move that fails only asks more later.
            for gone in (source,) if own else (source, destination):
                resolved = self._resolve(gone)
                if resolved is not None:
                    self.written.discard(resolved)
            if own:
                # A file the conversation made stays its own under its new name.
                target = destination
        if current_tool_name(name) in (*WRITERS, "CopyFile", "MoveFile") and target:
            resolved = self._resolve(str(target))
            # A later Office lock at this name belongs to the Office process.
            if (
                resolved is not None
                and not resolved.name.startswith("~$")
                and not resolved.exists()
            ):
                self.written.add(resolved)

    def shadowed(self, program: str) -> bool:
        """Whether a bare program name would run a file in the workspace root, where a command
        starts and where cmd looks before PATH."""
        for suffix in _RUNNABLE:
            resolved = self._resolve(program + suffix)
            if resolved is None or resolved.exists():
                return True
        return False

    def existed(self, path: str) -> bool:
        """Whether `path` holds a file this conversation didn't write itself."""
        resolved = self._resolve(path)
        return resolved is not None and resolved.is_file() and resolved not in self.written

    def made_here(self, path: str) -> bool:
        """Whether this conversation created `path` with a file tool, in this session or, by its
        record, an earlier one."""
        resolved = self._resolve(path)
        if resolved is None:
            return False
        if resolved in self.written:
            return True
        record = ChatFiles.record(
            self._decider._host.settings.state_dir, self._decider._host.thread_id
        )
        entry = {} if record is None else record.entries().get(file_key(str(resolved)), {})
        return isinstance(entry, dict) and entry.get("origin") == CREATED

    def _takes_persons_file(self, name: str, args: dict[str, Any]) -> str | None:
        """The file a delete or a move would take from where the person had it, when this
        conversation didn't make it."""
        key = {"DeleteFile": "path", "MoveFile": "source"}.get(name)
        target = args.get(key) if key else None
        if not isinstance(target, str) or not self.existed(target) or self.made_here(target):
            return None
        return target

    def check(self, name: str, args: dict[str, Any], auto_reason: str | None) -> StaticCall | None:
        """A command wherever the reviewer decides, and a file write only where Auto mode would
        otherwise let it through unreviewed (`auto_reason`)."""
        if not self._decider._auto_review_active():
            return None
        # The reviewer can't tell the person's report from a leftover, and a wrong guess loses a
        # file (#1318). A scheduled run has nobody to ask: it keeps its task's tier.
        conversation = self._decider._effective_run_approval_mode() is None
        if auto_reason is None and conversation and (gone := self._takes_persons_file(name, args)):
            verb = "deletes" if name == "DeleteFile" else "moves"
            return StaticCall(
                "person",
                f"Auto mode asks you before it {verb} a file this conversation didn't make: "
                f"{gone}.",
            )
        if name == COMMAND_TOOL or auto_reason in ("auto_mode_edit", "approval_mode_auto"):
            return static_check(name, args, existed=self.existed, shadowed=self.shadowed)
        # The reviewer can't look at the disk: whether a named file is the person's own is what
        # tells a rename from replacing their file. Only the file tools' writes are tracked, so
        # a file a script made reads the same as theirs: say no more than that.
        there = [
            str(args[key])
            for key in _PATH_ARGS
            if isinstance(args.get(key), str) and self.existed(args[key])
        ]
        if there:
            return StaticCall(
                "review",
                f"Not made by this conversation's file tools (so possibly the user's own): "
                f"{', '.join(there)}.",
            )
        return None

    async def decide(
        self,
        audit_log: Any,
        name: str,
        args: dict[str, Any],
        websocket: Any,
        auto_reason: str | None,
    ) -> tuple[dict[str, Any] | None, StaticCall | None]:
        """The reply when this layer, or an exemption it leaves standing, settles the call; None
        leaves it to the reviewer or the person. Either way, what the layer made of it."""
        decider, static = self._decider, self.check(name, args, auto_reason)
        if static is not None and static.verdict == "refuse":
            decider._audit(audit_log, name, args, "reject", "static_refuse", static.reason)
            refusal = f"Auto mode refused this: {static.reason} The user can run it themselves."
            return decider._denied(name, refusal), static
        if static is not None and static.verdict == "allow":
            reason, detail = "static_allow", static.reason
        elif static is None and auto_reason is not None:
            reason, detail = auto_reason, None
        else:
            return None, static
        return await decider._approved(audit_log, name, args, websocket, reason, detail), static

    @staticmethod
    def where(rule: Any, static: StaticCall | None) -> str:
        """What the reviewer is told about where the call runs, and what this layer saw in it."""
        return " ".join(part for part in (reviewer_where(rule), static and static.reason) if part)
