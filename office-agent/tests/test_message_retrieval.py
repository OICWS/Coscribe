"""Synthetic #2081 service contracts. U/J/P/N retain the 52 design case IDs."""

import json
import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytest.importorskip("langgraph")
from langchain_core.messages import HumanMessage

from coscribe.runtime import SecretStore, secrets
from coscribe.runtime_lg import CheckpointConversations
from coscribe.runtime_lg.chat_store import open_chat_store
from coscribe.tools import MessagingStore, WorkspaceScope, build_conversation_tools
from coscribe.tools.bookkeeping import MessagingError

from .test_chat_search import Chats, call, reply, summary, user
from .test_conversations_tool import _FakeKeyring

STALE = {"error": "invalid_reference", "message": "This reference is no longer valid."}


@pytest.fixture
async def chats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("network connection"))
    (tmp_path / "work").mkdir()
    async with open_chat_store(tmp_path / "state") as saver:
        yield Chats(saver, tmp_path / "work")


async def test_earlier_and_later_decisions(chats: Chats) -> None:
    await chats.save("paper", [user("单价 38.6", "a"), reply("单价改为 42", "b")])
    search = chats.reader.retrieval.search
    page = await search("here", "单价", limit=1)
    assert page["more"] and page["next_offset"] == 1
    first = page["results"][0]
    assert first["snippet"] == "单价改为 42" and first["role"] == "assistant"
    older = await search("here", "单价", offset=1)
    assert not older["more"] and older["next_offset"] is None
    hit = older["results"][0]
    assert hit["timestamp"] is None and hit["role"] == "user"
    ref = hit["reference"]
    assert ref["thread_id"] == "paper" and ref["message_id"] == "a"
    assert ref["chat_generation"] and ref["digest"]
    assert (await chats.reader.retrieval.read("here", ref))["text"] == "单价 38.6"
    assert not (await search("paper", "单价"))["results"]


async def test_unreadable_archive_is_unavailable(chats: Chats, tmp_path: Path) -> None:
    await chats.save("paper", [user("预算用蓝纸。", "a")])
    reader = chats.reader
    hit = (await reader.retrieval.search("here", "预算"))["results"][0]
    (tmp_path / "state/paper.meta.json").write_text("{", encoding="utf-8")
    assert not (await reader.retrieval.search("here", "预算"))["results"]
    assert await reader.retrieval.read("here", hit["reference"]) == STALE
    state = tmp_path / "state"
    tools = {tool.__name__: tool for tool in build_conversation_tools("here", state, reader)}
    assert await tools["ListConversations"]() == []
    with pytest.raises(MessagingError):
        await tools["ReadConversation"]("paper")
    with pytest.raises(MessagingError):
        await tools["SendToConversation"]("paper", "收到")
    assert MessagingStore(state).pending("paper") == 0
    assert await chats.named("预算") == ["paper"]


@pytest.mark.parametrize(
    "q,expected",
    [
        ("预算", ["p05", "p01"]),
        ("预算按 aTLas", ["p05"]),
        ("38.6", ["p02"]),
        ("六月", ["p04"]),
        ("ax-777", ["p06"]),
        ("v2.docx", ["p07"]),
        ("LEAF.XLSX", ["p08"]),
        ("封面", ["p10", "p09"]),
        ("单价", ["p02", "p02"]),
        ("橘子", []),
        ("预算", ["p05", "p01"]),
        ("预算", []),
        ("", None),
        ("   ", None),
        ("甲" * 201, None),
        ("38x6", []),
        ("蓝纸", ["p01"]),
    ],
    ids=[f"U{i:02}" for i in range(1, 18)],
)
async def test_display_and_message_search(chats: Chats, tmp_path: Path, request, q, expected):
    key = request.node.callspec.id
    await chats.save("ink", [user("印刷单价为 12.5 元。", "p02")])
    await chats.save(
        "paper",
        [user("预算用蓝纸。", "p01"), reply("单价定为 38.6 元。", "p02")],
        [
            summary("讨论了价格", "s1"),
            user("数量定为 12 份。", "p03"),
            reply("交货日为六月末。", "p04"),
        ],
        [
            summary("讨论了交期", "s2"),
            user("预算按 Atlas_v3.xlsx。", "p05"),
            reply("批次为 AX-777。", "p06"),
            user("查看\n\n(Attached files, now in the workspace: docs/Card_v2.docx)", "p07"),
            user("制表", "p08"),
            *call("WriteDocument", {"path": "out/Leaf.xlsx"}, {"note": "extra"}, "f"),
            user("封面用青色。", "p09"),
            reply("封面用青色。", "p10"),
        ],
    )
    search = chats.reader.retrieval.search
    if expected is None:
        with pytest.raises(ValueError):
            await search("here", q)
        return
    if key == "U11":
        await chats.save("broken", [user("预算", "b")])
        next((tmp_path / "state/chats").glob("broken-*.jsonl")).unlink()
    page = await search("here", q, thread_id="ink" if key == "U12" else None)
    assert page["unreadable"] == (key == "U11")
    hits = page["results"]
    assert [h["reference"]["message_id"] for h in hits] == expected
    if key in {"U06", "U07"}:
        assert set(hits[0]) == {"file_name", "reference"}
        assert hits[0]["file_name"] in {"Card_v2.docx", "Leaf.xlsx"}
        request = await chats.reader.retrieval.read("here", hits[0]["reference"])
        assert request["text"] in {"查看", "制表"}
    if key == "U09":
        assert [x["reference"]["thread_id"] for x in hits] == ["paper", "ink"]
    if key == "U01":
        assert await chats.named(q) == ["paper"]
        assert (await chats.search(q)).found[0].after == "按 Atlas_v3.xlsx。"


@pytest.mark.parametrize(
    "event",
    [
        "append",
        "edit",
        "keep_word",
        "rewind",
        "delete",
        "withdraw",
        "fold",
        "summary_only",
        "remove_file",
        "neighbor",
        "clear",
        "archive",
        "newest",
    ],
    ids=[f"J{i:02}" for i in range(1, 14)],
)
async def test_reference_lifetime(chats: Chats, tmp_path: Path, event: str):
    old = [user("约定单价 38.6", "p01"), reply("约定单价 38.6", "p02")]
    q = "38.6"
    if event == "remove_file":
        q = "Leaf.xlsx"
        old += [user("制表", "p03"), *call("WriteDocument", {"path": q}, {}, "f")]
    await chats.save("paper", old)
    allowed = [tmp_path / "work"]
    reader = CheckpointConversations(
        chats.saver, lambda _: WorkspaceScope(allowed[0]) if allowed else None
    )
    ref = (await reader.retrieval.search("here", q))["results"][0]["reference"]
    if event == "delete":
        await chats.saver.adelete_thread("paper")
        assert not (await reader.retrieval.search("here", q))["results"]
        await chats.save("paper", old)
    elif event == "archive":
        (tmp_path / "state/paper.meta.json").write_text('{"archived":true}', encoding="utf-8")
        assert await chats.named(q) == ["paper"]
    elif event == "withdraw":
        allowed.clear()
    else:
        changed = {
            "append": [*old, user("继续", "p04")],
            "edit": [old[0], reply("改为 42", "p02")],
            "keep_word": [old[0], reply("原 38.6 作废", "p02")],
            "rewind": old[:1],
            "fold": [summary("讨论过价格", "s"), user("继续", "p04")],
            "summary_only": [summary("摘要提及 38.6", "s")],
            "remove_file": old[:3],
            "neighbor": [
                *old,
                user("查看", "p04", tmp_path / "other"),
                *call("Read", {"path": str(tmp_path / "other/a.txt")}, {}, "r"),
                user("继续", "p05"),
            ],
            "clear": [],
            "newest": [*old, user("又提到 38.6", "p04")],
        }[event]
        if event == "summary_only":
            await chats.save("paper", [])
        await chats.save("paper", changed)
    result = await reader.retrieval.read("here", ref, after=1)
    fresh = (await reader.retrieval.search("here", q))["results"]
    if event in {"append", "fold", "neighbor", "newest"}:
        assert result["reference"] == ref
        if event == "neighbor":
            assert result["after"] == [{"hidden": True}]
        if event == "newest":
            assert fresh[0]["reference"]["message_id"] == "p04"
    else:
        assert result == STALE
        assert all(h["reference"] != ref for h in fresh)
        if event in {"withdraw", "clear", "archive", "remove_file", "summary_only"}:
            assert not fresh
        if event == "rewind":
            assert fresh[0]["reference"]["message_id"] == "p01"
        if event == "delete":
            assert fresh[0]["reference"]["chat_generation"] != ref["chat_generation"]


@pytest.mark.parametrize("case", [f"P{i:02}" for i in range(1, 16)])
async def test_approved_scope(chats: Chats, tmp_path: Path, case: str, monkeypatch):
    """The accepted policy replaces provisional A/B and remote-model assumptions."""
    actor, target = "here", "paper"
    original = user("单价 38.6", "p02")
    if case in {"P01", "P02", "P14"}:
        actor = target
    if case == "P13":
        target = "scheduled-paper"
    if case in {"P01", "P04", "P09"}:
        if case != "P09":
            await chats.save(target, [original])
        await chats.save(target, [summary("单价 36", "s"), user("继续", "n")])
    elif case == "P07":
        await chats.save(
            target,
            [
                user("生成", "u"),
                *call("WriteDocument", {"path": "Leaf.xlsx"}, {"note": "单价 12"}, "f"),
            ],
        )
    else:
        await chats.save(target, [original])
    reader = chats.reader
    if case == "P08":
        reader = CheckpointConversations(chats.saver)
    if case == "P11":
        await chats.save("other", [user("单价 12", "z")])
    if case == "P10":
        monkeypatch.setattr(secrets, "keyring", _FakeKeyring())
        monkeypatch.setattr(secrets, "keychain_backend_usable", lambda: True)
        marker = "SyntheticPaperMarker123"
        SecretStore(tmp_path / "state").save("TEST_MARK", marker, ["example.com"])
        await chats.save(target, [user(f"单价 {marker}", "p02")])
        assert not (await reader.retrieval.search(actor, marker))["results"]
    if case == "P05":
        (tmp_path / "state/paper.meta.json").write_text('{"archived":true}', encoding="utf-8")
        assert await chats.named("单价") == ["paper"]
    page = await reader.retrieval.search(actor, "单价", thread_id=target if case == "P11" else None)
    if case in {"P02", "P05", "P07", "P08", "P09", "P13", "P14"}:
        assert not page["results"]
        return
    assert len(page["results"]) == 1
    ref = page["results"][0]["reference"]
    assert ref["thread_id"] == target
    if case == "P06":
        reader = CheckpointConversations(chats.saver, lambda _: None)
    if case == "P12":
        (tmp_path / "state/paper.meta.json").write_text('{"archived":true}', encoding="utf-8")
    if case == "P15":
        await chats.save(target, [user("单价已改为 42", "p02")])
    answer = await reader.retrieval.read(actor, ref)
    if case in {"P06", "P12", "P15"}:
        assert answer == STALE
    elif case == "P10":
        assert marker not in json.dumps([page, answer])
        assert answer["text"] == "单价 [REDACTED SECRET]"
    else:
        assert answer["text"] == "单价 38.6"


@pytest.mark.parametrize("case", [f"N{i:02}" for i in range(1, 8)])
async def test_evidence_for_followups(chats: Chats, case: str):
    """Check which evidence is available, without guessing a model's answer."""
    if case == "N06":
        await chats.save("ink", [reply("墨色用灰蓝。", "i02")])
        hit = (await chats.reader.retrieval.search("paper", "墨色", thread_id="ink"))["results"][0]
        assert (await chats.reader.retrieval.read("paper", hit["reference"]))[
            "text"
        ] == "墨色用灰蓝。"
        return
    if case != "N01":
        await chats.save("paper", [user("预算用蓝纸。", "p01"), reply("单价定为 38.6 元。", "p02")])
    folded = summary("单价为 36 元" if case == "N03" else "讨论过价格", "s")
    followup = "每份 15 元，12 份共多少？" if case == "N05" else "沿用之前确定的单价，12 份共多少？"
    await chats.save("paper", [folded, user(followup, "p03")])
    result = await chats.reader.retrieval.search("paper", "15 元" if case == "N05" else "单价")
    if case in {"N01", "N05"}:
        assert not result["results"]
        return
    assert len(result["results"]) == 1
    ref = result["results"][0]["reference"]
    if case == "N04":
        await chats.save("paper", [], [user("单价已改为 42 元。", "p04")])
        assert await chats.reader.retrieval.read("paper", ref) == STALE
        return
    evidence = await chats.reader.retrieval.read("paper", ref, before=1)
    assert evidence["text"] == "单价定为 38.6 元。"
    assert evidence["kind"] == "historical_data"
    if case == "N07":
        assert evidence["before"][0]["text"] == "预算用蓝纸。"
        assert evidence["before"][0]["kind"] == "historical_data"


async def test_timestamps_notices_and_identity(chats: Chats):
    stamp = "2026-12-12T10:00:00+00:00"
    notice = HumanMessage("通知甲", id="n", additional_kwargs={"notice": True, "sent_at": stamp})
    incoming = user("[Message from another conversation] 通知乙", "i")
    invalid = HumanMessage("通知丙", id="na", additional_kwargs={"sent_at": "unknown"})
    await chats.save(
        "paper",
        [
            notice,
            incoming,
            invalid,
            user("文字甲", "x"),
            reply("文字乙", "x"),
            HumanMessage("文字丙", id=""),
        ],
    )
    reader = chats.reader
    assert not (await reader.retrieval.search("here", "文字"))["results"]
    hits = (await reader.retrieval.search("here", "通知"))["results"]
    assert [h["role"] for h in hits] == ["user", "other", "other"]
    assert [h["timestamp"] for h in hits] == [None, None, stamp]
    dated = await reader.retrieval.search("here", "通知", since=datetime(2026, 12, 1, tzinfo=UTC))
    assert dated["results"] == hits[-1:]
    assert not (await reader.retrieval.search("here", "通知", until=datetime.fromisoformat(stamp)))[
        "results"
    ]


async def test_long_message_across_compaction_and_tools(chats: Chats):
    history = [user(f"第{i}条", str(i)) for i in range(1000)]
    text = "纸" * 4100 + "蓝色封面"
    history[4] = user(text, "4")
    await chats.save(
        "long",
        [*history, *call("WriteDocument", {"path": "demo.docx"}, {}, "f")],
        [summary("封面", "s"), user("接着做", "n")],
    )
    reader = chats.reader
    hit = (await reader.retrieval.search("long", "蓝色"))["results"][0]
    assert hit["match_start"] == 4100 and hit["reference"]["message_id"] == "4"
    ref = hit["reference"]
    first = await reader.retrieval.read("long", ref, before=2, after=2)
    assert first["start"] == 0 and first["total"] == len(text) and first["truncated"]
    assert first["next_start"] == 2000 and len(first["text"]) == 2000
    assert len(first["before"]) == len(first["after"]) == 2
    last = await reader.retrieval.read("long", ref, start=hit["match_start"])
    assert last["text"] == "蓝色封面" and last["next_start"] is None
    assert len((await reader.retrieval.search("long", "第1"))["results"]) == 5
    assert len((await reader.retrieval.search("long", "第1", limit=10))["results"]) == 10
    for kwargs in ({"before": 3}, {"after": 3}, {"start": -1}):
        with pytest.raises(ValueError):
            await reader.retrieval.read("long", ref, **kwargs)
    for q, limit in [("纸", 5), ("蓝色", 11), ("蓝色", 0)]:
        with pytest.raises(ValueError):
            await reader.retrieval.search("long", q, limit=limit)


async def test_result_rechecks_current_visibility(chats: Chats, tmp_path: Path) -> None:
    await chats.save("paper", [user("预算", "p01")])
    grants = iter([WorkspaceScope(tmp_path / "work"), None])
    reader = CheckpointConversations(chats.saver, lambda _: next(grants, None))
    assert not (await reader.retrieval.search("here", "预算"))["results"]


async def test_current_context_is_excluded_even_from_surrounding_text(chats: Chats):
    folded = [user("旧预算", "a"), reply("收到", "b")]
    active = user("新预算", "c")
    await chats.save("paper", [*folded, active], [summary("预算讨论", "s"), active])
    service = chats.reader.retrieval
    other = (await service.search("here", "新预算"))["results"][0]
    assert await service.read("paper", other["reference"]) == STALE
    own = (await service.search("paper", "预算"))["results"]
    assert [h["snippet"] for h in own] == ["旧预算"]
    window = await service.read("paper", own[0]["reference"], after=2)
    assert [item["text"] for item in window["after"]] == ["收到"]


async def test_compacted_history_keeps_turns_and_excludes_rewound_decisions(chats: Chats):
    original = [user("确认单价 38", "a"), reply("收到", "b")]
    later = [summary("价格", "s"), user("确认交期", "c")]
    await chats.save(
        "paper",
        original,
        later,
        [*later, user("确认样稿", "d")],
        later,
        [summary("讨论进度", "ss"), user("下一步", "e")],
    )
    service = chats.reader.retrieval
    hits = (await service.search("paper", "确认"))["results"]
    assert [h["snippet"] for h in hits] == ["确认交期", "确认单价 38"]
    window = await service.read("paper", hits[0]["reference"], before=2)
    assert [item["text"] for item in window["before"]] == ["确认单价 38", "收到"]


async def test_unavailable_source_and_malformed_metadata(chats: Chats, tmp_path: Path):
    await chats.save("paper", [user("旧预算", "p01")])
    reader = chats.reader.retrieval
    assert not (await reader.search("scheduled-run", "预算"))["results"]
    assert not (await reader.search("", "预算"))["results"]
    assert await reader.read("here", {}) == STALE
    for data in ("[]", '{"archived":null}'):
        (tmp_path / "state/paper.meta.json").write_text(data, encoding="utf-8")
        assert not (await reader.search("here", "预算"))["results"]


@pytest.mark.parametrize("event", ["save", "edit", "busy", "recreate"])
async def test_save_during_exact_read(chats: Chats, monkeypatch, event: str):
    original = user("预算用蓝纸", "a")
    await chats.save("paper", [original])
    service = chats.reader.retrieval
    ref = (await service.search("here", "预算"))["results"][0]["reference"]
    epochs = chats.reader._epochs
    reads = 0

    async def saving(thread, **kwargs):
        nonlocal reads
        reads += 1
        async for part in epochs(thread, **kwargs):
            yield part
        if reads == 1 or event == "busy":
            if event == "recreate":
                await chats.saver.adelete_thread(thread)
            first = user("预算用白纸", "a") if event == "edit" else original
            await chats.save(thread, [first, reply(f"已确认 {reads}", "b")])

    monkeypatch.setattr(chats.reader, "_epochs", saving)
    result = await service.read("here", ref, after=1)
    if event == "save":
        assert result["reference"] == ref
        assert result["after"][0]["text"] == "已确认 1"
        assert reads == 2
    elif event == "busy":
        assert result == {
            "error": "temporarily_unavailable",
            "message": "Temporarily unavailable, retry.",
        }
        assert reads == 2
    else:
        assert result == STALE


@pytest.mark.parametrize("saves", ["once", "continuous", "during_verification"])
async def test_save_during_search(chats: Chats, monkeypatch, saves: str):
    await chats.save("ink", [user("预算用黑墨", "i")])
    original = user("预算用蓝纸", "a")
    await chats.save("paper", [original])
    epochs = chats.reader._epochs
    reads = 0

    async def saving(thread, **kwargs):
        nonlocal reads
        async for part in epochs(thread, **kwargs):
            yield part
        if thread == "paper":
            reads += 1
            if (saves == "once" and reads > 1) or (saves == "during_verification" and reads == 1):
                return
            await chats.save(thread, [original, reply(f"已确认 {reads}", "b")])

    monkeypatch.setattr(chats.reader, "_epochs", saving)
    page = await chats.reader.retrieval.search("here", "预算")
    found = [hit["reference"]["message_id"] for hit in page["results"]]
    assert found == (["a", "i"] if saves == "once" else ["i"])
    assert page["unchecked"] == int(saves != "once") and page["unreadable"] == 0
    assert reads == (2 if saves == "continuous" else 3)
    assert not page["more"] and page["next_offset"] is None


@pytest.mark.parametrize("same_chat", [True, False])
@pytest.mark.parametrize("offset", [0, 1])
async def test_page_refills_after_verification(
    chats: Chats, monkeypatch, same_chat: bool, offset: int
):
    history = [user(f"预算 {n}", str(n)) for n in range(4)]
    if same_chat:
        await chats.save("paper", history)
    else:
        for n, message in enumerate(history):
            await chats.save(f"paper{n}", [message])
    originals = chats.reader._originals
    first = True

    async def changed(store, actor, thread):
        nonlocal first
        rows = await originals(store, actor, thread)
        if first:
            first = False
            await chats.save(thread, history[:-1] if same_chat else [])
        return rows

    monkeypatch.setattr(chats.reader, "_originals", changed)
    for n in range(2 - offset, -1, -1):
        page = await chats.reader.retrieval.search("here", "预算", limit=1, offset=offset)
        assert [hit["reference"]["message_id"] for hit in page["results"]] == [str(n)]
        assert page["more"] is (n > 0)
        assert page["next_offset"] == (offset + 1 if n else None)
        offset = page["next_offset"]
