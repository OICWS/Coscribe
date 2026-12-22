"""OpenCode 2.6 run --format json, using the eval runner's model and scorer."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Iterator
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, Any

from ..limits import CURRENT, Limit

if TYPE_CHECKING:
    from ..run import Recorder, Usage

COMMAND = ("opencode",)


@dataclass
class OpenCode:
    arm: str
    config: dict[str, Any]
    effort_runs_as: str | None
    key: str = field(repr=False)

    @classmethod
    def prepare(
        cls,
        arm: str,
        model: str,
        provider: dict[str, str],
        headers: dict[str, str],
        effort: str | None,
        skills_dir: Path | None,
        officecli: str | None,
    ) -> OpenCode:
        config: dict[str, Any] = {
            "model": f"fidelity/{model}",
            "providers": {
                "fidelity": {
                    "env": ["EVAL_MODEL_KEY"],
                    "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {"baseURL": provider["base_url"]},
                    "headers": headers,
                    "body": {"reasoning_effort": effort} if effort else {},
                    "compatibility": {"reasoningField": "reasoning_content", "streamUsage": True},
                    "models": {model: {}},
                }
            },
            # The CLI reports step usage for the top-level session only.
            "subagent_depth": 0,
            "share": "disabled",
            "update": "disable",
        }
        if arm == "anthropic":
            if not skills_dir:
                raise ValueError("--arm anthropic requires --skills-dir")
            paths = [skills_dir.resolve() / kind for kind in ("docx", "xlsx", "pptx")]
            for path in paths:
                if not (path / "SKILL.md").is_file():
                    raise ValueError(f"missing {path / 'SKILL.md'}")
            config["skills"] = [str(path) for path in paths]
        elif arm == "officecli":
            executable = shutil.which(officecli or "officecli")
            if not executable:
                raise ValueError("--arm officecli requires an OfficeCLI executable (--officecli)")
            server = {"type": "local", "command": [str(Path(executable).absolute()), "mcp"]}
            config["mcp"] = {"servers": {"officecli": server}}
        if not shutil.which(COMMAND[0]):
            raise ValueError("opencode must be on PATH")
        return cls(arm, config, effort, provider["api_key"])

    def run(
        self,
        workspace: Path,
        brief: str,
        recorder: Recorder,
        usage: Usage,
        timeout: float,
    ) -> None:
        # OpenCode walks up from cwd for project config, instructions and skills. The output
        # directory can be inside Coscribe, whose own skills would contaminate all three arms.
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve()
            (home / "opencode.json").write_text(json.dumps(self.config), encoding="utf-8")
            env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "LANG") if k in os.environ}
            env.update(HOME=str(home), USERPROFILE=str(home), EVAL_MODEL_KEY=self.key)
            cwd = home / "workspace"
            shutil.move(workspace, cwd)
            recorder.workspace = cwd
            try:
                with subprocess.Popen(
                    [
                        *COMMAND,
                        "run",
                        "--standalone",
                        "--auto",
                        "--format",
                        "json",
                        "--model",
                        self.config["model"],
                        "--title",
                        workspace.parent.name,
                    ],
                    cwd=cwd,
                    env=env,
                    start_new_session=True,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                ) as process:
                    limit = CURRENT.get() or Limit(Event())
                    with ThreadPoolExecutor(max_workers=3) as pool:
                        readers = [
                            pool.submit(_record, process, recorder, usage, limit),
                            pool.submit(_drain, process, limit),
                            pool.submit(_prompt, process, brief),
                        ]
                        done, pending = wait(readers, timeout, return_when=FIRST_EXCEPTION)
                        if pending:
                            _kill(process)
                        for future in done:
                            future.result()
                        if pending:
                            raise TimeoutError
                if limit.warning:
                    recorder.errors.append(limit.warning)
                elif process.returncode:
                    recorder.errors.append(f"opencode exited with {process.returncode}")
                elif not usage.model_calls:
                    recorder.errors.append("opencode returned no model usage")
            finally:
                shutil.move(cwd, workspace)
                recorder.workspace = workspace


def _kill(process: subprocess.Popen[bytes]) -> None:
    with contextlib.suppress(ProcessLookupError):
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()


def _prompt(process: subprocess.Popen[bytes], brief: str) -> None:
    assert process.stdin
    with contextlib.suppress(BrokenPipeError), process.stdin:
        process.stdin.write(brief.encode())
    process.wait()


# What the model or a tool wrote: a document about billing, or a picture whose base64 text
# contains `+429/`. A failed tool's own error is checked in `_record`.
_CONTENT = tuple(f'{{"type":"{kind}"'.encode() for kind in ("tool_use", "text", "reasoning"))


def _chunks(process: subprocess.Popen[bytes], source: str, limit: Limit) -> Iterator[bytes]:
    stream = process.stdout if source == "stdout" else process.stderr
    assert stream
    head = tail = b""
    # A CLI can retry while a progress message is still missing its newline.
    while chunk := stream.read1(8192):
        # Keep usage from complete events preceding a warning in the same read.
        for piece in chunk.splitlines(keepends=True):
            head += piece[: 32 - len(head)]
            content = source == "stdout" and head.startswith(_CONTENT)
            if piece.endswith(b"\n"):
                head = b""
            if content:
                tail = b""
                yield piece
                continue
            data = tail + piece
            if limit.observe(data, f"opencode {source}"):
                _kill(process)
                return
            tail = data[-128:]
            yield piece


def _drain(process: subprocess.Popen[bytes], limit: Limit) -> None:
    for _ in _chunks(process, "stderr", limit):
        pass


def _lines(process: subprocess.Popen[bytes], limit: Limit) -> Iterator[bytes]:
    partial = bytearray()
    for piece in _chunks(process, "stdout", limit):
        partial.extend(piece)
        if piece.endswith(b"\n"):
            yield bytes(partial)
            partial.clear()
    if partial and not limit.warning:
        yield bytes(partial)


def _record(
    process: subprocess.Popen[bytes], recorder: Recorder, usage: Usage, limit: Limit
) -> None:
    for line in _lines(process, limit):
        if not line.strip():
            continue
        event = json.loads(line)
        kind, part = event["type"], event.get("part", {})
        if kind == "step_finish":
            # OpenCode splits cached input and reasoning out of the respective totals.
            tokens = part["tokens"]
            cache = tokens["cache"]
            usage.add(
                {
                    "input_tokens": tokens["input"] + cache["read"] + cache["write"],
                    "input_token_details": {"cache_read": cache["read"]},
                    "output_tokens": tokens["output"] + tokens["reasoning"],
                    "output_token_details": {"reasoning": tokens["reasoning"]},
                }
            )
        elif kind == "text":
            recorder.reply(part["text"])
        elif kind == "tool_use":
            name, state = part["tool"], part["state"]
            recorder.delivery.start_tool()
            recorder.tool_calls[name] += 1
            if name == "SendUserFile" and recorder.workspace:
                body = state.get("output") if state["status"] == "completed" else None
                recorder.delivery.send(recorder.workspace, body)
            if state["status"] == "error":
                recorder.tool_errors.append(f"{name}: {state['error'][:300]}")
                if limit.observe(state["error"].encode(), f"opencode {name}"):
                    _kill(process)
                    return
            if timing := state.get("time"):
                recorder.tool_seconds[name] += (timing["end"] - timing["start"]) / 1000
        elif kind == "error":
            recorder.errors.append(str(event["error"]))
