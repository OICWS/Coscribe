import json
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from coscribe.runtime_lg.messages import serialize_history_for_ws_lg, steer_message
from coscribe.workflow_spec import parse_workflow
from coscribe.workflows.solidify import (
    DraftFailed,
    check_draft,
    draft_workflow,
    render_conversation,
    revise_workflow,
)


class ScriptedModel(BaseChatModel):
    replies: list[str]
    i: int = 0
    received: list[list[BaseMessage]] = []

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kw: Any
    ) -> ChatResult:
        self.received.append(list(messages))
        reply = self.replies[self.i]
        self.i += 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply))])

    @property
    def _llm_type(self) -> str:
        return "fake-curator"


def search_pdf(path: str, query: str, regex: bool = False) -> list[dict[str, Any]]:
    """Find lines in a PDF.

    Args:
        path: the PDF to search
        query: what to look for
        regex: treat query as a regular expression
    """
    return []


def write_file(path: str, content: str, overwrite: bool = False) -> str:
    """Write a text file."""
    return "ok"


def run_node_script(script: str, description: str) -> dict[str, Any]:
    """Run a Node.js script."""
    return {}


TOOLS = {"Grep": search_pdf, "Write": write_file}


def _call(call_id: str, name: str, args: dict[str, Any]) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"id": call_id, "name": name, "args": args}])


CONVERSATION = [
    HumanMessage("Find every 'Error code' line in big.pdf and write a report."),
    _call("c1", "list_directory", {"path": "."}),
    ToolMessage('["big.pdf"]', tool_call_id="c1"),
    _call("c2", "Grep", {"path": "big.pdf", "query": "Eror code"}),
    ToolMessage("no such page", tool_call_id="c2", status="error"),
    _call("c3", "Grep", {"path": "big.pdf", "query": "Error code"}),
    ToolMessage('[{"page": 97, "text": "Error code E-0097"}]', tool_call_id="c3"),
    _call("c4", "Write", {"path": "report.md", "content": "1 error", "overwrite": True}),
    ToolMessage('"ok"', tool_call_id="c4"),
    AIMessage("Found 1 error line and wrote report.md."),
]
HISTORY = serialize_history_for_ws_lg(CONVERSATION)

GOOD_WORKFLOW = {
    "inputs": [{"name": "pdf_path", "label": "PDF", "type": "file", "default": "big.pdf"}],
    "steps": [
        {
            "id": "search",
            "kind": "tool",
            "title": "Search",
            "tool": "Grep",
            "args": {"path": "{{pdf_path}}", "query": "Error code"},
            "save_as": "matches",
        },
        {
            "id": "found_some",
            "kind": "check",
            "title": "Found something",
            "conditions": [{"left": {"ref": "matches"}, "op": "not_empty"}],
        },
    ],
}


def _reply(workflow: dict[str, Any], **extra: Any) -> str:
    return json.dumps({"name": "Error audit", "workflow": workflow, "notes": ["check"], **extra})


def test_the_transcript_numbers_calls_and_marks_failures() -> None:
    transcript, used = render_conversation(serialize_history_for_ws_lg(CONVERSATION))
    assert '[tool call #3] Grep({"path": "big.pdf", "query": "Error code"})' in transcript
    assert "[tool call #2, FAILED] Grep" in transcript
    assert "error: no such page" in transcript
    assert transcript.startswith("[user] Find every 'Error code' line")
    assert used == ["list_directory", "Grep", "Write"]


def test_a_note_written_while_a_turn_ran_reads_as_the_persons() -> None:
    messages: list[Any] = [
        HumanMessage("export the report"),
        steer_message("Division is 01"),
        AIMessage("exported"),
    ]
    transcript, used = render_conversation(serialize_history_for_ws_lg(messages))
    assert transcript.splitlines()[1] == "[user] Division is 01"
    assert used == []


def test_a_long_transcript_keeps_its_beginning_and_end() -> None:
    messages: list[Any] = [HumanMessage("the task")]
    for n in range(400):
        messages += [_call(f"c{n}", "Grep", {"path": "a.pdf", "query": "x" * 200})]
        messages += [ToolMessage("[]", tool_call_id=f"c{n}")]
    messages.append(AIMessage("all done"))
    transcript, _ = render_conversation(serialize_history_for_ws_lg(messages))
    assert transcript.startswith("[user] the task")
    assert transcript.endswith("[assistant] all done")
    assert "middle of the conversation left out" in transcript


async def test_drafts_a_workflow_that_holds_up() -> None:
    model = ScriptedModel(replies=["Here it is:\n" + _reply(GOOD_WORKFLOW)])
    draft = await draft_workflow(model, HISTORY, TOOLS)
    assert draft.name == "Error audit"
    assert draft.notes == ["check"]
    assert draft.workflow == parse_workflow(GOOD_WORKFLOW).model_dump(mode="json")
    [system, human] = model.received[0]
    assert "Grep(path: text -- the PDF to search" in str(human.content)
    # Tools it never used successfully aren't offered.
    assert "list_directory(" not in str(human.content).split("The conversation:")[0]


async def test_a_given_name_wins_over_the_curators() -> None:
    model = ScriptedModel(replies=[_reply(GOOD_WORKFLOW)])
    draft = await draft_workflow(model, HISTORY, TOOLS, name_hint="Monthly audit")
    assert draft.name == "Monthly audit"
    assert 'Name the workflow "Monthly audit"' in str(model.received[0][1].content)


async def test_an_invalid_draft_goes_back_with_its_problems() -> None:
    bad = json.loads(json.dumps(GOOD_WORKFLOW))
    bad["steps"][0]["args"]["pages"] = "1-5"
    bad["steps"][1]["conditions"][0]["left"] = {"ref": "hits"}
    model = ScriptedModel(replies=[_reply(bad), "not json at all", _reply(GOOD_WORKFLOW)])
    draft = await draft_workflow(model, HISTORY, TOOLS)
    assert draft.workflow["steps"][0]["args"] == {"path": "{{pdf_path}}", "query": "Error code"}
    second_try = str(model.received[1][-1].content)
    assert "reads 'hits'" in second_try
    third_try = str(model.received[2][-1].content)
    assert "no JSON object" in third_try


async def test_gives_up_after_three_bad_drafts() -> None:
    unknown_tool = json.loads(json.dumps(GOOD_WORKFLOW))
    unknown_tool["steps"][0]["tool"] = "search_everything"
    model = ScriptedModel(replies=[_reply(unknown_tool)] * 3)
    with pytest.raises(DraftFailed, match="no tool called 'search_everything'"):
        await draft_workflow(model, HISTORY, TOOLS)
    assert model.i == 3


async def test_the_curator_can_say_theres_nothing_to_repeat() -> None:
    model = ScriptedModel(replies=['{"error": "This was a one-off question."}'])
    with pytest.raises(DraftFailed, match="one-off question"):
        await draft_workflow(model, HISTORY, TOOLS)


async def test_a_conversation_without_tool_calls_is_refused_without_asking() -> None:
    model = ScriptedModel(replies=[])
    with pytest.raises(DraftFailed, match="hasn't used any tools"):
        await draft_workflow(
            model, serialize_history_for_ws_lg([HumanMessage("hi"), AIMessage("hello")]), TOOLS
        )


async def test_a_bounded_agent_step_is_drafted_with_the_read_tools() -> None:
    # Without them a run stopped to ask before it looked at a file in its own workspace.
    agent = {"id": "do", "kind": "agent", "title": "Do", "goal": "Make the report",
             "tools": ["Read", "RunPython"]}
    broad = {"id": "more", "kind": "agent", "title": "More", "goal": "Tidy up",
             "autonomy": "high"}
    loop = {"id": "each", "kind": "loop", "title": "Each", "over": "files", "item": "f",
            "steps": [{**agent, "id": "inner", "tools": ["Grep"]}]}
    workflow = {"version": 2, "inputs": [{"name": "files", "label": "Files", "type": "text"}],
                "steps": [agent, broad, loop]}  # fmt: skip
    tools = {**TOOLS, "Glob": print, "Read": print, "FileInfo": print}
    model = ScriptedModel(replies=[_reply(workflow)], received=[])

    draft = await draft_workflow(model, HISTORY, tools)

    outer, more, each = draft.workflow["steps"]
    assert outer["tools"] == ["Read", "RunPython", "Glob", "FileInfo"]
    assert more["tools"] == []
    assert each["steps"][0]["tools"] == ["Grep", "Glob", "FileInfo", "Read"]


def test_check_draft_catches_what_the_spec_cant() -> None:
    workflow = parse_workflow(
        {
            "steps": [
                {"id": "a", "kind": "tool", "title": "A", "tool": "Grep", "args": {}},
                {"id": "b", "kind": "tool", "title": "B", "tool": "RunPython"},
                {"id": "c", "kind": "tool", "title": "C", "tool": "AskUserQuestion"},
            ]
        }
    )
    problems = check_draft(workflow, {**TOOLS, "RunPython": print})
    assert problems == [
        "step 1: Grep needs path, query",
        "step 2: use a script step instead of calling RunPython",
        "step 3: there's no tool called 'AskUserQuestion' to use",
    ]
    assert check_draft(parse_workflow({"steps": []}), TOOLS) == ["the workflow has no steps"]


def test_check_draft_refuses_a_field_a_node_script_step_cant_hold() -> None:
    node = {"id": "build", "kind": "tool", "title": "Build", "tool": "RunNode",
            "args": {"script": "x", "description": "build"}, "save_as": "build"}
    workflow = parse_workflow(
        {"steps": [node, {"id": "ok", "kind": "check", "title": "OK", "conditions": [
            {"left": {"ref": "build.invoices"}, "op": "gt", "right": {"value": 0}},
            {"left": {"ref": "build.stdout"}, "op": "contains", "right": {"value": "done"}},
        ]}]}
    )  # fmt: skip
    problems = check_draft(workflow, {**TOOLS, "RunNode": run_node_script})
    assert problems == [
        "step 2: build holds RunNode's stdout, stderr and exit_code, not invoices; "
        "have the script throw when it is wrong"
    ]


def test_check_draft_looks_inside_loops_and_branches() -> None:
    workflow = parse_workflow(
        {
            "inputs": [{"name": "files", "default": "x"}],
            "steps": [
                {"id": "each", "kind": "loop", "title": "Each", "over": "files", "steps": [
                    {"id": "b", "kind": "branch", "title": "B",
                     "condition": {"left": {"ref": "item"}, "op": "not_empty"},
                     "then": [{"id": "x", "kind": "tool", "title": "X", "tool": "summon_file",
                               "args": {}}]},
                ]},
            ],
        }
    )  # fmt: skip
    assert check_draft(workflow, TOOLS) == ["step 3: there's no tool called 'summon_file' to use"]


def test_check_draft_wants_a_field_not_a_whole_model_result_collected() -> None:
    loop = {
        "id": "each", "kind": "loop", "title": "Each", "over": "files", "collect": "summary",
        "save_as": "summaries",
        "steps": [{"id": "sum", "kind": "llm", "title": "Sum", "prompt": "{{item}}",
                   "fields": [{"name": "text"}], "save_as": "summary"}],
    }  # fmt: skip
    data = {"inputs": [{"name": "files", "default": "x"}], "steps": [loop]}
    assert check_draft(parse_workflow(data), TOOLS) == [
        "step 1: collect a field of summary (like summary.<field>), not the whole result"
    ]
    loop["collect"] = "summary.text"
    assert check_draft(parse_workflow(data), TOOLS) == []


SAVED = {
    "steps": [
        {"id": "find", "kind": "tool", "title": "Find errors", "tool": "Grep",
         "args": {"path": "big.pdf", "query": "Error code"}, "save_as": "hits"},
    ],
}  # fmt: skip


async def test_a_revision_keeps_the_saved_steps_and_lists_its_changes() -> None:
    revised = {
        "workflow": {
            "steps": [
                SAVED["steps"][0],
                {"id": "save", "kind": "tool", "title": "Save report", "tool": "Write",
                 "args": {"path": "report.md", "content": "{{hits}}"}},
            ],
        },
        "changes": ["Writes the hits to report.md"],
    }  # fmt: skip
    model = ScriptedModel(replies=[json.dumps(revised)], received=[])

    draft = await revise_workflow(model, "Error audit", SAVED, "save them to report.md", [], TOOLS)

    assert draft.name == "Error audit"
    assert draft.changes == ["Writes the hits to report.md"]
    assert [s["id"] for s in draft.workflow["steps"]] == ["find", "save"]
    request = str(model.received[0][-1].content)
    assert "save them to report.md" in request
    assert "Grep(path: text" in request


async def test_a_revision_using_an_undescribed_tool_gets_its_parameters_on_retry() -> None:
    missing_content = {
        "workflow": {
            "steps": [
                SAVED["steps"][0],
                {"id": "save", "kind": "tool", "title": "Save", "tool": "Write",
                 "args": {"path": "report.md"}},
            ],
        },
        "changes": ["Saves a report"],
    }  # fmt: skip
    fixed = json.loads(json.dumps(missing_content))
    fixed["workflow"]["steps"][1]["args"]["content"] = "{{hits}}"
    model = ScriptedModel(replies=[json.dumps(missing_content), json.dumps(fixed)], received=[])

    draft = await revise_workflow(model, "Error audit", SAVED, "save a report", [], TOOLS)

    first_request = str(model.received[0][-1].content)
    assert "Other tools (you'll get their parameters if you use one): Write" in first_request
    retry = str(model.received[1][-1].content)
    assert "Write needs content" in retry
    assert "Write(path: text" in retry
    assert draft.workflow["steps"][1]["args"]["content"] == "{{hits}}"


async def test_a_revision_the_reviser_refuses_explains_why() -> None:
    model = ScriptedModel(replies=[json.dumps({"error": "There's no email tool."})], received=[])

    with pytest.raises(DraftFailed, match="no email tool"):
        await revise_workflow(model, "Error audit", SAVED, "email it to me", [], TOOLS)


SNAPSHOT = """Tab 1: FBL5N -- https://poe.example/sap
- checkbox "Open items" [ref=e320] [checked]
- checkbox "All items" [ref=e322] [unchecked]
- textbox "Posting date" [ref=e330]
- textbox "Posting date" [ref=e331]
- iframe "Help" [frame=f1]:
  - button "Close" [ref=f1e2]"""

BROWSER_CONVERSATION = [
    HumanMessage("Tick All items and fill the dates."),
    _call("s1", "ReadPage", {}),
    ToolMessage(SNAPSHOT, tool_call_id="s1"),
    _call("c1", "Click", {"ref": "e322"}),
    ToolMessage('Clicked checkbox "All items".', tool_call_id="c1"),
    _call("c2", "Type", {"ref": "e331", "text": "2026.09.10"}),
    ToolMessage('Typed into textbox "Posting date".', tool_call_id="c2"),
    _call("c3", "Click", {"ref": "f1e2"}),
    ToolMessage('Clicked button "Close".', tool_call_id="c3"),
    _call("c4", "Click", {"ref": "e999"}),
    ToolMessage('Clicked button "Execute".', tool_call_id="c4"),
    _call("c5", "SaveTable", {"table": "Invoice", "next_page": "e320", "path": "a.csv"}),
    ToolMessage("Saved 30 rows from 3 pages to a.csv.", tool_call_id="c5"),
]


def test_the_transcript_names_browser_elements_instead_of_page_refs() -> None:
    transcript, _ = render_conversation(serialize_history_for_ws_lg(BROWSER_CONVERSATION))
    assert '"ref": "checkbox \\"All items\\""' in transcript
    # The second field with the same name is told apart the way the
    # browser counts them.
    assert '"ref": "textbox \\"Posting date\\" #2"' in transcript
    assert '"ref": "button \\"Close\\""' in transcript
    # Not in any snapshot: the element the step reported acting on.
    assert '"ref": "button \\"Execute\\""' in transcript
    assert '"e322"' not in transcript
    # A table's Next button is found again on each page by its description too.
    assert '"next_page": "checkbox \\"Open items\\""' in transcript


def test_check_draft_refuses_a_bare_page_ref_in_a_browser_step() -> None:
    def browser_click(ref: str) -> str:
        """Click."""
        return ""

    workflow = parse_workflow(
        {
            "steps": [
                {
                    "id": "a",
                    "kind": "tool",
                    "title": "A",
                    "tool": "Click",
                    "args": {"ref": "e322"},
                },
                {
                    "id": "b",
                    "kind": "tool",
                    "title": "B",
                    "tool": "Click",
                    "args": {"ref": 'checkbox "All items"'},
                },
            ]
        }
    )
    problems = check_draft(workflow, {"Click": browser_click})
    assert len(problems) == 1 and problems[0].startswith("step 1: ref 'e322'")


def test_check_draft_refuses_a_bare_page_ref_for_a_next_button() -> None:
    def browser_save_table(table: str = "", next_page: str = "") -> str:
        """Save."""
        return ""

    workflow = parse_workflow(
        {"steps": [{"id": "a", "kind": "tool", "title": "A", "tool": "SaveTable",
                    "args": {"table": "Invoice", "next_page": "e12"}}]}
    )  # fmt: skip
    problems = check_draft(workflow, {"SaveTable": browser_save_table})
    assert len(problems) == 1 and problems[0].startswith("step 1: next_page 'e12'")


async def test_a_revision_never_unmarks_a_step_that_cant_be_taken_back() -> None:
    """Seen live: asked to make a test reach the end, the model unmarked the submit step."""
    send = {"id": "send", "kind": "tool", "title": "Send the report", "tool": "Write",
            "args": {"path": "outbox/report.md", "content": "{{hits}}"}}  # fmt: skip
    saved = {"steps": [SAVED["steps"][0], {**send, "irreversible": True}]}
    revised = {"workflow": {"steps": [SAVED["steps"][0], send]},
               "changes": ["Removed the irreversible flag so the test runs through"]}  # fmt: skip
    model = ScriptedModel(replies=[json.dumps(revised)], received=[])

    draft = await revise_workflow(model, "Error audit", saved, "let the test finish", [], TOOLS)

    assert draft.workflow["steps"][1]["irreversible"] is True
    assert draft.changes is not None and draft.changes[-1] == (
        'Kept "Send the report" marked as a step that can\'t be taken back; only you can unmark it.'
    )


async def test_browser_viewport_is_reviewable_draft_metadata() -> None:
    def open_page(url: str) -> str:
        return "opened"

    url = "https://reports.example.com/"
    proposed = {"width": 1440, "height": 900}
    workflow = {"steps": [{
        "id": "open", "kind": "tool", "title": "Open",
        "tool": "OpenPage", "args": {"url": url},
    }]}
    history = serialize_history_for_ws_lg([
        HumanMessage("Keep the export button visible."),
        _call("c1", "OpenPage", {"url": url}),
        ToolMessage("Loaded.", tool_call_id="c1"),
        _call("c2", "ReadPage", {}),
        ToolMessage('Page viewport 1440 × 900 CSS pixels\n\n- button "Export"', tool_call_id="c2"),
    ])
    model = ScriptedModel(replies=[
        _reply(workflow, browser_viewport={"width": 1440}),
        _reply(workflow, browser_viewport=proposed),
    ])
    draft = await draft_workflow(model, history, {"OpenPage": open_page})
    assert model.i == 2
    assert "Page viewport 1440 × 900 CSS pixels" in str(model.received[0][1].content)
    assert "browser_viewport" in str(model.received[0][1].content)
    assert "browser_viewport" not in str(model.received[0][0].content)
    assert draft.to_dict()["browser_viewport"] == proposed
    assert "browser_viewport" not in draft.workflow
    nonbrowser = ScriptedModel(replies=[_reply(GOOD_WORKFLOW, browser_viewport=proposed)])
    assert "browser_viewport" not in (await draft_workflow(nonbrowser, HISTORY, TOOLS)).to_dict()
    assert "browser_viewport" not in str(nonbrowser.received[0][1].content)
