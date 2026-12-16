"""Optional paired #1384 trial. Only the supervisor changes between two runs."""

from __future__ import annotations

import json
import random
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from queue import Empty, Queue
from statistics import median
from threading import Thread
from typing import Any

BLOCKS = 18


def worker(path: Path) -> None:
    from measure_runtime_owners import read

    for line in sys.stdin:
        key, count, die = line.split()
        results = [(f"{key}:{j}", read(path, die == "1")) for j in range(int(count))]
        print(key, json.dumps(results), flush=True)


def launch(command: list[str]) -> subprocess.Popen[str]:
    return subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="ascii"
    )


def python_owner(command: list[str]) -> None:
    # The same two spawned Python workers as Rust, over the same line protocol.
    lanes = []
    last = 0
    try:
        for _ in range(2):
            lanes.append(launch(command))
        for line in sys.stdin:
            lease, requested, die = line.split()
            if int(lease) <= last:
                raise ValueError("repeated lease")
            last = int(lease)
            count = min(int(requested), 8)
            for i, lane in enumerate(lanes[:count]):
                print(f"{lease}:{i}", (count + 1 - i) // 2, die, file=lane.stdin, flush=True)
            batch = []
            for i, lane in enumerate(lanes[:count]):
                reply = lane.stdout.readline()
                if not reply:
                    if die != "1" or count != 1 or lane.wait(5) != 73:
                        raise RuntimeError("unexpected worker exit")
                    lane.stdin.close()
                    lane.stdout.close()
                    lanes[i] = launch(command)
                    batch.append("lost")
                    break
                if not reply.startswith(f"{lease}:{i} "):
                    raise ValueError("stale reply")
                batch.append(reply.rstrip())
            print(lease, "\t".join(batch), flush=True)
    finally:
        for lane in lanes:
            lane.stdin.close()
        for lane in lanes:
            if lane.wait(5) != 0:
                raise RuntimeError("unclean worker exit")


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        worker(Path(sys.argv[2]))
    elif sys.argv[1] == "--owner":
        python_owner(sys.argv[2:])
    else:
        raise ValueError("unknown role")
    sys.exit(0)


# Keep the driver and its dependencies out of the two measured owners.
if __package__:
    from .measure_runtime_owners import Trial, p95, private_bytes, record_trial
else:
    from measure_runtime_owners import Trial, p95, private_bytes, record_trial


class PairedTrial(Trial):
    def __init__(self, store: sqlite3.Connection, path: Path, pages: int, binary: Path | None):
        super().__init__(True, store, path, pages)
        self.binary = binary
        self.lease = 0
        self.replies: Queue[str] = Queue()

    def start(self) -> None:
        import psutil

        self.driver = psutil.Process()
        self.existing = set(self.driver.children(recursive=True))
        script = str(Path(__file__).resolve())
        command = (
            [str(self.binary.resolve())] if self.binary else [sys.executable, script, "--owner"]
        )
        self.supervisor = launch([*command, sys.executable, script, "--worker", str(self.path)])

        def receive() -> None:
            for line in self.supervisor.stdout:
                self.replies.put(line)
            self.replies.put("")

        self.reader = Thread(target=receive, daemon=True)
        self.reader.start()

    def owner_alive(self) -> bool:
        return self.supervisor.poll() is None

    def exchange(self, count: int, die: bool) -> Any:
        self.lease += 1
        print(self.lease, count, int(die), file=self.supervisor.stdin, flush=True)
        deadline = time.monotonic() + 45
        while True:
            self.peak = max(self.peak, private_bytes())
            try:
                line = self.replies.get(timeout=0.005)
                break
            except Empty:
                if time.monotonic() >= deadline:
                    raise TimeoutError("owner stalled") from None
        if not line:
            raise RuntimeError("owner exited")
        lease, batch = line.rstrip().split(" ", 1)
        if lease != str(self.lease):
            raise ValueError("stale batch")
        if batch == "lost":
            return None
        results = []
        for i, reply in enumerate(batch.split("\t")):
            key, data = reply.split(" ", 1)
            lane = json.loads(data)
            if key != f"{lease}:{i}" or len(lane) != (min(count, 8) + 1 - i) // 2:
                raise ValueError("wrong worker lease or count")
            for j, (job, report) in enumerate(lane):
                if job != f"{key}:{j}":
                    raise ValueError("stale or duplicate delivery")
                results.append(report)
        return results

    def close(self) -> None:
        import psutil

        children = set(self.driver.children(recursive=True)) - self.existing
        try:
            self.supervisor.stdin.close()
            if self.supervisor.wait(10):
                raise RuntimeError("owner failed")
            self.reader.join(5)
            if (
                self.reader.is_alive()
                or self.replies.get_nowait() != ""
                or not self.replies.empty()
            ):
                raise RuntimeError("extra reply or open pipe")
        finally:
            leaked = [p for p in children if p.is_running()]
            for process in leaked:
                try:
                    process.kill()
                except psutil.NoSuchProcess:
                    pass
            if leaked:
                raise RuntimeError("owner or worker leaked")

    def samples(self) -> dict[str, Any]:
        return {**super().samples(), "owner": "rust" if self.binary else "python"}


def paired_blocks(path: Path, pages: int, rust: Path) -> list[dict[str, Any]]:
    rows = []
    for i in range(BLOCKS):
        for binary in (rust, None) if i % 2 else (None, rust):
            store_path = path.with_suffix(f".{i}.{len(rows)}.db")
            with closing(sqlite3.connect(store_path)) as db:
                rows.append(record_trial(i + 1, PairedTrial(db, path, pages, binary)))
    return rows


def score(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Positive differences favor Rust. Resample whole pairs, never individual jobs."""
    index = {(r["pages"], r["trial"], r["owner"]): r for r in rows}
    if len(rows) != len(index) or len(rows) != BLOCKS * 4 or any("error" in r for r in rows):
        raise ValueError("incomplete pairs")
    if any(r["reports"] != 24 or not r["owner_survived"] for r in rows):
        raise ValueError("incomplete trial")
    pairs = [
        (index[32, i, "python"]["delivery_p95_ms"], index[32, i, "rust"]["delivery_p95_ms"])
        for i in range(1, BLOCKS + 1)
    ]
    differences = [a - b for a, b in pairs]
    rng = random.Random(1384)
    bootstrap = sorted(median(rng.choices(differences, k=BLOCKS)) for _ in range(10000))
    interval = [bootstrap[249], bootstrap[9749]]
    wins = sum(d > 0 for d in differences)
    metrics = {}
    for owner in ("python", "rust"):
        group = [r for r in rows if r["owner"] == owner]
        metrics[owner] = {
            "long": p95([x for r in group if r["pages"] == 32 for x in r["delivery_ms"]]),
            "short": p95([x for r in group if r["pages"] == 2 for x in r["delivery_ms"]]),
            "queue": p95([x for r in group for x in r["queue_ms"]]),
            "recovery": p95([r["recovery_ms"] for r in group]),
            "memory": max(r["peak_private_mib"] for r in group),
        }
    py, rs = metrics["python"], metrics["rust"]
    checks = {
        "long_percent": rs["long"] <= py["long"] * 0.90,
        "long_ms": py["long"] - rs["long"] >= 5,
        "wins": wins >= 14,
        "interval": interval[0] > 0,
        "short": rs["short"] <= py["short"] * 1.05,
        "queue": rs["queue"] <= py["queue"] * 1.05,
        "recovery": rs["recovery"] <= py["recovery"] * 1.1,
        "memory": rs["memory"] <= py["memory"] + 16,
    }
    return {"metrics": metrics, "wins": wins, "interval_ms": interval, "criteria": checks}
