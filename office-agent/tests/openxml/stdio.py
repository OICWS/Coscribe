"""Start the checkout's local adapter with only a synthetic test folder shared."""

import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def local_session(root: Path) -> AsyncIterator[ClientSession]:
    packages = Path(__file__).resolve().parents[2] / "packages"
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "coscribe_mcp.server", "--root", str(root)],
        env={"PYTHONPATH": os.pathsep.join(str(p) for p in packages.glob("*/src"))},
    )
    async with (
        stdio_client(server, errlog=sys.stderr) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        yield session
