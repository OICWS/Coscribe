"""Publish a completed deck beside its target, with the same Windows retry as the app."""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path


def write_atomically(path: Path, write: Callable[[Path], object]) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        write(tmp)
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                # Windows indexers can hold a freshly written file briefly.
                if sys.platform != "win32" or attempt == 4:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        tmp.unlink(missing_ok=True)


def publish_copy(path: Path, data: bytes) -> None:
    """Expose complete bytes without replacing even a concurrently created destination."""
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=path.parent) as staging:
        source = Path(staging) / "copy.pptx"
        source.write_bytes(data)
        # A preflight exists() followed by replace() would race another writer.
        os.link(source, path)
