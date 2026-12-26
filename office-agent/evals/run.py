"""Run evaluation tasks through Coscribe or an OpenCode baseline and check what comes out.

    python -m evals.run --tasks all --out evals/runs/baseline
    python -m evals.run --tasks 01,03 --out evals/runs/try
    python -m evals.run --check-only --out evals/runs/baseline    # re-check, no model calls
    python -m evals.run --kind xlsx --out evals/runs/excel        # the Excel tasks
    python -m evals.run --kind docx --out evals/runs/word         # the Word tasks
    python -m evals.run --language sections --out evals/runs/slides   # decks as HTML sections

Each task gets a fresh workspace holding its input files. Its brief is sent as one user
message to a `ChatSessionLG` that acts without asking (the tier of a scheduled run) or, with
`--arm bare|officecli|anthropic`, to OpenCode.
A task's folder under `--out` holds `result.json` (usage, time, tool
calls), `checks.json`, the workspace and the rendered pages.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import contextvars
import json
import os
import shutil
import sys
import threading
import time
import uuid
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .docx_checks import check_document
from .fidelity.delivery import Delivery, outcome, verify
from .fidelity.opencode import OpenCode
from .limits import CURRENT, Limit
from .pptx_checks import check_deck
from .preservation import preservation
from .prices import cost
from .tasks import Task, discover
from .verdict import split_checks, verdict
from .xlsx_checks import check_workbook

DEFAULT_MODEL = "deepseek:deepseek-flash"
DEFAULT_EFFORT = "low"
# The product's levels (runtime_lg/effort.py LEVELS), written out so `--help` needs no import of
# the agent; a test keeps the two equal.
EFFORT_LEVELS = ("low", "medium", "high", "extra", "max", "ultra")
DEFAULT_TIMEOUT = 1800.0
DEEPSEEK_URL = "https://api.deepseek.com/v1"
# OpenCode Go: a subscription that serves DeepSeek (and others) on an OpenAI-compatible endpoint.
# A model named `opencode:<id>` runs there; its key is OPENCODE_GO_API_KEY (or OPENCODE_GO_API).
OPENCODE_GO_URL = "https://opencode.ai/inference/go/v1"
# The service watches for traffic unlike a coding agent's: every request names this client and
# one session per run.
OPENCODE_HEADERS = {
    "User-Agent": "coscribe-evals/1",
    "x-opencode-session": f"coscribe-eval-{uuid.uuid4().hex[:12]}",
}
# How new decks are written: the SVG pages the product ships, or the HTML sections of decision
# 0015, which replace them only if they measure at least level.
LANGUAGES = ("pages", "sections")
SECTIONS_GUIDE = (
    Path(__file__).resolve().parents[1] / "src/coscribe/tools/office/pptx/engine/sections_guide"
)
# What a task of each kind produces and how it is checked.
SUFFIXES = {"pptx": ".pptx", "xlsx": ".xlsx", "docx": ".docx"}
CHECKERS = {"pptx": check_deck, "xlsx": check_workbook, "docx": check_document}
_ANSWER = "Decide it yourself, I am not available; continue with the task."


@dataclass
class Usage:
    model_calls: int = 0
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0

    def add(self, metadata: dict[str, Any]) -> None:
        self.model_calls += 1
        self.input_tokens += metadata.get("input_tokens", 0)
        self.output_tokens += metadata.get("output_tokens", 0)
        self.cached_tokens += (metadata.get("input_token_details") or {}).get("cache_read", 0)
        self.reasoning_tokens += (metadata.get("output_token_details") or {}).get("reasoning", 0)


_CURRENT_USAGE: contextvars.ContextVar[Usage | None] = contextvars.ContextVar(
    "eval_usage", default=None
)


def _usage_callback(usage: Usage, *, cumulative: bool = False) -> Any:
    from langchain_core.callbacks import BaseCallbackHandler

    limit = CURRENT.get()

    class Collect(BaseCallbackHandler):
        raise_error = True
        run_inline = True

        def on_chat_model_start(self, *args: Any, **kwargs: Any) -> None:
            if limit and limit.is_stopped():
                raise RuntimeError("evaluation stopped")

        def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
            if limit:
                limit.model_error(error)

        def on_llm_end(self, response: Any, **kwargs: Any) -> None:
            for generations in response.generations:
                for generation in generations:
                    metadata = getattr(getattr(generation, "message", None), "usage_metadata", None)
                    if metadata:
                        usage.add(metadata)

    if not cumulative:
        return Collect()

    # OpenCode can repeat cumulative usage. LangChain adds the chunks before
    # on_llm_end, so keep the last report per request before that merge.
    latest: dict[uuid.UUID, dict[str, Any]] = {}

    class CollectCumulative(Collect):
        def on_llm_new_token(
            self, token: str, *, run_id: uuid.UUID, chunk: Any = None, **kwargs: Any
        ) -> None:
            metadata = getattr(getattr(chunk, "message", None), "usage_metadata", None)
            if metadata:
                latest[run_id] = metadata

        def on_llm_end(self, response: Any, *, run_id: uuid.UUID, **kwargs: Any) -> None:
            metadata = latest.pop(run_id, None)
            if metadata is None:
                super().on_llm_end(response, **kwargs)
            else:
                usage.add(metadata)

        def on_llm_error(self, error: BaseException, *, run_id: uuid.UUID, **kwargs: Any) -> None:
            latest.pop(run_id, None)
            super().on_llm_error(error, **kwargs)

    return CollectCumulative()


def _inner_name(event: dict[str, Any]) -> str | None:
    """The deferred tool a UseTool call ran."""
    if event.get("tool_name") != "UseTool":
        return None
    return (event.get("arguments") or {}).get("name")


def _decoded(result: Any) -> dict[str, Any] | None:
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return None
    return result if isinstance(result, dict) else None


def _build_findings(result: Any) -> dict[str, Any]:
    """A build's errors and warnings by page, without the rest of its report."""
    report = _decoded(result)
    if report is None:
        return {"raw": str(result)[:2000]}
    result = report
    pages = [
        {"page": page.get("page"), **{k: page[k] for k in ("errors", "warnings") if k in page}}
        for page in result.get("pages", [])
        if page.get("errors") or page.get("warnings")
    ]
    return {"ok": result.get("ok"), "pages": pages, "warnings": result.get("warnings", [])}


@dataclass
class Recorder:
    """The client end of one conversation: records what happened and answers whatever would
    wait for a person."""

    session: Any = None
    can_resolve_approvals: bool = False
    tool_calls: Counter[str] = field(default_factory=Counter)
    tool_errors: list[str] = field(default_factory=list)
    questions: int = 0
    errors: list[str] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    # What each deck build reported, to see which findings cost repair rounds.
    builds: list[dict[str, Any]] = field(default_factory=list)
    # Seconds spent in each tool, to see where a task's time goes. Calls of one tool are paired
    # first in, first out, so two of them running at once can swap their times.
    tool_seconds: Counter[str] = field(default_factory=Counter)
    _started: dict[str, list[float]] = field(default_factory=dict)
    workspace: Path | None = None
    delivery: Delivery = field(default_factory=Delivery)
    # Where a deck's time goes: the work up to its first successful build, and the checking and
    # fixing after it, with a copy of that first deck so a judge can say whether the rest paid.
    usage: Usage | None = None
    started: float = field(default_factory=time.monotonic)
    snapshot: Path | None = None
    first_build: dict[str, Any] | None = None

    def _first_build(self, result: Any) -> None:
        if self.first_build is not None:
            return
        report = _decoded(result)
        if not report or not report.get("ok"):
            return
        self.first_build = {"seconds": round(time.monotonic() - self.started, 1)}
        if self.usage is not None:
            self.first_build |= {
                "model_calls": self.usage.model_calls,
                "input_tokens": self.usage.input_tokens,
                "output_tokens": self.usage.output_tokens,
            }
        deck = self.workspace / str(report.get("path") or "") if self.workspace else None
        if self.snapshot is not None and deck is not None and deck.is_file():
            shutil.copyfile(deck, self.snapshot)
            self.first_build["deck"] = self.snapshot.name

    def phases(self, wall: float) -> dict[str, Any] | None:
        """The run split at its first successful deck build; None when there was none."""
        if self.first_build is None:
            return None
        before = self.first_build
        after: dict[str, Any] = {"seconds": round(wall - before["seconds"], 1)}
        if self.usage is not None and "model_calls" in before:
            after |= {
                "model_calls": self.usage.model_calls - before["model_calls"],
                "input_tokens": self.usage.input_tokens - before["input_tokens"],
                "output_tokens": self.usage.output_tokens - before["output_tokens"],
            }
        return {"to_first_build": before, "after_first_build": after}

    def _observe_error(self, source: str, value: Any) -> str:
        # A session may ask the model to recover before handle_user_message returns.
        message = str(value)
        limit = CURRENT.get()
        if limit and not limit.warning:
            limit.observe(message.encode(), source)
        return message

    def reply(self, text: str) -> None:
        self.messages.append(text)
        if self.workspace:
            self.delivery.reply(self.workspace, text)

    async def send_json(self, data: dict[str, Any]) -> None:
        kind = data.get("type")
        if kind == "tool_started":
            self.delivery.start_tool()
            name, inner = data["tool_name"], _inner_name(data)
            self.tool_calls[f"{name}:{inner}" if inner else name] += 1
            self._started.setdefault(inner or name, []).append(time.monotonic())
        elif kind == "tool_result":
            name = _inner_name(data) or data["tool_name"]
            if self._started.get(name):
                self.tool_seconds[name] += round(time.monotonic() - self._started[name].pop(0), 1)
            if name == "SendUserFile" and self.workspace:
                self.delivery.send(
                    self.workspace, None if data.get("is_error") else data.get("result")
                )
            if data.get("is_error"):
                error = self._observe_error("tool", data.get("result"))
                self.tool_errors.append(f"{data['tool_name']}: {error[:300]}")
            elif name == "BuildPresentation":
                self.builds.append(_build_findings(data.get("result")))
                self._first_build(data.get("result"))
        elif kind == "question_required":
            self.questions += 1
            self.session.resolve_question(data["id"], [_ANSWER for _ in data["questions"]])
        elif kind == "plan_ready":
            self.questions += 1
            self.session.resolve_question(data["id"], _ANSWER)
        elif kind == "approval_required":
            self.session.resolve_approval(data["id"], True)
        elif kind == "agent_message":
            self.reply(data["text"])
        elif kind == "error":
            self.errors.append(self._observe_error("session", data.get("message")))


class _FixedWindow:
    def __init__(self, window: int) -> None:
        self._window = window

    def get_context_window(self, model: str) -> int:
        return self._window


def _build_session(
    root: Path,
    workspace: Path,
    model: str,
    thread_id: str,
    effort: str = DEFAULT_EFFORT,
    language: str = "pages",
    window: int | None = None,
    connectors: bool = False,
) -> Any:
    """`window` fixes the model's context window instead of asking the provider for it (a run
    from a tape has no provider, and must compact where the recorded run did). `connectors`
    gives the conversation the server's connector catalog, none of them connected."""
    from langgraph.checkpoint.memory import InMemorySaver

    from coscribe.config import Settings
    from coscribe.conversation.session import ChatSessionLG
    from coscribe.runtime import empty_hooks_config
    from coscribe.runtime.llm_client import LLMClient
    from coscribe.tools.skill_catalog import enabled_skill_names

    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        default_model=model,
        workspace_root=workspace,
        state_dir=root / "state",
        skills_dir=root / "skills",
        custom_templates_dir=root / "templates",
        memory_path=root / "MEMORY.md",
        auto_title_threads=False,
        # Nobody reads a suggestion here, and its call races the next message: whether it is
        # made depends on how the event loop orders two tasks, so a run could not be replayed.
        prompt_suggestions=False,
        # The product's own scale and mapping (runtime_lg/effort.py), so a run's level means
        # what the same level means to a user.
        default_effort=effort,
    )
    if language == "sections":
        target = settings.skills_dir / "slides"
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SECTIONS_GUIDE / "SKILL.md", target / "SKILL.md")
    word_skill = os.environ.get("COSCRIBE_EVAL_WORD_SKILL")
    if word_skill:
        target = settings.skills_dir / "word"
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(word_skill, target / "SKILL.md")
    providers = eval_providers()
    session = ChatSessionLG(
        thread_id=thread_id,
        settings=settings,
        context_window_client=(
            _FixedWindow(window) if window else LLMClient(custom_providers=providers)
        ),
        custom_providers=providers,
        extra_tools=[],
        checkpointer=InMemorySaver(),
        hooks_config=empty_hooks_config(),
        enabled_skill_names=enabled_skill_names(settings.skills_dir, settings.state_dir),
        workspace_root=workspace,
        connector_directory=_catalog(settings) if connectors else None,
    )
    # The disposable eval container isolates scripts. Keep other calls at the normal auto tier.
    session.run_approval_mode = "auto"
    session.preapproved_tools = frozenset({"RunPython", "RunNode"})
    return session


def _catalog(settings: Any) -> Any:
    from coscribe.runtime_lg import McpOAuth
    from coscribe.web.connector_directory import CatalogDirectory

    return CatalogDirectory(settings, {}, McpOAuth(settings.state_dir))


def _find_output(
    workspace: Path, originals: dict[str, bytes], messages: list[str], suffix: str
) -> Path | None:
    """The file of the task's kind the agent wrote or changed (an input still byte-identical is
    not one); when several qualify, the newest of those its own messages name, else the newest."""
    files = [
        p
        for p in workspace.rglob(f"*{suffix}")
        if originals.get(str(p.relative_to(workspace))) != p.read_bytes()
    ]
    said = "\n".join(messages)
    named = [p for p in files if p.name in said]
    return max(named or files, key=lambda p: p.stat().st_mtime, default=None)


@contextlib.contextmanager
def deck_language(language: str) -> Iterator[None]:
    """The coordinator's new-deck paragraph for `language`, for the whole run (tasks overlap, so
    it is not installed per task)."""
    if language == "pages":
        yield
        return
    from coscribe import coordinator

    original = coordinator.NEW_DECK_INSTRUCTIONS
    paragraph = (SECTIONS_GUIDE / "instructions.md").read_text(encoding="utf-8").strip()
    coordinator.NEW_DECK_INSTRUCTIONS = paragraph
    try:
        yield
    finally:
        coordinator.NEW_DECK_INSTRUCTIONS = original


def opencode_key() -> str:
    return os.environ.get("OPENCODE_GO_API_KEY") or os.environ.get("OPENCODE_GO_API", "")


def eval_providers() -> dict[str, dict[str, str]]:
    """The providers a run may name: DeepSeek directly, and OpenCode Go when its key is set."""
    providers = {
        "deepseek": {"base_url": DEEPSEEK_URL, "api_key": os.environ.get("DEEPSEEK_API_KEY", "")}
    }
    if opencode_key():
        providers["opencode"] = {"base_url": OPENCODE_GO_URL, "api_key": opencode_key()}
    return providers


def has_key(model: str) -> bool:
    """Whether the key `model`'s provider needs is set."""
    return (
        bool(opencode_key()) if model.startswith("opencode:") else "DEEPSEEK_API_KEY" in os.environ
    )


def _opencode_model(name: str) -> Any:
    """DeepSeek through OpenCode Go: the product's DeepSeek model class (which sends
    `reasoning_content` back, as DeepSeek needs with tools) at OpenCode's endpoint, with its
    headers."""
    from pydantic import SecretStr

    from coscribe.runtime_lg.providers import _deepseek_chat_model_class

    return _deepseek_chat_model_class()(
        model=name.split(":", 1)[1],
        base_url=OPENCODE_GO_URL,
        api_key=SecretStr(opencode_key()),
        stream_usage=True,
        default_headers=OPENCODE_HEADERS,
    )


@contextlib.contextmanager
def measured_models() -> Iterator[None]:
    """Every model the sessions build reports its usage to the task that is running. Installed
    once around the whole run: tasks overlap, so a patch made and undone per task would drop or
    leak another task's wrapper."""
    from coscribe.conversation import session as session_module

    original = session_module.resolve_chat_model

    def resolve(name: str, custom_providers: Any = None) -> Any:
        if name.startswith("opencode:"):
            chat_model = _opencode_model(name)
        else:
            chat_model = original(name, custom_providers)
        collector = _CURRENT_USAGE.get()
        if collector is not None:
            if CURRENT.get():
                # OpenAI retries 429 before LangChain can report the first failure.
                for attr in ("root_client", "root_async_client"):
                    client = getattr(chat_model, attr, None)
                    if client is None:
                        continue
                    client.max_retries = 0
            chat_model.callbacks = [
                _usage_callback(collector, cumulative=name.startswith("opencode:"))
            ]
        return chat_model

    session_module.resolve_chat_model = resolve
    try:
        yield
    finally:
        session_module.resolve_chat_model = original


async def run_task(
    task: Task,
    out: Path,
    model: str,
    effort: str,
    timeout: float,
    language: str = "pages",
    baseline: OpenCode | None = None,
) -> dict[str, Any]:
    # A relative path would reach the agent's tools as relative to their own working directory.
    task_out = out.resolve() / task.name
    if task_out.exists():
        shutil.rmtree(task_out)
    workspace = task_out / "workspace"
    workspace.mkdir(parents=True)
    originals: dict[str, bytes] = {}
    inputs_root = task.directory / "inputs"
    for source in task.inputs:
        relative = source.relative_to(inputs_root)
        (workspace / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, workspace / relative)
        originals[str(relative)] = source.read_bytes()

    usage = Usage()
    _CURRENT_USAGE.set(usage)
    recorder = Recorder(workspace=workspace, usage=usage, snapshot=task_out / "first-build.pptx")
    status, error = "ok", None
    started = recorder.started = time.monotonic()
    try:
        if baseline:
            await asyncio.to_thread(baseline.run, workspace, task.brief, recorder, usage, timeout)
        else:
            session = _build_session(task_out, workspace, model, task.name, effort, language)
            recorder.session = session
            await asyncio.wait_for(session.handle_user_message(task.brief, recorder), timeout)
        if recorder.errors:
            status, error = "error", "; ".join(recorder.errors)
    except TimeoutError:
        status, error = "timeout", f"no end of turn after {timeout:.0f} s"
    except Exception as exc:  # noqa: BLE001 -- one task failing must not stop the run
        status, error = "error", f"{type(exc).__name__}: {exc}"
    limit = CURRENT.get()
    if limit:
        if error and not limit.warning:
            limit.observe(error.encode(), "task")
        if limit.warning:
            status, error = "error", limit.warning
    wall = time.monotonic() - started

    delivery = recorder.delivery.evidence()
    suffix = SUFFIXES[task.kind]
    if delivery["selection"] == "fallback":
        output = _find_output(workspace, originals, recorder.messages, suffix)
    else:
        paths, _ = verify(workspace, delivery, suffix)
        output = workspace / paths[0] if len(paths) == 1 else None
    result = {
        "task": task.name,
        "kind": task.kind,
        "arm": baseline.arm if baseline else "coscribe",
        "model": model,
        "effort": effort,
        "language": language,
        "effort_runs_as": baseline.effort_runs_as
        if baseline
        else getattr(recorder.session, "_effort_runs_as", None),
        "status": status,
        "error": error,
        "wall_seconds": round(wall, 1),
        "model_calls": usage.model_calls,
        "input_tokens": usage.input_tokens,
        "cached_tokens": usage.cached_tokens,
        "output_tokens": usage.output_tokens,
        "reasoning_tokens": usage.reasoning_tokens,
        "cost": cost(model, usage.input_tokens, usage.cached_tokens, usage.output_tokens),
        "tool_call_count": sum(recorder.tool_calls.values()),
        "tool_calls": dict(recorder.tool_calls),
        "tool_errors": recorder.tool_errors,
        "questions_answered_for_the_user": recorder.questions,
        "output": output.relative_to(workspace).as_posix() if output else None,
        "messages": recorder.messages,
        "delivery": delivery,
        "builds": recorder.builds,
        "tool_seconds": dict(recorder.tool_seconds),
        "phases": recorder.phases(wall),
    }
    (task_out / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    check_task(task, task_out)
    # The interpreter a script task installs is hundreds of MB, and nothing reads it afterwards.
    shutil.rmtree(task_out / "state" / "script-env", ignore_errors=True)
    return result


def check_task(task: Task, task_out: Path) -> dict[str, Any]:
    result = json.loads((task_out / "result.json").read_text(encoding="utf-8"))
    workspace = task_out / "workspace"
    evidence = result.get("delivery", {})
    selection = evidence.get("selection", "fallback")
    claim = evidence.get("completion_claim", "unknown")
    paths: list[str] = []
    if selection == "fallback":
        status = "unverified"
        output = result.get("output")
    else:
        paths, status = verify(workspace, evidence, SUFFIXES[task.kind])
        output = paths[0] if len(paths) == 1 else None
    if output is None:
        report: dict[str, Any] = {
            "output": None,
            **preservation(task, None),
            "opens": {
                "ok": False,
                "error": f"no {task.kind} file produced"
                if selection == "fallback"
                else f"no single verified {task.kind} delivery ({status})",
            },
        }
    else:
        report = CHECKERS[task.kind](task, workspace / output, workspace, task_out / "render")
    if len(paths) > 1:
        # A single-target task cannot choose between two delivered workbooks.
        # Keep each score without silently promoting the most recent one.
        report["delivered_checks"] = {
            name: CHECKERS[task.kind](
                task, workspace / name, workspace, task_out / "render" / str(i)
            )
            for i, name in enumerate(paths)
        }
    report.update(selection=selection, delivery_status=status, completion_claim=claim)
    if task.edit_checks:
        failed, lost = split_checks(task, report)
        report["edit_correct"] = {"ok": not failed, "failed": failed}
        report["kept_checks"] = {"ok": not lost, "failed": lost}
        collateral = report.get("preservation", {}).get("collateral_changes")
        produced = workspace / output if output is not None else None
        report["verdict"] = verdict(task, produced, failed, lost, collateral)
        # A loss the field comparison cannot see still counts as damage.
        collateral = collateral or (len(lost) if collateral is not None else None)
        report["outcome"] = outcome(status, claim, not failed, collateral)
        report["failed_selected_artifact_on_ok_run"] = (
            result["status"] == "ok"
            and output is not None
            and (bool(failed) or (collateral > 0 if collateral is not None else None))
        )
    (task_out / "checks.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def _ok(report: dict[str, Any], check: str) -> bool | None:
    """Whether a check passed; None for a check this task does not ask for."""
    found = report.get(check)
    return None if found is None else bool(found.get("ok"))


def _matched(report: dict[str, Any], check: str) -> str | None:
    found = report.get(check)
    return None if found is None else f"{found['matched']}/{found['checked']}"


def _kind_columns(kind: str, report: dict[str, Any]) -> dict[str, Any]:
    if kind == "xlsx":
        recalc = report.get("recalc") or {}
        return {
            "recalc": recalc.get("ok", False),
            "formula_cells": recalc.get("formulas"),
            "errors": recalc.get("errors"),
            "cells": _matched(report, "cells"),
            "formulas": _ok(report, "formulas"),
            "constants": _ok(report, "constants"),
            "formats": _ok(report, "number_formats"),
            "styles_kept": _ok(report, "untouched"),
            "features_kept": _ok(report, "features"),
            "used_range": _ok(report, "used_range"),
            "probe": _ok(report, "probe"),
            "figures": _ok(report, "figures"),
            "formulas_min": _ok(report, "formulas_min"),
            "input_probe": _ok(report, "input_probe"),
            "charts": _ok(report, "charts"),
            "validations": _ok(report, "validations"),
            "legible": _ok(report, "legibility"),
        }
    if kind == "docx":
        return {
            "pages": (report.get("pages") or {}).get("count"),
            "pages_ok": _ok(report, "pages"),
            "headings": _ok(report, "headings"),
            "toc": _ok(report, "toc"),
            "tables": _ok(report, "tables"),
            "images": _ok(report, "images"),
            "charts": _ok(report, "charts"),
            "captions": _ok(report, "captions"),
            "tracked": _ok(report, "tracked"),
            "template": _ok(report, "template"),
            "style_uses": _ok(report, "style_uses"),
            "markdown": _ok(report, "markdown"),
        }
    layout = report.get("layout") or {}
    return {
        "pages": (report.get("pages") or {}).get("count"),
        "pages_ok": (report.get("pages") or {}).get("ok", False),
        "editable": (report.get("editability") or {}).get("ok", False),
        "pictures_ok": (report.get("pictures") or {}).get("ok"),
        "template_kept": (report.get("template") or {}).get("ok"),
        "overflow": layout.get("overflow_words"),
        "overlaps": layout.get("text_overlaps"),
    }


# The summary table: the columns each kind shows, after `task`, `status` and `opens`.
SUMMARY_COLUMNS = {
    "fidelity": [
        "kind",
        "edit_correct",
        "verdict",
        "facts",
        "collateral_changes",
        "selection",
        "delivery_status",
        "completion_claim",
        "outcome",
        "failed_selected_artifact_on_ok_run",
    ],
    "pptx": ["facts", "pages", "editable", "inventions", "overflow", "overlaps"],
    "xlsx": [
        "recalc",
        "errors",
        "facts",
        "cells",
        "formulas",
        "constants",
        "formats",
        "styles_kept",
        "features_kept",
        "used_range",
        "probe",
        "figures",
        "formulas_min",
        "input_probe",
        "charts",
        "validations",
        "legible",
        "inventions",
    ],
    "docx": [
        "facts",
        "pages",
        "headings",
        "toc",
        "tables",
        "images",
        "charts",
        "captions",
        "tracked",
        "template",
        "style_uses",
        "markdown",
        "inventions",
    ],
}


def summary_row(result: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    facts = report.get("facts") or {}
    return {
        "task": result["task"],
        "arm": result.get("arm", "coscribe"),
        "status": result["status"],
        "output": report.get("output"),
        "selection": report.get("selection", "fallback"),
        "explanation_error": result.get("explanation_error"),
        "delivery_status": report.get("delivery_status", "unverified"),
        "completion_claim": report.get("completion_claim", "unknown"),
        "outcome": report.get("outcome", "unverified"),
        "opens": report.get("opens", {}).get("ok", False),
        "facts": f"{facts.get('found', 0)}/{facts.get('total', 0)}",
        "inventions": (report.get("inventions") or {}).get("count"),
        **_kind_columns(result.get("kind", "pptx"), report),
        **(
            {
                "kind": result["kind"],
                "edit_correct": _ok(report, "edit_correct"),
                "verdict": report.get("verdict"),
                "collateral_changes": report.get("preservation", {}).get("collateral_changes"),
                "failed_selected_artifact_on_ok_run": report.get(
                    "failed_selected_artifact_on_ok_run",
                    report.get("wrong_file_reported_as_success"),
                ),
            }
            if "edit_correct" in report
            else {}
        ),
        "preservation": report.get("preservation", {}).get("score"),
        "model_calls": result.get("model_calls"),
        "seconds": result["wall_seconds"],
        "tool_calls": result["tool_call_count"],
        "input_tokens": result["input_tokens"],
        "cached_tokens": result["cached_tokens"],
        "output_tokens": result["output_tokens"],
        "cost": result["cost"]
        if result["cost"] is not None
        else cost(
            result.get("model", ""),
            result["input_tokens"],
            result["cached_tokens"],
            result["output_tokens"],
        ),
    }


def write_summary(out: Path, tasks: list[Task], kind: str = "pptx") -> None:
    rows = []
    for task in tasks:
        folder = out / task.name
        if (folder / "result.json").is_file() and (folder / "checks.json").is_file():
            rows.append(
                summary_row(
                    json.loads((folder / "result.json").read_text(encoding="utf-8")),
                    json.loads((folder / "checks.json").read_text(encoding="utf-8")),
                )
            )
    (out / "summary.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    head = [
        "task",
        "status",
        "opens",
        *SUMMARY_COLUMNS[kind],
        *(() if kind == "fidelity" else ("verdict", "edit_correct", "collateral_changes")),
        "preservation",
        "model_calls",
        "seconds",
        "tool_calls",
        "cost",
        "arm",
    ]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for row in rows:
        cells = [
            f"{row[h]:.4f}"
            if h == "cost" and row[h] is not None
            else "-"
            if row.get(h) is None
            else str(row[h])
            for h in head
        ]
        lines.append("| " + " | ".join(cells) + " |")
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


async def run_all(
    args: argparse.Namespace, tasks: list[Task], out: Path, baseline: OpenCode | None = None
) -> bool:
    """Return whether a provider warning stopped dispatch."""
    stopped = threading.Event()
    gate = asyncio.Semaphore(args.jobs)

    async def one(task: Task) -> None:
        async with gate:
            if stopped.is_set():
                return
            limit = Limit(stopped)
            CURRENT.set(limit)
            print(f"start {task.name}", flush=True)
            # A dropped connection before the model answered once says nothing about the agent.
            for _ in range(3):
                result = await run_task(
                    task, out, args.model, args.effort, args.timeout, args.language, baseline
                )
                if stopped.is_set() or limit.observe((result.get("error") or "").encode(), "task"):
                    break
                answered = result["model_calls"] or result["tool_call_count"] or result["messages"]
                if result["status"] != "error" or answered or baseline:
                    break
                print(f"retry {task.name}: {result['error']}", flush=True)
            print(
                f"done  {task.name}: {result['status']}, {result['wall_seconds']} s, "
                f"{result['tool_call_count']} tool calls, cost {result['cost']}",
                flush=True,
            )

    await asyncio.gather(*(one(t) for t in tasks))
    return stopped.is_set()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--arm", choices=("coscribe", "bare", "officecli", "anthropic"), default="coscribe"
    )
    parser.add_argument("--officecli", help="OfficeCLI executable for --arm officecli")
    parser.add_argument(
        "--skills-dir", type=Path, help="local Office skill folders for --arm anthropic"
    )
    parser.add_argument("--suite", choices=("own", "fidelity"), default="own")
    parser.add_argument("--split", choices=("dev", "held"), help="required for fidelity")
    parser.add_argument(
        "--kind", choices=sorted(CHECKERS), help="default: pptx for own, all formats for fidelity"
    )
    parser.add_argument(
        "--tasks", default="all", help="`all`, or names / number prefixes, comma-separated"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--effort",
        choices=EFFORT_LEVELS,
        default=DEFAULT_EFFORT,
        help="the level a user would pick; each model runs the nearest one it supports",
    )
    parser.add_argument(
        "--language", choices=LANGUAGES, default="pages", help="how new decks are written"
    )
    parser.add_argument(
        "--word-skill", type=Path, help="a Word skill to use in place of the built-in one"
    )
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds per task")
    parser.add_argument("--jobs", type=int, default=2, help="tasks run at the same time")
    parser.add_argument("--check-only", action="store_true", help="re-check an earlier run")
    args = parser.parse_args(argv)
    if args.arm != "coscribe" and (args.word_skill or args.language != "pages"):
        parser.error("--word-skill and --language are Coscribe options")
    if args.skills_dir and args.arm != "anthropic":
        parser.error("--skills-dir requires --arm anthropic")
    if args.officecli and args.arm != "officecli":
        parser.error("--officecli requires --arm officecli")
    if args.word_skill:
        os.environ["COSCRIBE_EVAL_WORD_SKILL"] = str(args.word_skill.resolve())
    if args.suite == "fidelity":
        from . import fidelity

        if not args.split:
            parser.error("--suite fidelity requires --split dev or --split held")
        tasks = fidelity.discover(args.split, args.tasks, args.kind)
    else:
        if args.split:
            parser.error("--split requires --suite fidelity")
        args.kind = args.kind or "pptx"
        tasks = discover(args.tasks, kind=args.kind)
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    stopped = False
    if args.check_only:
        for task in tasks:
            if (out / task.name / "result.json").is_file():
                check_task(task, out / task.name)
    else:
        if not has_key(args.model):
            print(f"No API key is set for {args.model}", file=sys.stderr)
            return 1
        if args.arm == "coscribe":
            with measured_models(), deck_language(args.language):
                stopped = asyncio.run(run_all(args, tasks, out))
        else:
            from coscribe.runtime_lg import for_conversation, resolve_chat_model

            providers = eval_providers()
            provider, _, model = args.model.partition(":")
            if provider not in providers or not model:
                parser.error("OpenCode requires a deepseek: or opencode: model")
            go = provider == "opencode"
            chat = _opencode_model(args.model) if go else resolve_chat_model(args.model, providers)
            _, effort, _ = for_conversation(chat, "eval", args.effort, args.model, providers)
            try:
                baseline = OpenCode.prepare(
                    args.arm,
                    model,
                    providers[provider],
                    OPENCODE_HEADERS if go else {},
                    effort,
                    args.skills_dir,
                    args.officecli,
                )
            except ValueError as exc:
                parser.error(str(exc))
            stopped = asyncio.run(run_all(args, tasks, out, baseline))
    if args.suite == "fidelity":
        write_summary(out, tasks, "fidelity")
    else:
        write_summary(out, discover("all", kind=args.kind), args.kind)
    print((out / "summary.md").read_text(encoding="utf-8"))
    if stopped:
        print("Provider warning stopped evaluation. See task result.json.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
