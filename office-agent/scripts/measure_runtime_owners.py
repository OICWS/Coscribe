"""Paired Windows baseline for #1384. Only synthetic, read-only PDF jobs.

Run from office-agent with the packages and PYTHONPATH in runtime-comparison.yml.
The driver owns admission and verified delivery. A disposable application runs the
in-process owner with two threads, or a Python supervisor with two spawned workers.
The latter can lose a worker without losing its own process. No production state is used.
"""

from __future__ import annotations

import json
import math
import multiprocessing as mp
import os
import platform
import sqlite3
import sys
import tempfile
import time
import traceback
from contextlib import closing
from multiprocessing.connection import Connection
from pathlib import Path
from threading import Thread
from typing import Any

from coscribe_pdf import page_texts

CLOCK = time.perf_counter_ns
CAPACITY = 8
RESTARTED = object()
SPAWN = mp.get_context("spawn")


def read(path: Path, die: bool) -> tuple[int, int, list[tuple[int, str]]]:
    started = CLOCK()
    report = page_texts(path)
    if die:
        os._exit(73)  # After the read, before the owner receives the result.
    return started, os.getpid(), report


def worker(channel: Connection) -> None:
    with channel:
        while request := channel.recv():
            path, count, die = request
            channel.send([read(path, die) for _ in range(count)])


def owner(channel: Connection, separate: bool) -> None:
    # Two identical FIFO lanes. Direct pipes let us join the actual failed worker
    # before retry, without a pool feeder writing to a closed handle on Windows.
    def start_lane() -> tuple[Connection, Any]:
        parent, child = SPAWN.Pipe()
        lane = SPAWN.Process if separate else Thread
        task = lane(target=worker, args=(child,), daemon=True)
        task.start()
        if separate:
            child.close()
        return parent, task

    lanes = [start_lane(), start_lane()]
    try:
        while request := channel.recv():
            path, count, die = request
            admitted = min(count, CAPACITY)
            for i, (pipe, _) in enumerate(lanes):
                if n := (admitted + 1 - i) // 2:
                    pipe.send((path, n, die))
            results = []
            for i, (pipe, task) in enumerate(lanes[:admitted]):
                try:
                    if not pipe.poll(30):
                        raise TimeoutError("worker stalled")
                    results.extend(pipe.recv())
                except (EOFError, BrokenPipeError):
                    task.join(5)
                    if not separate or not die or admitted != 1 or task.exitcode != 73:
                        raise
                    pipe.close()
                    lanes[i] = start_lane()
                    channel.send(None)
                    break
            else:
                channel.send(results)
    finally:
        for pipe, task in lanes:
            if task.is_alive():
                pipe.send(None)
            pipe.close()
            task.join(5)
            if task.is_alive() or (separate and task.exitcode):
                raise RuntimeError("worker did not exit cleanly")
        channel.close()


def private_bytes() -> int:
    """Simultaneous samples, never a sum of peaks from different instants."""
    import psutil

    driver = psutil.Process()
    total = 0
    for process in [driver, *driver.children(recursive=True)]:
        try:
            if sys.platform == "win32":
                total += process.memory_info().private
            else:  # Smoke check only. USS does not equal Windows private commit.
                total += process.memory_full_info().uss
        except psutil.NoSuchProcess:
            continue
    return total


class Trial:
    def __init__(self, separate: bool, store: sqlite3.Connection, path: Path, pages: int):
        self.separate = separate
        self.store = store
        self.path = path
        self.expected = [(n, f"Page {n}") for n in range(1, pages + 1)]
        self.peak = 0
        self.delays: list[float] = []
        self.delivery: list[float] = []
        self.workers: set[int] = set()

    def start(self) -> None:
        self.channel, child = SPAWN.Pipe()
        self.process = SPAWN.Process(target=owner, args=(child, self.separate))
        self.process.start()
        child.close()

    def close(self) -> None:
        try:
            if self.process.is_alive():
                self.channel.send(None)
        except (EOFError, BrokenPipeError, OSError):
            pass
        finally:
            self.channel.close()
            self.process.join(5)
            if self.process.is_alive():
                self.process.kill()
                self.process.join(5)
                raise RuntimeError("owner did not shut down")
            if self.process.exitcode not in (0, 73):
                raise RuntimeError(f"owner exit {self.process.exitcode}")

    def owner_alive(self) -> bool:
        return bool(self.process.is_alive())

    def exchange(self, count: int, die: bool) -> Any:
        self.channel.send((self.path, count, die))
        deadline = time.monotonic() + 45
        # Windows may report the injected exit at poll (WinError 109)
        # before recv. Require the same exit code at either point.
        try:
            while True:
                self.peak = max(self.peak, private_bytes())
                if self.channel.poll(0.005):
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError("worker did not respond")
            return self.channel.recv()
        except (EOFError, BrokenPipeError):
            if not die or self.separate:
                raise
            self.process.join(5)
            if self.process.exitcode != 73:
                raise RuntimeError("unexpected owner exit") from None
            self.close()
            self.start()
            return RESTARTED

    def burst(self, count: int, *, die: bool = False, timed: bool = False) -> int:
        admitted = CLOCK()
        results = self.exchange(count, die)
        if results is RESTARTED:
            return 0
        if die:
            if results is not None or not self.separate or not self.owner_alive():
                raise RuntimeError("unexpected delivery or loss of supervisor")
            return 0
        if len(results) != min(count, CAPACITY):
            raise RuntimeError("missing result")
        for started, pid, report in results:
            if [(n, text.strip()) for n, text in report] != self.expected:
                raise RuntimeError("incorrect page or text")
            if timed:
                self.workers.add(pid)
                self.delays.append((started - admitted) / 1e6)
                self.delivery.append((CLOCK() - admitted) / 1e6)
        return len(results)

    def accept(self, key: str) -> bool:
        # The same persistent gate applies to both owners, including late replies.
        with self.store:
            return (
                self.store.execute(
                    "UPDATE jobs SET status='delivered' WHERE id=? AND status='pending'", (key,)
                ).rowcount
                == 1
            )

    def faults(self) -> float:
        if self.burst(CAPACITY + 1) != CAPACITY:
            raise RuntimeError("queue limit not enforced")
        with self.store:
            self.store.execute("CREATE TABLE jobs(id TEXT PRIMARY KEY, status TEXT)")
            for key in ("cancelled", "revoked", "retry"):
                self.store.execute("INSERT INTO jobs VALUES (?, 'pending')", (key,))
        for key in ("cancelled", "revoked"):
            self.burst(1)
            with self.store:
                self.store.execute("UPDATE jobs SET status=? WHERE id=?", (key, key))
            if self.accept(key):
                raise RuntimeError("late result delivered")
        before = CLOCK()
        self.burst(1, die=True)
        if self.store.execute("SELECT status FROM jobs WHERE id='retry'").fetchone() != (
            "pending",
        ):
            raise RuntimeError("unverified success")
        self.burst(1)
        if not self.accept("retry") or self.accept("retry"):
            raise RuntimeError("missing or duplicate delivery")
        return (CLOCK() - before) / 1e6

    def samples(self) -> dict[str, Any]:
        return {
            "owner": "separate" if self.separate else "in-process",
            "pages": len(self.expected),
            "reports": len(self.delays),
            "peak_private_mib": round(self.peak / 2**20, 2),
            "queue_ms": self.delays,
            "delivery_ms": self.delivery,
        }

    def run(self) -> dict[str, Any]:
        self.burst(CAPACITY)  # Warm imports and both workers.
        for _ in range(3):
            self.burst(CAPACITY, timed=True)
        if len(self.workers) != (2 if self.separate else 1):
            raise RuntimeError("did not exercise the intended worker processes")
        recovery = self.faults()
        return {
            "queue_p95_ms": p95(self.delays),
            "delivery_p95_ms": p95(self.delivery),
            "recovery_ms": round(recovery, 2),
            "owner_survived": self.separate,
            "checks": ["capacity", "cancelled", "revoked", "worker exit", "one delivery"],
        }


def record_trial(number: int, trial: Trial) -> dict[str, Any]:
    """Flush partial measurements to the artifact before a failure reaches CI."""
    result: dict[str, Any] = {}
    try:
        trial.start()
        try:
            result = trial.run()
        finally:
            trial.close()
    except Exception:
        result = {"error": traceback.format_exc()}
        raise
    finally:
        row = {"trial": number, **trial.samples(), **result}
        print(json.dumps(row), flush=True)
    return row


def p95(values: list[float]) -> float:
    return round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 2)


def main(rust: Path | None = None) -> None:
    from reportlab.pdfgen.canvas import Canvas

    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": sys.version,
                "memory": "private" if sys.platform == "win32" else "USS (smoke only)",
            }
        )
    )
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        for pages in (2, 32):
            path = Path(folder) / f"sample-{pages}.pdf"
            pdf = Canvas(str(path), invariant=1)
            for number in range(1, pages + 1):
                pdf.drawString(72, 720, f"Page {number}")
                pdf.showPage()
            pdf.save()
            if rust is not None:
                from owner_trial import paired_blocks

                rows.extend(paired_blocks(path, pages, rust))
                continue
            for index, separate in enumerate((False, True, True, False)):
                db = Path(folder) / f"{pages}-{index}.db"
                with closing(sqlite3.connect(db)) as store:
                    record_trial(index + 1, Trial(separate, store, path, pages))

    if rust is not None:
        from owner_trial import score

        print(json.dumps(score(rows)), flush=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--rust-trial", type=Path, metavar="EXECUTABLE")
    main(parser.parse_args().rust_trial)
