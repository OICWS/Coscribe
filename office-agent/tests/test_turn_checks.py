"""The end-of-turn plan check and the repeated-call note (runtime_lg/turn_checks.py), through a
real agent graph with a scripted model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import parse_xml
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from openpyxl import Workbook
from openpyxl.workbook.defined_name import DefinedName
from pptx import Presentation
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    TextStringObject,
)

from coscribe.runtime import tool_metadata
from coscribe.runtime_lg.agent import build_langgraph_agent
from coscribe.runtime_lg.messages import (
    is_plan_check,
    language_note,
    plan_check_message,
    serialize_history_for_ws_lg,
    starts_a_turn,
)
from coscribe.runtime_lg.request_check import request_note
from coscribe.runtime_lg.turn_checks import (
    EMPTY_AGAIN,
    EMPTY_END,
    REPEAT_NOTE,
    repeats_earlier_call,
)


class _Model(BaseChatModel):
    responses: list[AIMessage]
    seen: list[list[BaseMessage]] = []
    i: int = 0

    def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.seen.append(list(messages))
        message = self.responses[self.i]
        self.i += 1
        return ChatResult(generations=[ChatGeneration(message=message)])

    @property
    def _llm_type(self) -> str:
        return "fake-turn-checks-model"


def _call(call_id: str, name: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"id": call_id, "name": name, "args": args}])


def _run(
    model: _Model, tools: list[Any], open_tasks: Any = None, text: str = "go", **more: Any
) -> Any:
    agent = build_langgraph_agent(
        model, tools, "be helpful", checkpointer=InMemorySaver(), open_tasks=open_tasks, **more
    )
    config: Any = {"configurable": {"thread_id": "t"}}
    result = agent.invoke({"messages": [HumanMessage(content=text)]}, config=config)
    while (tasks := agent.get_state(config).tasks) and tasks[0].interrupts:
        approved = {tasks[0].interrupts[0].id: {"decisions": [{"type": "approve"}]}}
        result = agent.invoke(Command(resume=approved), config)
    return result


def task_update(task_id: str, status: str) -> str:
    """Updates a task."""
    return "ok"


_OPEN = "Open tasks:\n- [pending] 2: Write the memo"


def test_a_turn_that_ends_with_open_tasks_gets_its_plan_back_once() -> None:
    model = _Model(
        responses=[
            _call("c1", "TaskUpdate", task_id="1", status="completed"),
            AIMessage(content="Done."),
            AIMessage(content="Still done."),
        ]
    )

    result = _run(model, [task_update], open_tasks=lambda: _OPEN)

    notes = [m for m in result["messages"] if is_plan_check(m)]
    assert model.i == 3
    assert len(notes) == 1
    assert "2: Write the memo" in notes[0].content
    assert "2: Write the memo" in model.seen[2][-1].content
    assert result["messages"][-1].content == "Still done."


# The check is an application message, not a new user request. Assert what the
# real graph sends to its model, rather than scripting a model to choose a language.
_REPLY_LANGUAGE = (
    "Follow the user's latest explicit instruction about the language of your reply. "
    "Otherwise keep replying in the language of the conversation with the user. "
    "The language of this automatic check or its files does not determine your reply language."
)


def _assert_reply_language(model: _Model, result: Any, count: int = 1) -> None:
    notes = [m for m in result["messages"] if is_plan_check(m)]
    assert len(notes) == count
    assert all(not starts_a_turn(m) and m.additional_kwargs["notice"] for m in notes)
    sent = [messages[-1].content for messages in model.seen if is_plan_check(messages[-1])]
    assert sent == [m.content for m in notes]
    assert all(isinstance(note, str) and note.endswith("\n\n" + _REPLY_LANGUAGE) for note in sent)


@pytest.mark.parametrize(
    "text",
    [
        "请完成并核对这项工作。",
        "この資料をまとめて確認してください。",
        "자료를 확인하고 마무리해 주세요.",
        "Please finish and verify this work.",
        "Por favor, termina y revisa el trabajo.",
        "好",
        "请完成这项工作，并用英语回复。",
    ],
)
def test_completion_check_preserves_reply_language(text: str) -> None:
    model = _Model(
        responses=[
            _call("c1", "TaskUpdate", task_id="1", status="completed"),
            AIMessage(content="Work done."),
            AIMessage(content="Verified."),
        ]
    )
    previous = (
        [HumanMessage(content="请用中文回答。"), AIMessage(content="好的。")]
        if text == "好"
        else []
    )
    original = HumanMessage(content=language_note(text) + text)
    agent = build_langgraph_agent(
        model, [task_update], "be helpful", checkpointer=InMemorySaver(), open_tasks=lambda: _OPEN
    )
    result = agent.invoke(
        {"messages": [*previous, original]}, config={"configurable": {"thread_id": "t"}}
    )
    assert model.i == 3 and result["messages"][-1].content == "Verified."
    assert any(m.content == original.content and starts_a_turn(m) for m in model.seen[-1])
    assert all(any(m.content == old.content for m in model.seen[-1]) for old in previous)
    _assert_reply_language(model, result)


async def test_completion_check_respects_latest_explicit_reply_language_steer() -> None:
    text = "请先核对所有单元格、公式、标题、图表和数字。"
    steer = "Please answer in English."
    model = _Model(
        responses=[
            _call("c1", "TaskUpdate", task_id="1", status="completed"),
            AIMessage(content="已完成。"),
            AIMessage(content="Verified."),
        ]
    )
    count = 0

    async def take_steers() -> list[tuple[str, list[str], str]]:
        nonlocal count
        count += 1
        return [(steer, [], "2026-12-27T00:00:00Z")] if count == 2 else []

    agent = build_langgraph_agent(
        model,
        [task_update],
        "be helpful",
        checkpointer=InMemorySaver(),
        open_tasks=lambda: _OPEN,
        take_steers=take_steers,
    )
    result = await agent.ainvoke(
        {"messages": [HumanMessage(content=language_note(text) + text)]},
        config={"configurable": {"thread_id": "t"}},
    )
    assert model.i == 3
    assert any(steer in str(m.content) and not starts_a_turn(m) for m in model.seen[-1])
    assert result["messages"][-1].content == "Verified."
    _assert_reply_language(model, result)


def test_completion_check_before_a_turn_ending_tool_preserves_reply_language() -> None:
    from coscribe.tools import build_interaction_tools

    text = "请完成并核对这项工作。"
    model = _Model(
        responses=[
            _call("c1", "TaskUpdate", task_id="1", status="completed"),
            _call("c2", "React", emoji="👍"),
            AIMessage(content="已核对。"),
        ]
    )
    result = _run(
        model,
        [task_update, *build_interaction_tools()],
        open_tasks=lambda: _OPEN,
        text=language_note(text) + text,
    )
    assert model.i == 3
    assert [m.name for m in result["messages"] if isinstance(m, ToolMessage)] == [
        "TaskUpdate",
        "React",
    ]
    _assert_reply_language(model, result)


def test_completion_check_does_not_treat_the_file_language_as_the_reply_language(
    tmp_path: Path,
) -> None:
    requested = (
        "请生成备忘录；添加英文标题 Annual Summary；写清北区名称 North；"
        "增加收入项目 Revenue；增加成本项目 Cost；列出合计项目 Total；"
        "标明复核状态 Reviewed；文件内容请用英语。"
    )
    paragraphs = ["Annual Summary", "North", "Revenue", "Cost", "Total", "Reviewed"]
    saved: list[bytes] = []

    def write_memo(path: str) -> str:
        """Write the synthetic memo."""
        doc = Document()
        for line in paragraphs:
            doc.add_paragraph(line)
        target = tmp_path / path
        doc.save(target)
        saved.append(target.read_bytes())
        return json.dumps({"files_written": [path]})

    write_memo.__name__ = "WriteMemo"
    model = _Model(
        responses=[
            _call("c1", "WriteMemo", path="memo.docx"),
            AIMessage(content="文件已写好。"),
            AIMessage(content="已核对。"),
        ]
    )
    result = _run(
        model,
        [write_memo],
        text=language_note(requested) + requested,
        resolve_file=lambda name: tmp_path / name,
    )
    assert model.i == 3
    note = str(model.seen[-1][-1].content)
    assert f"<request>\n{requested}\n</request>" in note
    assert '<file path="memo.docx">\n' + "\n".join(paragraphs) + "\n</file>" in note
    assert saved == [(tmp_path / "memo.docx").read_bytes()]
    assert [p.text for p in Document(tmp_path / "memo.docx").paragraphs] == paragraphs
    _assert_reply_language(model, result)


def test_completion_check_without_work_left_does_not_add_a_language_reminder_call() -> None:
    text = "请完成这项工作。"
    model = _Model(
        responses=[
            _call("c1", "TaskUpdate", task_id="1", status="completed"),
            AIMessage(content="已完成。"),
        ]
    )
    result = _run(model, [task_update], open_tasks=lambda: "", text=language_note(text) + text)
    assert model.i == 2 and result["messages"][-1].content == "已完成。"
    assert not any(is_plan_check(m) for m in result["messages"])


def test_a_turn_with_no_open_tasks_ends_when_the_model_stops() -> None:
    model = _Model(
        responses=[_call("c1", "TaskUpdate", task_id="1", status="completed"), AIMessage("Done.")]
    )

    result = _run(model, [task_update], open_tasks=lambda: "")

    assert model.i == 2
    assert not any(is_plan_check(m) for m in result["messages"])


def ask_user_question(questions: list[dict[str, Any]]) -> str:
    """Asks the user."""
    return "The questions are on a card in the conversation."


def test_a_turn_that_stops_after_asking_a_question_is_not_sent_its_plan_back() -> None:
    model = _Model(
        responses=[
            _call("c1", "TaskUpdate", task_id="1", status="completed"),
            _call("c2", "AskUserQuestion", questions=[{"question": "Who for?", "options": []}]),
            AIMessage(content="Waiting on your answer."),
        ]
    )

    result = _run(model, [task_update, ask_user_question], open_tasks=lambda: _OPEN)

    assert model.i == 3
    assert not any(is_plan_check(m) for m in result["messages"])


def test_tasks_left_open_by_earlier_work_do_not_hold_up_a_turn_that_did_not_touch_them() -> None:
    model = _Model(responses=[AIMessage(content="It is sunny.")])

    result = _run(model, [task_update], open_tasks=lambda: _OPEN, text="weather?")

    assert model.i == 1
    assert not any(is_plan_check(m) for m in result["messages"])


def test_the_plan_check_is_not_a_request_and_the_chat_does_not_show_it() -> None:
    note = plan_check_message("Open tasks: x")
    history = [HumanMessage(content="hi"), AIMessage(content="ok"), note, AIMessage(content="ok2")]

    entries = serialize_history_for_ws_lg(history)

    assert not starts_a_turn(note)
    assert [e["kind"] for e in entries] == ["user", "agent", "agent"]


def read_file(path: str) -> str:
    """Reads a file."""
    return f"text of {path}"


def write_file(path: str, content: str) -> str:
    """Writes a file."""
    return "written"


tool_metadata(read_file, name="Read", risk_category="READ", category="filesystem")
tool_metadata(write_file, name="Write", risk_category="WRITE_LOCAL", category="filesystem")


def _results(result: Any) -> list[str]:
    return [m.content for m in result["messages"] if isinstance(m, ToolMessage)]


async def test_the_same_read_again_in_a_turn_is_noted_on_its_result() -> None:
    model = _Model(
        responses=[
            _call("c1", "Read", path="a.txt"),
            _call("c2", "Read", path="b.txt"),
            _call("c3", "Read", path="a.txt"),
            AIMessage(content="done"),
        ]
    )

    agent = build_langgraph_agent(model, [read_file, write_file], "be helpful")
    config = {"configurable": {"thread_id": "t"}}
    results = _results(await agent.ainvoke({"messages": [HumanMessage("go")]}, config=config))

    assert [r.endswith(REPEAT_NOTE) for r in results] == [False, False, True]


def test_a_read_after_a_write_or_in_a_new_turn_is_not_noted() -> None:
    messages: list[Any] = [
        HumanMessage(content="first"),
        _call("c1", "Read", path="a.txt"),
        HumanMessage(content="second"),
        _call("c2", "Read", path="a.txt"),
        _call("c3", "Write", path="a.txt", content="x"),
    ]
    again = {"id": "c4", "name": "Read", "args": {"path": "a.txt"}}
    changers = {"Write"}

    assert not repeats_earlier_call(again, messages, changers)
    assert repeats_earlier_call(again, messages[:4], changers)
    assert not repeats_earlier_call(
        {"id": "c2", "name": "Read", "args": {"path": "a.txt"}}, messages[:4], changers
    )


def test_a_use_tool_call_is_compared_by_the_tool_it_runs() -> None:
    messages: list[Any] = [HumanMessage(content="go"), _call("c1", "Read", path="a.txt")]
    wrapped = {
        "id": "c2",
        "name": "UseTool",
        "args": {"name": "Read", "arguments": '{"path": "a.txt"}'},
    }

    assert repeats_earlier_call(wrapped, messages, set())


def test_an_answer_in_words_closes_the_card_only_with_an_answer_for_every_question() -> None:
    from coscribe.tools.bookkeeping import build_interaction_tools

    tools = [
        t for t in build_interaction_tools() if t.__name__ in ("AskUserQuestion", "AnswerQuestion")
    ]
    options = [{"label": "A"}, {"label": "B"}]
    two = {
        "questions": [
            {"question": "Who for?", "options": options},
            {"question": "Which colors?", "options": options},
        ]
    }
    model = _Model(
        responses=[
            _call("c1", "AskUserQuestion", **two),
            _call("c2", "AnswerQuestion", answers=["Management"]),
            _call("c3", "AnswerQuestion", answers=["Management", "Brand"]),
            AIMessage(content="done"),
        ]
    )

    result = _run(model, tools)

    replies = {m.tool_call_id: m for m in result["messages"] if isinstance(m, ToolMessage)}
    assert replies["c2"].status == "error"
    assert "asks 2 question(s) and this gives 1" in str(replies["c2"].content)
    assert replies["c3"].status != "error"


def test_an_answer_with_no_card_shown_is_refused() -> None:
    from coscribe.tools.bookkeeping import build_interaction_tools

    tools = [t for t in build_interaction_tools() if t.__name__ == "AnswerQuestion"]
    model = _Model(
        responses=[_call("c1", "AnswerQuestion", answers=["x"]), AIMessage(content="ok")]
    )

    reply = next(m for m in _run(model, tools)["messages"] if isinstance(m, ToolMessage))

    assert reply.status == "error"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("go", "in this turn include memo.docx, stock (coscribe).xlsx. Check"),
        ("把这份文件改完", "这一轮写入的文件有：memo.docx、stock (coscribe).xlsx。"),
    ],
)
def test_a_turn_that_stays_silent_is_asked_twice_and_then_names_what_it_saved(
    tmp_path: Path, text: str, said: str
) -> None:
    calls = [
        _call("c1", "Script", path="memo.docx"),
        _call("c2", "Save", path="stock.xlsx"),
        _call("c3", "Trash", path="old.docx"),
        _call("c4", "Look", path="house.pptx"),
    ]
    model = _Model(responses=[*calls, *(AIMessage(content="") for _ in range(3))])
    for theirs in ("stock.xlsx", "old.docx", "house.pptx"):
        (tmp_path / theirs).write_text("theirs")

    def script(path: str) -> str:
        """Runs a script."""
        (tmp_path / path).write_text("new")
        return json.dumps({"files_written": [path, "gone.txt"]})

    def save(path: str) -> str:
        """Saves beside a file it can't keep whole."""
        copy = path.replace(".", " (coscribe).")
        (tmp_path / copy).write_text("new")
        return json.dumps({"path": copy, "saved_as_copy": True})

    def trash(path: str) -> str:
        """Moves a file to the trash."""
        (tmp_path / path).unlink()
        return "ok"

    def look(path: str) -> str:
        """Describes a template, as BuildPresentation does with no pages."""
        return json.dumps({"template": path, "next": "write the pages, then build"})

    script.__name__, save.__name__, trash.__name__ = "Script", "Save", "Trash"
    look.__name__ = "Look"
    tool_metadata(look, category="documents", risk_category="WRITE_LOCAL")
    tool_metadata(save, category="documents", risk_category="WRITE_LOCAL")
    tool_metadata(trash, category="documents", risk_category="WRITE_LOCAL")
    tools = [script, save, trash, look]
    result = _run(
        model, tools, open_tasks=lambda: "", text=text, resolve_file=lambda name: tmp_path / name
    )
    messages = result["messages"]

    first, second = (m.content for m in messages if is_plan_check(m))
    # The copy is what gets opened, not the workbook it stands beside.
    assert first.startswith(EMPTY_END) and "- stock (coscribe).xlsx: " in first
    assert "- stock.xlsx: " not in first
    assert second == EMPTY_AGAIN + "\n\n" + _REPLY_LANGUAGE
    _assert_reply_language(model, result, count=2)
    assert model.i == 7
    assert isinstance(messages[-1], AIMessage) and said in str(messages[-1].content)


def test_no_claim_is_made_about_files_when_none_is_known() -> None:
    work = _call("c1", "TaskUpdate", task_id="1", status="completed")
    model = _Model(responses=[work, *(AIMessage(content="") for _ in range(3))])
    last = _run(model, [task_update], open_tasks=lambda: "")["messages"][-1]
    assert "may not be finished. Send a message" in last.content


def test_a_model_that_answers_when_asked_again_has_the_last_word() -> None:
    work = _call("c1", "TaskUpdate", task_id="1", status="completed")
    model = _Model(
        responses=[work, AIMessage(content=""), AIMessage(content=""), AIMessage(content="Done.")]
    )

    result = _run(model, [task_update], open_tasks=lambda: "")

    assert result["messages"][-1].content == "Done."


def test_an_empty_end_after_the_answer_was_given_is_left_alone() -> None:
    work = _call("c1", "TaskUpdate", task_id="1", status="in_progress")
    model = _Model(responses=[work, AIMessage(content="Here it is."), AIMessage(content="")])

    result = _run(model, [task_update], open_tasks=lambda: _OPEN)

    assert model.i == 3
    assert result["messages"][-1].content == ""


def test_a_silent_reply_without_any_work_is_left_alone() -> None:
    model = _Model(responses=[AIMessage(content="")])

    result = _run(model, [task_update], open_tasks=lambda: "")

    assert not [m for m in result["messages"] if is_plan_check(m)]
    assert model.i == 1


_VISUAL = "A visual check is only needed if the edit changes layout."
_SCOPED = (
    "The comparison found only requested edits and allowed consequences "
    f"in the fields it checked. Don't check this edit again with a script. {_VISUAL}"
)


def test_model_sees_scope_after_each_save_but_history_keeps_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from docx import Document
    from langgraph.types import Command
    from openpyxl import Workbook
    from pptx import Presentation

    from coscribe.tools.office.docx import DocxToolkit, build_docx_tools
    from coscribe.tools.office.pptx import build_presentation_tools
    from coscribe.tools.office.xlsx import build_spreadsheet_tools

    monkeypatch.chdir(tmp_path)
    Workbook().save("book.xlsx")
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[1]).shapes.title.text = "Before"
    deck.save("deck.pptx")
    doc = Document()
    doc.add_paragraph("Before")
    doc.save("doc.docx")
    doc.save("whole.docx")
    calls = {
        "WriteCells": {"path": "book.xlsx", "blocks": [{"sheet": "Sheet", "rows": [[5]]}]},
        "EditSlideText": {"path": "deck.pptx", "slide": 1, "find": "Before", "replace": "After"},
        "ReplaceDocumentText": {"path": "doc.docx", "find": "Before", "replace": "After"},
        "WriteDocument": {"path": "whole.docx", "content": "# New"},
    }
    tools = [
        *build_spreadsheet_tools(tmp_path),
        *build_presentation_tools(tmp_path),
        *build_docx_tools(DocxToolkit(tmp_path)),
    ]
    step = AIMessage(
        content="",
        tool_calls=[{"id": name, "name": name, "args": args} for name, args in calls.items()],
    )
    model = _Model(responses=[step, AIMessage("done")])
    agent = build_langgraph_agent(model, [t for t in tools if t.__name__ in calls], "save")
    config = {"configurable": {"thread_id": "saves"}}
    agent.invoke({"messages": [HumanMessage("go")]}, config=config)
    approve = Command(resume={"decisions": [{"type": "approve"} for _ in calls]})
    result = agent.invoke(approve, config=config)
    saved = {m.name: m.content for m in result["messages"] if isinstance(m, ToolMessage)}
    shown = {m.name: m.content for m in model.seen[-1] if isinstance(m, ToolMessage)}
    for name in calls:
        assert json.loads(saved[name])["receipt"]["requested"]
        line = (
            _SCOPED
            if name != "WriteDocument"
            else f"Verified that the saved bytes match the whole file replacement. {_VISUAL}"
        )
        assert shown[name] == saved[name] + "\n" + line


@pytest.mark.parametrize("name", ["RunPython", "RunNode"])
async def test_only_a_verified_script_receipt_gets_the_clean_line(
    tmp_path: Path, name: str
) -> None:
    from coscribe.tools.exec import build_node_script_tools, build_script_tools

    build = build_script_tools if name == "RunPython" else build_node_script_tools
    model = _Model(responses=[AIMessage("done")])
    agent = build_langgraph_agent(model, build(tmp_path, tmp_path), "save", defer_tools=True)
    clean = {"requested": ["cell B2"], "allowed_consequences": [], "collateral": []}
    receipts = [
        {**clean, "outcome": "verified", "unverified": []},
        {**clean, "outcome": "refused", "unverified": ["Summary!C1\ncache", "B3"]},
        {**clean, "outcome": "refused"},
        {**clean, "outcome": "pending"},
        {**clean, "outcome": "verified", "collateral": ["A1"]},
        {**clean, "outcome": "verified", "new_errors": ["B2 #DIV/0!"]},
        {**clean, "outcome": "verified", "unverified": True},
        {**clean, "outcome": "verified", "requested": None},
        {**clean, "outcome": "verified", "allowed_consequences": None},
        clean,
        None,
    ]
    messages: list[BaseMessage] = [HumanMessage("go")]
    for i, receipt in enumerate(receipts):
        data = {"receipt": receipt} if receipt else {"stdout": json.dumps(receipts[0])}
        messages.append(_call(str(i), name))
        messages.append(ToolMessage(json.dumps(data), name=name, tool_call_id=str(i)))
    result = await agent.ainvoke(
        {"messages": messages}, config={"configurable": {"thread_id": "scripts"}}
    )
    raw = _results(result)
    shown = [m.content for m in model.seen[-1] if isinstance(m, ToolMessage)]
    assert shown[0] == raw[0] + "\n" + _SCOPED
    assert shown[1] == raw[1] + '\nStill needs checking — "Summary!C1 cache", "B3".'
    assert shown[2:] == raw[2:]


def _removal_note(folder: Path, names: list[str], request: str = "Remove all client names.") -> str:
    turn = [_call(str(n), "Save", path=name) for n, name in enumerate(names)]
    messages = [HumanMessage(request), *turn]
    return request_note(messages, turn, {"Save"}, lambda name: folder / name, None) or ""


def test_every_file_of_a_turn_is_looked_through_after_a_removal(tmp_path: Path) -> None:
    names = [f"{n}.docx" for n in range(12)]
    for name in names:
        document = Document()
        document.core_properties.keywords = f"Client of {name}"
        document.save(str(tmp_path / name))
    note = _removal_note(tmp_path, names)
    assert note.count("<file path=") == 3
    assert all(f"{name}: [property] keywords: Client of {name}" in note for name in names)


@pytest.mark.parametrize(
    ("kept", "listed"), [("Hollis Bay", True), ("Approved Harbor", False), ("Harbor", False)]
)
def test_a_text_kept_for_older_programs_is_listed_when_it_differs(
    tmp_path: Path, kept: str, listed: bool
) -> None:
    def box(text: str) -> str:
        return f"<w:txbxContent><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:txbxContent>"

    main = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    office = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    shape = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
    document = Document()
    # That the page says the name elsewhere does not show that it is gone from here.
    document.add_paragraph("Hollis Bay")
    document.element.body.insert(
        0,
        parse_xml(
            f'<w:p xmlns:w="{main}" xmlns:mc="{office}" xmlns:wps="{shape}"><w:r>'
            f'<mc:AlternateContent><mc:Choice Requires="wps">{box("Approved Harbor")}</mc:Choice>'
            f"<mc:Fallback>{box(kept)}</mc:Fallback></mc:AlternateContent></w:r></w:p>"
        ),
    )
    document.save(str(tmp_path / "a.docx"))
    note = _removal_note(tmp_path, ["a.docx"])
    assert (f"[text in word/document.xml] {kept}" in note) == listed


@pytest.mark.parametrize("beside", [[], ["a.docx"]])
def test_a_file_that_cannot_be_read_is_named(tmp_path: Path, beside: list[str]) -> None:
    Document().save(str(tmp_path / "a.docx"))
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.encrypt("opens")
    writer.write(tmp_path / "locked.pdf")
    note = _removal_note(tmp_path, ["locked.pdf", *beside])
    assert "locked.pdf could not be read" in note
    assert note.count("<file path=") == len(beside)


@pytest.mark.parametrize("pieces", [1, 4])
def test_the_data_and_labels_of_an_xfa_form_are_listed(tmp_path: Path, pieces: int) -> None:
    form = (
        b'<xdp:xdp xmlns:xdp="http://ns.adobe.com/xdp/"><config><a>pdf</a></config>'
        b"<template><text>Client of record</text></template><datasets><data><name>Hollis Bay</name>"
        b"<town>Rae</town></data></datasets></xdp:xdp>"
    )
    size = -(-len(form) // pieces)
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    held = ArrayObject()
    for start in range(0, len(form), size):
        stream = DecodedStreamObject()
        stream.set_data(form[start : start + size])
        held += [TextStringObject("datasets"), writer._add_object(stream)]
    fields = DictionaryObject({NameObject("/XFA"): held if pieces > 1 else held[1]})
    writer.root_object[NameObject("/AcroForm")] = fields
    writer.write(tmp_path / "form.pdf")
    note = _removal_note(tmp_path, ["form.pdf"])
    data, labels = "[data of an XFA form] Hollis Bay | Rae", "[text of an XFA form] Client of"
    assert 0 < note.find(data) < note.find(labels)
    assert "| pdf" not in note and "under PDF /XFA" not in note


def test_the_rows_of_a_long_workbook_that_were_not_read_are_named(tmp_path: Path) -> None:
    book = Workbook()
    book.active.title = "Orders"
    book.active["A20000"] = "Total"
    book.save(tmp_path / "a.xlsx")
    assert "not read: sheet" not in _removal_note(tmp_path, ["a.xlsx"])
    book.active["A20001"] = "Hollis Bay"
    book.create_sheet("Clients")["A1"] = "Rae Lund"
    book.save(tmp_path / "a.xlsx")
    note = _removal_note(tmp_path, ["a.xlsx"])
    assert "a.xlsx: [not read: sheet Orders, row 20001 and below]" in note
    assert "a.xlsx: [not read: sheet Clients, row 1 and below]" in note


@pytest.mark.parametrize(
    "pattern",
    [r"0\H\o\l\l\i\s\ \B\a\y", '"Hollis Bay "0', '0"Hollis" "Bay"', r'0"Hollis"\ "Bay"_)'],
)
def test_the_words_in_a_number_format_are_found_however_they_are_kept(
    tmp_path: Path, pattern: str
) -> None:
    book = Workbook()
    book.active["A1"] = 7
    book.active["A1"].number_format = pattern
    book.save(tmp_path / "a.xlsx")
    assert "] Hollis Bay" in _removal_note(tmp_path, ["a.xlsx"])
    note = _removal_note(tmp_path, ["a.xlsx"], 'Remove the client name "Hollis Bay".')
    assert "stored in xl/styles.xml (1)" in note


def test_a_name_for_the_cells_of_one_sheet_is_listed(tmp_path: Path) -> None:
    book = Workbook()
    book.active["A1"] = 7
    book.active.print_title_rows = "1:1"
    book.active.defined_names["Hollis_Bay"] = DefinedName("Hollis_Bay", attr_text="Sheet!$A$1")
    book.save(tmp_path / "a.xlsx")
    note = _removal_note(tmp_path, ["a.xlsx"])
    assert "[names of bookmarks, cells or protected ranges] Hollis_Bay\n" in note + "\n"
    assert "_xlnm" not in note


@pytest.mark.parametrize(
    "caption",
    [
        '<div style="text-align:center"><font face="Calibri" size="220">Hollis Bay</font></div>',
        '<div><font face="Calibri">Hollis</font></div><div><font face="Calibri">Bay</font></div>',
        '<div><font>Hol</font><font color="#FF0000">lis<br>Bay</font></div>',
    ],
)
def test_the_caption_of_a_button_on_a_sheet_is_listed(tmp_path: Path, caption: str) -> None:
    Workbook().save(tmp_path / "a.xlsx")
    with ZipFile(tmp_path / "a.xlsx", "a") as package:
        package.writestr(
            "xl/drawings/vmlDrawing1.vml",
            '<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:x="urn:schemas-microsoft-com:'
            f'office:excel"><v:shape id="b"><v:textbox>{caption}</v:textbox>'
            '<x:ClientData ObjectType="Button"/></v:shape></xml>',
        )
    note = _removal_note(tmp_path, ["a.xlsx"])
    assert "[text in xl/drawings/vmlDrawing1.vml] Hollis Bay" in note
    note = _removal_note(tmp_path, ["a.xlsx"], 'Remove the client name "Hollis Bay".')
    assert "stored in xl/drawings/vmlDrawing1.vml (1)" in note


@pytest.mark.parametrize("place", ["paragraph", "character", "based on", "standard", "shown"])
def test_text_that_a_style_hides_is_listed(tmp_path: Path, place: str) -> None:
    document = Document()
    kind = WD_STYLE_TYPE.CHARACTER if place in ("character", "shown") else WD_STYLE_TYPE.PARAGRAPH
    style = document.styles.add_style("Inside", kind)
    (document.styles["Normal"] if place == "standard" else style).font.hidden = True
    if place == "based on":
        style = document.styles.add_style("Deeper", kind)
        style.base_style = document.styles["Inside"]
    paragraph = document.add_paragraph("Terms ")
    run = paragraph.add_run("Hollis Bay")
    if kind == WD_STYLE_TYPE.CHARACTER:
        run.style = style
    elif place != "standard":
        paragraph.style = style
    run.font.hidden = False if place == "shown" else None
    document.save(str(tmp_path / "a.docx"))
    note = _removal_note(tmp_path, ["a.docx"])
    said = "Hollis Bay" if place == "character" else "Terms Hollis Bay"
    assert (f"[hidden text] {said}" in note) == (place != "shown")


def test_what_a_user_wrote_into_a_layout_is_listed_and_the_prompts_are_not(tmp_path: Path) -> None:
    deck = Presentation()
    deck.slide_master.placeholders[0].text = "Hollis Bay"
    deck.slide_layouts[0].placeholders[1].text = "Prepared for Rae"
    deck.save(str(tmp_path / "a.pptx"))
    note = _removal_note(tmp_path, ["a.pptx"])
    listed = next(line for line in note.splitlines() if "[prompts of" in line)
    assert sorted(listed.partition("] ")[2].split(" | ")) == ["Hollis Bay", "Prepared for Rae"]
