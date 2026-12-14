"""Tool calls a provider split wrongly out of DeepSeek's DSML markup, as recorded on OfficeVal
runs on DeepSeek V4.1 Flash through OpenCode Go (2026-11-30): each one failed for lack of
`arguments` and the model's step was lost."""

from __future__ import annotations

from langchain.agents.middleware.types import ModelResponse
from langchain_core.messages import AIMessage, HumanMessage

from coscribe.runtime_lg.dsml_calls import repair_dsml_calls, repair_model_response, repaired_call

_DSML = "｜DSML｜"


def test_a_use_tool_call_with_its_arguments_inside_the_name_is_split_back() -> None:
    name = f'PreviewSlides">\n<{_DSML} parameter name="arguments" string="false">'
    name += '{"max_slides": 17, "path": "海岚清齿声波护理品牌汇报.pptx"}'

    fixed = repaired_call("UseTool", {"name": name})

    assert fixed == {
        "name": "PreviewSlides",
        "arguments": {"max_slides": 17, "path": "海岚清齿声波护理品牌汇报.pptx"},
    }
    # The id from before the rename (decision 0063) is repaired the same way.
    assert repaired_call("use_tool", {"name": name}) == fixed


def test_a_string_parameter_inside_the_name_becomes_the_inner_tools_argument() -> None:
    name = f'ToolSearch">\n<{_DSML} parameter name="query" string="true">'
    name += "DeleteFile MoveFile CopyFile"

    fixed = repaired_call("UseTool", {"name": name})

    assert fixed == {
        "name": "ToolSearch",
        "arguments": {"query": "DeleteFile MoveFile CopyFile"},
    }


def test_arguments_sent_beside_the_name_go_into_arguments() -> None:
    fixed = repaired_call(
        "UseTool", {"name": "ReadPdf", "path": "七年级地理导学案.pdf", "start_page": "1"}
    )

    assert fixed == {
        "name": "ReadPdf",
        "arguments": {"path": "七年级地理导学案.pdf", "start_page": "1"},
    }


def test_a_renamed_outer_name_keeps_the_inner_skill_name() -> None:
    arguments = {"name": "PPTX Pages", "path": "visual-styles/zine.md"}

    assert repaired_call("UseTool", {"name_2": "ReadSkillFile", "arguments": arguments}) == {
        "name": "ReadSkillFile",
        "arguments": arguments,
    }


def test_an_ambiguous_alternate_name_does_not_select_a_tool() -> None:
    assert repaired_call(
        "UseTool", {"name_2": "ReadSkillFile", "arguments": {}, "extra": False}
    ) is None
    assert repaired_call("UseTool", {"name_2": "ReadSkillFile", "arguments": "not a map"}) is None


def test_a_closing_tag_and_several_parameters_are_read_in_order() -> None:
    value = (
        f'RunPython">\n<{_DSML} parameter name="arguments" string="false">'
        f'{{"script": "print(1)"}}</{_DSML}parameter>\n'
        f'<{_DSML} parameter name="note" string="true">twice</{_DSML}parameter>'
    )

    fixed = repaired_call("UseTool", {"name": value})

    assert fixed == {
        "name": "RunPython",
        "arguments": {"note": "twice", "script": "print(1)"},
    }


def test_every_closing_tag_after_the_last_value_is_dropped() -> None:
    value = (
        f'RunPython">\n<{_DSML} parameter name="arguments" string="false">'
        f'{{"script": "print(1)"}}</{_DSML}parameter>\n</{_DSML}invoke>\n</{_DSML}function_calls>'
    )

    fixed = repaired_call("UseTool", {"name": value})

    assert fixed == {"name": "RunPython", "arguments": {"script": "print(1)"}}


def test_plain_parameter_tags_without_dsml_are_read_too() -> None:
    name = 'RunPython">\n<interface name="RunPython">\n<parameter name="arguments">'
    name += '{"script": "print(1)"}'

    fixed = repaired_call("UseTool", {"name": name})

    assert fixed == {"name": "RunPython", "arguments": {"script": "print(1)"}}


def test_a_sound_call_is_left_alone() -> None:
    assert repaired_call("UseTool", {"name": "ReadPdf", "arguments": {"path": "a.pdf"}}) is None
    assert repaired_call("UseTool", {"name": "ReadPdf", "arguments": '{"path": "a.pdf"}'}) is None
    script = f'<a href="x">\n<{_DSML} parameter name="y" string="true">z'
    assert repaired_call("RunPython", {"script": script}) is None
    assert repaired_call("UseTool", {"name": f"two words{script}"}) is None


def test_the_message_carries_the_repaired_call_everywhere_an_adapter_reads_it() -> None:
    name = f'RunPython">\n<{_DSML} parameter name="arguments" string="false">'
    name += '{"script": "print(1)"}'
    message = AIMessage(
        content="",
        tool_calls=[{"name": "UseTool", "args": {"name": name}, "id": "call_1"}],
    )

    fixed = repair_dsml_calls(message)

    assert fixed.tool_calls[0]["args"] == {
        "name": "RunPython",
        "arguments": {"script": "print(1)"},
    }
    assert fixed.tool_calls[0]["name"] == "UseTool"


def test_a_model_response_has_its_calls_repaired_and_keeps_its_other_messages() -> None:
    name = f'ReadPdf">\n<{_DSML} parameter name="arguments" string="false">{{"path": "a.pdf"}}'
    call = AIMessage(
        content="", tool_calls=[{"name": "UseTool", "args": {"name": name}, "id": "c"}]
    )
    note = HumanMessage(content="note")

    fixed = repair_model_response(ModelResponse(result=[call, note]))

    assert fixed.result[0].tool_calls[0]["args"] == {
        "name": "ReadPdf",
        "arguments": {"path": "a.pdf"},
    }
    assert fixed.result[1] is note
    assert repair_model_response(call).tool_calls[0]["args"]["name"] == "ReadPdf"
