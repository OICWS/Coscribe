"""The CLI stand-in edits two own Word tasks and emits OpenCode's JSON lines offline."""

import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from evals import docx_checks, fidelity, run

_SCRIPT = """
import json, os, sys
from pathlib import Path
from docx import Document

def emit(kind, **part):
    print(json.dumps({"type": kind, "part": part}))

config = json.loads((Path.cwd().parent / "opencode.json").read_text(encoding="utf-8"))
assert "OPENCODE_CONFIG_CONTENT" not in os.environ
assert os.environ["HOME"] == str(Path.cwd().parent)
assert os.environ["EVAL_MODEL_KEY"] == "fake-key"
prompt = sys.stdin.buffer.read().decode()
Path("request.json").write_text(json.dumps([prompt, config, sys.argv[1:]]), encoding="utf-8")
tokens = dict(input=100, output=30, reasoning=10, cache=dict(read=40, write=5))
emit("step_finish", tokens=tokens, reason="tool-calls", cost=0)
if "letterhead.docx" in prompt:
    doc = Document("letterhead.docx")
    doc.add_paragraph("Dear Ms Okafor, I apologise for order 4471.")
elif "handbook.docx" in prompt:
    doc = Document("handbook.docx")
    doc.add_paragraph("Remote work")
    doc.add_paragraph("Work from home two days a week with a 20 GBP allowance.")
else:
    raise AssertionError(prompt)
doc.save("answer.docx")
tool = "officecli" if "mcp" in config else "skill" if "skills" in config else "bash"
emit("tool_use", tool=tool, state=dict(status="completed"))
if "letterhead.docx" in prompt:
    emit("text", text="Saved [answer](answer.docx)")
else:
    emit("text", text="Saved answer.docx")
emit("step_finish", tokens=tokens, reason="stop", cost=0)
"""


@pytest.fixture
def fake_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from evals.fidelity import opencode

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", "unrelated MCP server")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "fake-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-key")
    monkeypatch.setattr(docx_checks, "render_pages", lambda *_: {"ok": False})
    script = tmp_path / "fake.py"
    script.write_text(_SCRIPT, encoding="utf-8")
    monkeypatch.setattr(opencode, "COMMAND", (sys.executable, str(script)))


@pytest.mark.parametrize(
    "arm,tool", [("bare", "bash"), ("officecli", "officecli"), ("anthropic", "skill")]
)
def test_own_tasks(fake_model: None, tmp_path: Path, arm: str, tool: str) -> None:
    model = "opencode:deepseek-v4.1-flash"
    out = tmp_path / "run"
    args = ["--kind", "docx", "--tasks", "04,07", "--out", str(out), "--arm", arm, "--model", model]
    skills = [tmp_path / "local skills" / kind for kind in ("docx", "xlsx", "pptx")]
    if arm == "anthropic":
        for path in skills:
            path.mkdir(parents=True)
            (path / "SKILL.md").write_text("fixture", encoding="utf-8")
        args.extend(["--skills-dir", str(skills[0].parent)])
    if arm == "officecli":
        args.extend(["--officecli", sys.executable])
    assert run.main(args) == 0
    rows = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert len(rows) == 2
    for task, row in zip(run.discover("04,07", kind="docx"), rows, strict=True):
        folder = out / task.name
        result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result["error"]
        prompt, config, command = json.loads(
            (folder / "workspace/request.json").read_text(encoding="utf-8")
        )
        assert prompt == task.brief
        assert command[0] == "run" and "--standalone" in command
        assert command[command.index("--model") + 1] == "fidelity/deepseek-v4.1-flash"
        provider = config["providers"]["fidelity"]
        assert provider["settings"]["baseURL"] == run.OPENCODE_GO_URL
        assert provider["body"]["reasoning_effort"] == result["effort_runs_as"]
        assert ("mcp" in config) == (arm == "officecli")
        if arm == "officecli":
            assert config["mcp"]["servers"]["officecli"]["command"] == [sys.executable, "mcp"]
        assert config.get("skills", []) == ([str(p) for p in skills] if arm == "anthropic" else [])
        assert not list(folder.rglob("SKILL.md"))
        assert result["model"] == model
        if "04-" in task.name:
            assert row["selection"] == "reply_link"
            assert row["delivery_status"] == "verified"
        else:
            assert row["selection"] == "fallback"
            assert row["delivery_status"] == "unverified"
        assert row["completion_claim"] == "unknown"
        assert result["tool_calls"] == {tool: 1} and result["reasoning_tokens"] == 20
        assert row["task"] == task.name and row["arm"] == result["arm"] == arm
        assert row["opens"] and row["facts"] == ("3/11" if "04-" in task.name else "10/10")
        assert row["preservation"] == 1 and row["model_calls"] == 2
        assert (row["input_tokens"], row["cached_tokens"], row["output_tokens"]) == (290, 80, 80)
        assert row["cost"] == run.cost(model, 290, 80, 80)
    assert run.main(["--out", str(out), "--kind", "docx", "--check-only"]) == 0
    assert json.loads((out / "summary.json").read_text(encoding="utf-8")) == rows


def test_same_fidelity_checks(fake_model: None, monkeypatch: pytest.MonkeyPatch) -> None:
    [task] = run.discover("04", kind="docx")
    task = replace(task, edit_checks=("facts",))
    monkeypatch.setattr(fidelity, "discover", lambda *_: [task])
    assert run.main(["--suite", "fidelity", "--split", "dev", "--out", "out", "--arm", "bare"]) == 0
    [row] = json.loads(Path("out/summary.json").read_text(encoding="utf-8"))
    assert row["arm"] == "bare" and row["status"] == "ok"
    assert row["edit_correct"] is False and row["failed_selected_artifact_on_ok_run"] is True
    assert row["collateral_changes"] == 0 and row["preservation"] == 1
    assert row["cost"] == run.cost(run.DEFAULT_MODEL, 290, 80, 80)


def test_missing_skill_stops_before_run(fake_model: None) -> None:
    with pytest.raises(SystemExit, match="2"):
        run.main(
            [
                "--kind",
                "docx",
                "--tasks",
                "04",
                "--out",
                "out",
                "--arm",
                "anthropic",
                "--skills-dir",
                "missing",
            ]
        )
    assert not list(Path("out").rglob("result.json"))
