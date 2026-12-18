"""OpenCode 2.6 run --format json, using the eval runner's model and scorer."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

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
                    stderr=subprocess.DEVNULL,
                ) as process:
                    # A later tool may replace a linked file before process exit.
                    with ThreadPoolExecutor(max_workers=1) as reader:
                        events = reader.submit(_record, process, brief, recorder, usage)
                        try:
                            events.result(timeout=timeout)
                        except TimeoutError:
                            if os.name == "posix":
                                os.killpg(process.pid, signal.SIGKILL)
                            else:
                                process.kill()
                            raise
                        except Exception:
                            process.kill()
                            raise
                if process.returncode:
                    recorder.errors.append(f"opencode exited with {process.returncode}")
                elif not usage.model_calls:
                    recorder.errors.append("opencode returned no model usage")
            finally:
                shutil.move(cwd, workspace)
                recorder.workspace = workspace


def _record(process: subprocess.Popen[bytes], brief: str, recorder: Recorder, usage: Usage) -> None:
    assert process.stdin and process.stdout
    with process.stdin:
        process.stdin.write(brief.encode())
    for line in process.stdout:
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
            if timing := state.get("time"):
                recorder.tool_seconds[name] += (timing["end"] - timing["start"]) / 1000
        elif kind == "error":
            recorder.errors.append(str(event["error"]))
    process.wait()
