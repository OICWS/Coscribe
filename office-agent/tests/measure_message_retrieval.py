"""Run python -m tests.measure_message_retrieval from office-agent (synthetic chats only)."""

import asyncio
import os
import random
import socket
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from langchain_core.messages import AIMessage, ToolMessage

from coscribe.runtime_lg.chat_store import open_chat_store

from .test_chat_search import Chats, reply, user


async def measure(root: Path) -> None:
    rng = random.Random(7)

    def text(size: int) -> str:
        return "".join(
            rng.choices(
                "预算季度合同表格客户报价进度会议安排修改标题图表数据分析市场销售利润成本部门负责人周报附件版本公司产品方案项目计划年度目标",
                k=size,
            )
        )

    async with open_chat_store(root) as saver:
        chats = Chats(saver, root)
        for i in range(500):
            history = []
            for k in range(25):
                tag = " 月影 Zephyr" if (i, k) == (250, 12) else ""
                history.extend(
                    [
                        user(text(60) + tag, f"h{k}"),
                        AIMessage(
                            "", id=f"q{k}", tool_calls=[{"name": "Read", "args": {}, "id": str(k)}]
                        ),
                        ToolMessage(text(3000), tool_call_id=str(k), id=f"t{k}"),
                        reply(text(400), f"a{k}"),
                    ]
                )
            await chats.save(f"sample{i:05}", history)
    files = list((root / "chats").glob("*.jsonl"))
    assert len(files) == 500
    print(f"{len(files)} synthetic chats / {sum(f.stat().st_size for f in files) / 1e6:.2f} MB")
    for q, expected in [("预算", 5), ("没有的词", 0), ("月影 zephyr", 1)]:
        # A cache hint on this fixture's files only. OS eviction is not guaranteed.
        if hasattr(os, "posix_fadvise"):
            for f in files:
                with f.open("rb") as stream:
                    os.fsync(stream.fileno())
                    os.posix_fadvise(stream.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        async with open_chat_store(root) as saver:
            reader = Chats(saver, root).reader
            for run in ("first", "warm"):
                start = time.perf_counter()
                page = await reader.retrieval.search("caller", q)
                elapsed = time.perf_counter() - start
                count = len(page["results"])
                print(f"{q} {run}: {elapsed:.3f}s, {count} hits, {page['unreadable']} damaged")
                assert count == expected and not page["unreadable"]


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.object(socket.socket, "connect", side_effect=AssertionError("network connection")),
    ):
        asyncio.run(measure(Path(folder)))
