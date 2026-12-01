"""Tool calls a provider split wrongly out of DeepSeek's DSML markup, as recorded on OfficeVal
runs on DeepSeek V4.1 Flash through OpenCode Go (2026-11-30): each one failed for lack of
`arguments` and the model's step was lost."""

from __future__ import annotations

from langchain.agents.middleware.types import ModelResponse
from langchain_core.messages import AIMessage, HumanMessage

from coscribe.runtime_lg.dsml_calls import repair_dsml_calls, repair_model_response, repaired_call

_DSML = "｜DSML｜"


def test_a_use_tool_call_with_its_arguments_inside_the_name_is_split_back() -> None:
    name = f'render_pptx_preview">\n<{_DSML} parameter name="arguments" string="false">'
    name += '{"max_slides": 17, "path": "海岚清齿声波护理品牌汇报.pptx"}'

    fixed = repaired_call("use_tool", {"name": name})

    assert fixed == {
        "name": "render_pptx_preview",
        "arguments": {"max_slides": 17, "path": "海岚清齿声波护理品牌汇报.pptx"},
    }


def test_a_string_parameter_inside_the_name_becomes_the_inner_tools_argument() -> None:
    name = f'search_tools">\n<{_DSML} parameter name="query" string="true">'
    name += "delete_file move_file copy_file"

    fixed = repaired_call("use_tool", {"name": name})

    assert fixed == {
        "name": "search_tools",
        "arguments": {"query": "delete_file move_file copy_file"},
    }


def test_arguments_sent_beside_the_name_go_into_arguments() -> None:
    fixed = repaired_call(
        "use_tool", {"name": "read_pdf", "path": "七年级地理导学案.pdf", "start_page": "1"}
    )

    assert fixed == {
        "name": "read_pdf",
        "arguments": {"path": "七年级地理导学案.pdf", "start_page": "1"},
    }


def test_a_closing_tag_and_several_parameters_are_read_in_order() -> None:
    value = (
        f'run_python_script">\n<{_DSML} parameter name="arguments" string="false">'
        f'{{"script": "print(1)"}}</{_DSML}parameter>\n'
        f'<{_DSML} parameter name="note" string="true">twice</{_DSML}parameter>'
    )

    fixed = repaired_call("use_tool", {"name": value})

    assert fixed == {
        "name": "run_python_script",
        "arguments": {"note": "twice", "script": "print(1)"},
    }


def test_every_closing_tag_after_the_last_value_is_dropped() -> None:
    value = (
        f'run_python_script">\n<{_DSML} parameter name="arguments" string="false">'
        f'{{"script": "print(1)"}}</{_DSML}parameter>\n</{_DSML}invoke>\n</{_DSML}function_calls>'
    )

    fixed = repaired_call("use_tool", {"name": value})

    assert fixed == {"name": "run_python_script", "arguments": {"script": "print(1)"}}


def test_plain_parameter_tags_without_dsml_are_read_too() -> None:
    name = 'run_python_script">\n<interface name="run_python_script">\n<parameter name="arguments">'
    name += '{"script": "print(1)"}'

    fixed = repaired_call("use_tool", {"name": name})

    assert fixed == {"name": "run_python_script", "arguments": {"script": "print(1)"}}


def test_a_sound_call_is_left_alone() -> None:
    assert repaired_call("use_tool", {"name": "read_pdf", "arguments": {"path": "a.pdf"}}) is None
    assert repaired_call("use_tool", {"name": "read_pdf", "arguments": '{"path": "a.pdf"}'}) is None
    script = f'<a href="x">\n<{_DSML} parameter name="y" string="true">z'
    assert repaired_call("run_python_script", {"script": script}) is None
    assert repaired_call("use_tool", {"name": f"two words{script}"}) is None


def test_the_message_carries_the_repaired_call_everywhere_an_adapter_reads_it() -> None:
    name = f'run_python_script">\n<{_DSML} parameter name="arguments" string="false">'
    name += '{"script": "print(1)"}'
    message = AIMessage(
        content="",
        tool_calls=[{"name": "use_tool", "args": {"name": name}, "id": "call_1"}],
    )

    fixed = repair_dsml_calls(message)

    assert fixed.tool_calls[0]["args"] == {
        "name": "run_python_script",
        "arguments": {"script": "print(1)"},
    }
    assert fixed.tool_calls[0]["name"] == "use_tool"


def test_a_model_response_has_its_calls_repaired_and_keeps_its_other_messages() -> None:
    name = f'read_pdf">\n<{_DSML} parameter name="arguments" string="false">{{"path": "a.pdf"}}'
    call = AIMessage(
        content="", tool_calls=[{"name": "use_tool", "args": {"name": name}, "id": "c"}]
    )
    note = HumanMessage(content="note")

    fixed = repair_model_response(ModelResponse(result=[call, note]))

    assert fixed.result[0].tool_calls[0]["args"] == {
        "name": "read_pdf",
        "arguments": {"path": "a.pdf"},
    }
    assert fixed.result[1] is note
    assert repair_model_response(call).tool_calls[0]["args"]["name"] == "read_pdf"
