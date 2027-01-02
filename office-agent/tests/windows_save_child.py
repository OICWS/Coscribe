"""One disposable child for the Windows interruption check of today's save."""

import mmap
import os
import struct
import sys
import time
from pathlib import Path

OLD = b"old version\n" * 4096
NEW = b"new version\n" * 8192


def run() -> None:
    from coscribe.state_files import replace_with_retry

    target = Path("document.txt")
    staged = Path("staged.tmp")
    assert target.read_bytes() == OLD and staged.read_bytes() == NEW
    with Path("timing").open("r+b") as stream, mmap.mmap(stream.fileno(), 32) as marks:

        def observe(frame: object, event: str, function: object) -> None:
            if function is os.replace:
                if event == "c_call":
                    struct.pack_into("<Q", marks, 8, time.perf_counter_ns())
                elif event == "c_return":
                    struct.pack_into("<Q", marks, 16, time.perf_counter_ns())
                elif event == "c_exception":
                    marks[2] = 1  # A retry would make this interval ambiguous.

        marks[0] = 1
        if sys.argv[1] == "interrupt":
            limit = time.monotonic() + 10
            while not marks[1]:
                if time.monotonic() > limit:
                    raise TimeoutError("No start signal")
            start = struct.unpack_from("<Q", marks, 24)[0]
            while time.perf_counter_ns() < start:
                pass
        sys.setprofile(observe)
        try:
            replace_with_retry(staged, target)
        finally:
            sys.setprofile(None)
        if sys.argv[1] == "interrupt":
            time.sleep(10)  # Keep the child available for a post-return stop.


if __name__ == "__main__":
    assert sys.platform == "win32" and sys.argv[1:] in (["calibrate"], ["interrupt"])
    run()
