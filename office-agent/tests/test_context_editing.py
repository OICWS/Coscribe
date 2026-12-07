from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately

from coscribe.runtime_lg.context_editing import KEEP, PLACEHOLDER, STEP, ClearOldToolResults


def clear_old_tool_results(messages: list[Any], trigger_tokens: int) -> list[Any]:
    edited = list(messages)
    ClearOldToolResults(trigger_tokens).apply(edited, count_tokens=count_tokens_approximately)
    return edited


def _thread(results: int, name: str = "Read") -> list[BaseMessage]:
    messages: list[BaseMessage] = [HumanMessage(content="Summarize the reports.")]
    for i in range(results):
        messages.append(
            AIMessage(content="", tool_calls=[{"name": name, "args": {}, "id": f"c{i}"}])
        )
        messages.append(ToolMessage(content="x " * 500, name=name, tool_call_id=f"c{i}"))
    return messages


def _cleared(messages: list[BaseMessage]) -> int:
    return sum(isinstance(m, ToolMessage) and m.content == PLACEHOLDER for m in messages)


def test_nothing_is_cleared_under_the_trigger() -> None:
    messages = _thread(30)

    assert clear_old_tool_results(messages, trigger_tokens=10_000_000) == messages


def test_older_results_are_cleared_in_steps_and_the_newest_are_kept() -> None:
    edited = clear_old_tool_results(_thread(KEEP + STEP + 3), trigger_tokens=100)

    assert _cleared(edited) == STEP
    newest = [m for m in edited if isinstance(m, ToolMessage)][-KEEP:]
    assert all(m.content != PLACEHOLDER for m in newest)


def test_the_cleared_boundary_holds_until_a_full_step_more_results_arrive() -> None:
    """A moved boundary changes an earlier message, which loses the provider's cached prefix
    from there on; it should move once every STEP results, not on every call."""
    counts = {
        n: _cleared(clear_old_tool_results(_thread(n), trigger_tokens=100))
        for n in range(KEEP + STEP, KEEP + 2 * STEP)
    }

    assert set(counts.values()) == {STEP}
    assert _cleared(clear_old_tool_results(_thread(KEEP + 2 * STEP), 100)) == 2 * STEP


def test_the_plan_and_skills_are_never_cleared() -> None:
    edited = clear_old_tool_results(_thread(KEEP + 2 * STEP, name="Skill"), 100)

    assert _cleared(edited) == 0


def test_the_history_itself_is_not_changed() -> None:
    messages = _thread(KEEP + STEP)

    clear_old_tool_results(messages, trigger_tokens=100)

    assert _cleared(messages) == 0


def test_a_standing_note_in_a_cleared_result_stays_on_its_placeholder_once() -> None:
    from coscribe.runtime import standing_note

    rule = standing_note("Change only what the person asked for in this test document.")
    messages = _thread(KEEP + STEP)
    for i in (2, 4):  # the first two results, both cleared, both carrying the note
        messages[i] = messages[i].model_copy(update={"content": "deck text\n\n" + rule})

    edited = clear_old_tool_results(messages, trigger_tokens=100)

    carriers = [m for m in edited if isinstance(m, ToolMessage) and rule in str(m.content)]
    assert [m.content for m in carriers] == [PLACEHOLDER + "\n\n" + rule]
    assert carriers[0] is edited[4]


def test_a_standing_note_still_shown_in_full_is_not_repeated() -> None:
    from coscribe.runtime import standing_note

    rule = standing_note("Change only what the person asked for in this other test.")
    messages = _thread(KEEP + STEP)
    messages[2] = messages[2].model_copy(update={"content": "old\n\n" + rule})
    messages[-1] = messages[-1].model_copy(update={"content": "new\n\n" + rule})

    edited = clear_old_tool_results(messages, trigger_tokens=100)

    assert edited[2].content == PLACEHOLDER
