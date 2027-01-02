from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.messages.notification import add_notification_metadata
from langgraph.graph import END, START, MessagesState, StateGraph

from coscribe.runtime_lg import CheckpointConversations
from coscribe.runtime_lg.conversation_source import Transcript
from coscribe.runtime_lg.messages import plan_check_message
from coscribe.tools import SCHEDULED_THREAD_PREFIX, WorkspaceScope


async def test_the_transcript_is_the_user_and_assistant_text_of_a_real_checkpoint(
    tmp_path: Path,
) -> None:
    def answer(state: MessagesState) -> dict[str, list[object]]:
        # A turn-end check is in the user's role, but the user never wrote it.
        check = plan_check_message("What the saved files hold")
        return {"messages": [check, AIMessage(content="Totals are in F.")]}

    graph = StateGraph(MessagesState)
    graph.add_node("reply", answer)
    graph.add_edge(START, "reply")
    graph.add_edge("reply", END)
    async with CheckpointConversations.open(tmp_path) as checkpointer:
        agent = graph.compile(checkpointer=checkpointer)
        for thread in ("b", f"{SCHEDULED_THREAD_PREFIX}x"):
            await agent.ainvoke(
                {"messages": [HumanMessage(content="Where are the totals?")]},
                {"configurable": {"thread_id": thread}},
            )

    async with CheckpointConversations.open(tmp_path) as reopened:
        source = CheckpointConversations(reopened)

        ids = await source.thread_ids()
        transcript = await source.transcript("b")
        missing = await source.transcript("nobody")

    assert ids == ["b"]
    assert transcript is not None and transcript.updated_at
    assert transcript.messages == [
        ("user", "Where are the totals?"),
        ("assistant", "Totals are in F."),
    ]
    assert missing is None


def test_review_with_a_workspace_image_keeps_the_request_and_result() -> None:
    scope = Mock(spec=WorkspaceScope)
    scope.root = Path.cwd()
    scope.resolve.side_effect = lambda path: Path(path)
    generated = "a" * 32 + ".png"

    def check_preview(name: str) -> None:
        if name != generated:
            raise ValueError("Unknown preview")

    scope.preview_reference = Mock(side_effect=check_preview)
    for name in ("_preview_tmp/page-1.png", generated):
        args = {"file_path": "report.docx", "preview_name": name}
        turn = [
            HumanMessage("Review my report", response_metadata={"coscribe_root": str(scope.root)}),
            AIMessage("", tool_calls=[{"id": "1", "name": "ReviewWork", "args": args}]),
            ToolMessage("Review complete", tool_call_id="1"),
        ]
        assert Transcript(turn).visible(scope, for_model=True).messages == turn
    scope.preview_reference.assert_called_once_with(generated)
    scope.resolve.assert_any_call(str(scope.root / "report.docx"))
    scope.resolve.assert_any_call(str(scope.root / "_preview_tmp/page-1.png"))


def test_declined_write_keeps_the_request_and_decline_visible() -> None:
    scope = Mock(spec=WorkspaceScope)
    scope.resolve.side_effect = PermissionError
    args = {"path": "elsewhere/draft.txt", "content": "Draft"}
    result = add_notification_metadata(
        ToolMessage("Declined", name="Write", tool_call_id="1", status="error"),
        source="hitl_interrupt_decision",
        data={"decision": "reject"},
    )
    turn = [
        HumanMessage("Draft my report"),
        AIMessage("", tool_calls=[{"id": "1", "name": "Write", "args": args}]),
        result,
    ]
    shown = Transcript(turn).visible(scope, for_model=True).messages
    assert "Draft my report" in shown[0].content
    assert "declined" in shown[0].content
    assert "elsewhere" not in str(shown)
    assert result.status == "error"


def test_withdrawn_read_still_hides_the_whole_turn() -> None:
    scope = Mock(spec=WorkspaceScope)
    scope.resolve.side_effect = PermissionError
    turn = [
        HumanMessage("Summarize the report"),
        AIMessage("", tool_calls=[{"id": "1", "name": "Read", "args": {"path": "report.txt"}}]),
        ToolMessage("Quarterly totals", tool_call_id="1"),
        AIMessage("Here are the totals"),
    ]
    for for_model in (True, False):
        shown = Transcript(turn).visible(scope, for_model=for_model).messages
        assert [message.content for message in shown] == ["[Folder access changed]"]
