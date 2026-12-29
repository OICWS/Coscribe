"""Finding a chat by its words. The saved file holds more than the chat shows, so every hit is
checked against the chat as it is now (#2081)."""

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph")
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import empty_checkpoint

from coscribe.runtime_lg.chat_search import newest_match, words
from coscribe.runtime_lg.chat_store import open_chat_store
from coscribe.runtime_lg.conversation_source import CheckpointConversations
from coscribe.runtime_lg.messages import attached_files_note, steer_message
from coscribe.tools import WorkspaceScope

NOTE = "[Earlier conversation compacted to save context.]\n\n"


def user(text: str, id: str, root: Path | None = None) -> HumanMessage:
    return HumanMessage(text, id=id, response_metadata={"coscribe_root": str(root)} if root else {})


def reply(text: str, id: str) -> AIMessage:
    return AIMessage(text, id=id)


def call(name: str, args: dict[str, Any], result: Any, id: str, status: str = "success") -> list:
    return [
        AIMessage("", id=f"{id}q", tool_calls=[{"name": name, "args": args, "id": id}]),
        ToolMessage(
            json.dumps(result, ensure_ascii=False), tool_call_id=id, id=f"{id}r", status=status
        ),
    ]


def summary(text: str, id: str) -> HumanMessage:
    return HumanMessage(
        NOTE + text,
        id=id,
        additional_kwargs={"lc_source": "summarization"},
        response_metadata={"coscribe_summary_inputs": []},
    )


class Chats:
    def __init__(self, saver: Any, root: Path) -> None:
        self.saver = saver
        self.ids: list[str] = []
        self.reader = CheckpointConversations(saver, lambda _: WorkspaceScope(root))

    async def save(self, thread: str, *histories: list[Any]) -> None:
        """Each history as the chat's next checkpoint."""
        config: Any = {"configurable": {"thread_id": thread, "checkpoint_ns": ""}}
        for messages in histories:
            checkpoint = empty_checkpoint()
            checkpoint["channel_values"] = {"messages": messages}
            config = await self.saver.aput(config, checkpoint, {"step": 1}, {})
        self.ids.append(thread)

    async def search(self, query: str, limit: int = 50) -> Any:
        return await self.reader.search(query, self.ids, limit=limit)

    async def named(self, query: str) -> list[str]:
        return [m.thread_id for m in (await self.search(query)).found]


@pytest.fixture
async def chats(tmp_path: Path):
    async with open_chat_store(tmp_path / "state") as saver:
        (tmp_path / "work").mkdir()
        yield Chats(saver, tmp_path / "work")


@pytest.mark.parametrize(
    "query",
    [
        "预算",
        "毛利",
        "预算 按 budget",
        "BUDGET_v3",
        "éCOLE",
        "2026-777",
        "23.5%",
        'the "final" one',
        "C:\\Reports",
        "第二行",
    ],
)
async def test_words_in_the_middle_of_a_chat_find_it(chats: Chats, query: str) -> None:
    asked = '预算 按 Budget_v3 做，合同 INV-2026-777，École, use the "final" one in C:\\Reports'
    history = [user("开始", "1"), reply("好", "2"), user(asked, "3")]
    history += [
        reply("第一行\n第二行 毛利率改成 23.5%", "4"),
        user("谢谢", "5"),
        reply("好的", "6"),
    ]
    await chats.save("right", history)
    await chats.save("other", [user("天气怎么样", "1"), reply("晴 100", "2")])
    assert await chats.named(query) == ["right"]


def test_a_result_quotes_the_newest_match_with_the_words_around_it() -> None:
    def quote(*texts: str) -> tuple[str, str, str] | None:
        return newest_match([{"kind": "agent", "text": t} for t in texts], words("ZEPHYR"))

    long = "a" * 60 + " zephyr! " + "b" * 200
    around = ("…" + "a" * 15 + " ", "zephyr", "! " + "b" * 98 + "…")
    assert quote("old Zephyr", long, "no") == around
    # Cut only where there is more: the whole text fits here exactly.
    assert quote("a" * 16 + "Zephyr" + "b" * 100) == ("a" * 16, "Zephyr", "b" * 100)
    assert quote("no") is None


async def test_a_chat_is_found_by_the_files_attached_to_it_or_made_in_it(chats: Chats) -> None:
    attached = "Look\n\n(Attached files, now in the workspace: uploads/客户名单.xlsx, notes.txt)"
    await chats.save("attached", [user(attached, "1"), reply("ok", "2")])
    await chats.save(
        "made",
        [
            user("go", "1"),
            *call("WriteDocument", {"path": "out/合同草稿.docx"}, {}, "a"),
            *call("RunPython", {"code": "x"}, {"files_written": ["charts\\sales.png"]}, "b"),
            *call(
                "ConvertFile",
                {"path": "plan.pptx", "to_format": "pdf"},
                {"path": "plan.pdf", "converted_from": "plan.pptx"},
                "c",
            ),
            *call("CopyFile", {"source": "a.md", "destination": "b/copied.md"}, {}, "d"),
            *call("UseTool", {"name": "SaveTable", "arguments": {"path": "prices.csv"}}, {}, "e"),
            *call("EditPdf", {"path": "scan.pdf", "ops": [], "save_as": "signed.pdf"}, {}, "h"),
            *call("EditDocumentStructure", {"path": "a.docx", "output_path": "new.docx"}, {}, "i"),
            *call("WriteDocument", {"path": "refused.docx"}, "Error", "f", status="error"),
            *call("Read", {"path": "only-read.txt"}, {"content": "tool output"}, "g"),
            reply("Done", "9"),
        ],
    )
    assert await chats.named("名单.XLSX") == await chats.named("notes.txt") == ["attached"]
    names = ("合同草稿", "sales.png", "plan.pdf", "copied.md", "prices.csv", "signed", "new.docx")
    for name in names:
        assert await chats.named(name) == ["made"], name
    # A folder is no file name, and neither a failed call nor a read made a file.
    for name in ("uploads", "charts", "plan.pptx", "refused", "only-read", "tool output"):
        assert await chats.named(name) == [], name


async def test_a_file_is_found_by_the_name_it_was_saved_under(chats: Chats) -> None:
    copy = {"path": "/w/报价 (coscribe).xlsx", "saved_as_copy": True}
    edited = {"path": "/w/原表.xlsx", "saved_as_copy": False}
    download = {"file": "导出 (2).zip", "files": ["说明书.pdf", "导出 (2).zip"], "message": "Done"}
    await chats.save(
        "t",
        [
            user("go", "1"),
            *call("SaveTable", {"path": "价格"}, {"file": "out/价格 (2).csv", "rows": 3}, "a"),
            *call("EditSpreadsheet", {"path": "报价.xlsx"}, copy, "b"),
            *call("EditSpreadsheet", {"path": "原表.xlsx"}, edited, "c"),
            *call("WaitForPage", {"download": True}, download, "d"),
            reply("ok", "2"),
        ],
    )
    for name in ("价格 (2).csv", "报价 (coscribe)", "说明书.pdf", "导出 (2)"):
        assert await chats.named(name) == ["t"], name
    assert await chats.named("原表") == []


async def test_a_file_named_only_inside_a_json_text_is_found(chats: Chats) -> None:
    saved = call("SaveConnectorFile", {"file_ref": "r1"}, {}, "a")
    # As the tool writes it: every character that is not ASCII escaped.
    saved[1].content = json.dumps({"files_written": ["下载/预算表.xlsx"]})
    asked = json.dumps({"path": "会议纪要.docx"})
    used = call("UseTool", {"name": "WriteDocument", "arguments": asked}, {}, "b")
    await chats.save("saved", [user("go", "1"), *saved, reply("ok", "2")])
    await chats.save("used", [user("go", "1"), *used, reply("ok", "2")])
    assert await chats.named("预算表") == ["saved"]
    assert await chats.named("会议纪要") == ["used"]


async def test_a_note_sent_while_it_worked_is_found(chats: Chats) -> None:
    note = steer_message("顺便加上目录")
    note.id = "3"
    await chats.save("t", [user("写报告", "1"), reply("在写", "2"), note, reply("好", "4")])
    assert await chats.named("加上目录") == ["t"]


async def test_nothing_the_app_adds_for_itself_is_found(chats: Chats) -> None:
    noted = "[normal mode: risky tool calls ask for approval as usual] hello"
    await chats.save("t", [user(noted, "1"), reply("hi", "2")])
    assert await chats.named("hello") == ["t"]
    for word in ("risky", "additional_kwargs", "content", "human"):
        assert await chats.named(word) == [], word


async def test_words_from_before_a_compaction_are_found_but_rewound_ones_are_not(
    chats: Chats,
) -> None:
    first = [user("单价 38.6 元", "1"), reply("记下了", "2")]
    folded = [summary("谈了价格", "s1"), user("交货期 六月", "4"), reply("好的", "5")]
    await chats.save(
        "t",
        first,
        [*first, user("撤回甲", "3")],
        first,
        folded,
        [*folded, user("撤回乙", "6")],
        folded,
        [summary("又谈了交货", "s2"), user("继续", "7")],
    )
    for said in ("38.6", "记下了", "交货期", "继续"):
        assert await chats.named(said) == ["t"], said
    for said in ("撤回甲", "撤回乙", "谈了价格", "又谈了"):
        assert await chats.named(said) == [], said


async def test_a_message_kept_through_a_compaction_and_then_rewound_is_not_found(
    chats: Chats,
) -> None:
    old, kept = [user("最早的话", "1"), reply("好", "2")], user("后来撤回", "3")
    await chats.save(
        "t",
        [*old, kept],
        [summary("概要", "s"), kept, reply("在做", "4")],
        [summary("概要", "s")],
        [summary("概要", "s"), user("换个说法", "5")],
    )
    # The archived part still has the message that the rewind took out of the chat.
    assert await chats.named("后来撤回") == []
    assert await chats.named("最早的话") == await chats.named("换个说法") == ["t"]


async def test_cleared_edited_and_deleted_words_are_not_found(chats: Chats) -> None:
    await chats.save("cleared", [user("清空前", "1"), reply("好", "2")], [], [user("新的", "3")])
    await chats.save("edited", [user("改之前", "1")], [], [user("改之后", "2")])
    await chats.save("deleted", [user("删掉的话", "1")])
    await chats.saver.adelete_thread("deleted")
    for said in ("清空前", "改之前", "删掉的话"):
        assert await chats.named(said) == [], said
    assert await chats.named("改之后") == ["edited"]


async def test_words_hidden_with_a_removed_folder_are_not_found(
    chats: Chats, tmp_path: Path
) -> None:
    gone, here = tmp_path / "gone", tmp_path / "work"
    read = call("Read", {"path": str(gone / "a.docx")}, {"content": "x"}, "r")
    hidden = [user("看看旧文件夹", "1", gone), *read, reply("机密条款", "3")]
    attached = f"机密附件\n\n(Attached files, now in the workspace: {gone / 'secret.xlsx'})"
    made = call("WriteDocument", {"path": str(gone / "hidden.docx")}, {}, "w")
    await chats.save(
        "t",
        [*hidden, user(attached, "4", gone), *made, user("还能看到", "5", here), reply("好", "6")],
    )
    notice = "Folder access"
    for said in ("旧文件夹", "机密条款", "机密附件", "secret.xlsx", "hidden.docx", notice):
        assert await chats.named(said) == [], said
    assert await chats.named("还能看到") == ["t"]


async def test_a_damaged_chat_is_counted_and_the_others_still_found(
    chats: Chats, tmp_path: Path
) -> None:
    for thread in ("fine", "changed", "missing", "unused"):
        await chats.save(thread, [user(f"预算 {thread}", "1")], [user(f"预算 新 {thread}", "2")])
    files = {p.name.split("-")[0]: p for p in (tmp_path / "state/chats").glob("*.jsonl")}
    files["changed"].write_bytes(files["changed"].read_bytes().replace("新".encode(), b"abc"))
    files["missing"].unlink()
    # The chat no longer shows this line, so it still opens and still counts.
    old = files["unused"].read_bytes()
    files["unused"].write_bytes(old.replace("预算 unused".encode(), "预订 unused".encode()))
    result = await chats.search("预算")
    assert [m.thread_id for m in result.found] == ["unused", "fine"]
    assert result.unreadable == 2 and result.more is False


async def test_results_start_with_the_chat_last_used_and_stop_at_the_limit(chats: Chats) -> None:
    for thread in ("a", "b", "c"):
        await chats.save(thread, [user("预算", "1")])
    await chats.save("a", [user("预算", "1"), reply("好", "2")])
    assert await chats.named("预算") == ["a", "c", "b"]
    two = await chats.search("预算", limit=2)
    assert [m.thread_id for m in two.found] == ["a", "c"] and two.more is True
    assert (await chats.search("预算", limit=3)).more is False
    only = await chats.reader.search("预算", ["b", "unknown"], limit=9)
    assert [m.thread_id for m in only.found] == ["b"]


async def test_a_message_saved_in_the_packed_form_is_found(chats: Chats) -> None:
    odd = HumanMessage("打包的话", id="1", additional_kwargs={"raw": b"\x00"})
    await chats.save("t", [odd])
    assert await chats.named("打包") == ["t"]


async def test_words_that_run_across_the_parts_of_a_message_are_found(chats: Chats) -> None:
    thought = {"type": "thinking", "thinking": "心里想的"}
    parts = [
        "合计",
        thought,
        {"type": "text", "text": "金额是 "},
        {"type": "text", "text": "42 元"},
    ]
    picture = {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}}
    asked = [{"type": "text", "text": "看这张"}, picture, {"type": "text", "text": "截图"}]
    await chats.save("t", [HumanMessage(asked, id="1"), AIMessage(parts, id="2")])
    await chats.save("other", [user("合计", "1"), reply("金额", "2")])
    assert await chats.named("合计金额是 42") == await chats.named("这张截图") == ["t"]
    match = (await chats.search("计金额")).found[0]
    assert (match.before, match.match, match.after) == ("合", "计金额", "是 42 元")
    for hidden in ("心里想", "QUJD", "thinking"):
        assert await chats.named(hidden) == [], hidden


async def test_an_attached_name_that_the_note_had_to_quote_is_found(chats: Chats) -> None:
    note = attached_files_note(['uploads/甲, 乙 "终稿".xlsx', "b.txt"])
    await chats.save("t", [user(f"看看\n\n{note}", "1"), reply("好", "2")])
    assert await chats.named('乙 "终稿"') == ["t"]
