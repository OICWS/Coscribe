"""A delegated retry loop ends with evidence the parent can use."""

from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from coscribe.code_runtime import DelegateFailures
from coscribe.runtime import tool_metadata
from coscribe.runtime_lg.subagents import build_delegation_tools
from coscribe.tools import SubAgentTaskStore

from .test_subagent_tasks import FakeToolCallingChatModel, _call, _host


def _scripted(*scripts: str) -> FakeToolCallingChatModel:
    return FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_call("PowerShell", {"script": s}, f"c{i}")])
            for i, s in enumerate(scripts)
        ]
        + [AIMessage(content="finished")]
    )


async def test_failed_reads_stop_after_three_variants_and_report_partial_work(tmp_path: Path):
    calls = []

    def run(script: str) -> dict[str, Any]:
        """Simulated PowerShell output."""
        calls.append(script)
        if script.startswith("Test-Path"):
            return {"exit_code": 0, "stdout": "True"}
        return {"exit_code": 1, "stderr": f"missing CSV reader, attempt {len(calls)}"}

    model = _scripted(
        "Get-Content 明细.csv -TotalCount 1",
        "Test-Path 明细.csv",
        "Get-Content -Raw -LiteralPath '.\\明细.csv'",
        'Get-Content -Encoding UTF8 "明细.csv"',
        "Get-Content 明细.csv -TotalCount 4",
    )
    tool = tool_metadata(run, name="PowerShell", risk_category="READ", category="files")
    [spawn] = build_delegation_tools(_host(tmp_path, model), [tool])
    report = await spawn(description="check", prompt="check seven rows")
    [task] = SubAgentTaskStore(tmp_path).list_for_thread("thread-1")

    assert len(calls) == 4 and task.status == "failed"
    assert task.task_id in report and "tooling" in report
    assert "missing CSV reader, attempt 1" in report and "True" in report


async def test_a_rejected_delete_is_separate_from_an_allowed_check(tmp_path: Path):
    def run(script: str) -> str:
        """Check existence only after approval."""
        assert script == "Test-Path 明细.csv"
        return "True"

    async def decide(request: dict[str, Any], task: Any) -> dict[str, str]:
        if request["args"]["script"].startswith("Remove-Item"):
            return {"type": "reject", "message": "keep the CSV"}
        return {"type": "approve"}

    model = _scripted("Remove-Item 明细.csv", "Test-Path 明细.csv")
    tool = tool_metadata(run, name="PowerShell", risk_category="EXEC", category="files")
    [spawn] = build_delegation_tools(_host(tmp_path, model, decide), [tool])
    report = await spawn(description="cleanup", prompt="remove and check")

    assert "denied" in report and "Remove-Item" in report
    assert "Test-Path" in report and "True" in report


@pytest.mark.parametrize(
    "script",
    [
        "Get-Content template.txt | Set-Content {}",
        "Get-Content template.txt; Set-Content {}",
        'pwsh -NoProfile -Command "Get-Content template.txt | Set-Content {}"',
    ],
)
def test_distinct_compound_writes_do_not_count_as_repeated_reads(script: str) -> None:
    failures = DelegateFailures()
    for target in ("a.txt", "b.txt", "c.txt", "c.txt", "c.txt"):
        assert failures.reason is None
        failures.observe("PowerShell", {"command": script.format(target)}, f"cannot write {target}")
    assert failures.reason and "cannot write c.txt" in failures.reason


@pytest.mark.parametrize("tool", ["CopyFile", "MoveFile"])
def test_failed_transfers_count_per_source_and_destination(tool: str) -> None:
    failures = DelegateFailures()
    for target in ("a.docx", "b.docx", "c.docx", "c.docx", "c.docx"):
        assert failures.reason is None
        args = {"source": "template.docx", "destination": target}
        failures.observe(tool, args, f"{target} exists")
    assert failures.reason and "c.docx exists" in failures.reason
