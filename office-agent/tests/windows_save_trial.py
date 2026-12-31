"""Disposable Windows experiment only. No application code imports this module."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sys
from pathlib import Path

ORIGINAL = b"initial version\n"
EDIT = b"ordinary edit\n"
OUTSIDE = b"independent edit\n"
SECOND = b"later independent edit\n"


def require_ntfs(folder: Path) -> None:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    root = ctypes.create_unicode_buffer(32768)
    name = ctypes.create_unicode_buffer(64)
    assert kernel.GetVolumePathNameW(str(folder.resolve()), root, len(root))
    assert kernel.GetDriveTypeW(root.value) == 3  # DRIVE_FIXED
    assert kernel.GetVolumeInformationW(root.value, None, 0, None, None, None, name, len(name))
    assert name.value == "NTFS"


def permissions(path: Path) -> bytes:
    # Compare the DACL in memory only. Never print account information.
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    data = ctypes.create_string_buffer(65536)
    size = ctypes.c_ulong()
    if not security.GetFileSecurityW(str(path), 4, data, len(data), ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    return hashlib.sha256(data.raw[: size.value]).digest()


def replace(target: Path, staged: Path, backup: Path) -> int:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if kernel.ReplaceFileW(str(target), str(staged), str(backup), 0, None, None):
        return 0
    return ctypes.get_last_error()


def record(path: Path, data: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def pause(step: str) -> None:
    print(step, flush=True)
    if input() != "continue":
        raise RuntimeError("unexpected trial instruction")


def restore_name(folder: Path, backup: Path) -> None:
    target = folder / "file"
    if not target.exists() and backup.exists():
        # Windows rename fails if someone has already filled the gap.
        temp = folder / "restart-copy"
        record(temp, backup.read_bytes())
        try:
            temp.rename(target)
        except FileExistsError:
            pass


def run(folder: Path, restart: bool) -> str:
    require_ntfs(folder)
    target = folder / "file"
    staged = folder / "edit"
    backup = folder / "displaced"
    second = folder / "during-repair"
    prepared = folder / "prepared"
    if not restart:
        assert target.read_bytes() == ORIGINAL
        record(folder / "before", ORIGINAL)
        record(staged, EDIT)
        pause("copied")
        if target.read_bytes() != ORIGINAL:
            return "changed"
        record(prepared, json.dumps([backup.name, second.name]).encode())
        pause("prepared")
        error = replace(target, staged, backup)
        if error:
            restore_name(folder, backup)
            raise OSError(error, "trial replacement failed")
        pause("published")
    elif not prepared.exists():
        return "unfinished"
    else:
        assert json.loads(prepared.read_bytes()) == [backup.name, second.name]
        restore_name(folder, second if second.exists() else backup)
        if not backup.exists():
            return "unfinished"

    caught = backup.read_bytes()
    if hashlib.sha256(caught).digest() != hashlib.sha256((folder / "before").read_bytes()).digest():
        if target.read_bytes() == EDIT and not second.exists():
            repair = folder / "repair"
            if not repair.exists():
                record(repair, caught)
            assert repair.read_bytes() == caught
            pause("repair-ready")
            error = replace(target, repair, second)
            if error:
                restore_name(folder, second)
                raise OSError(error, "trial repair failed")
            pause("repaired")
        return "conflict"
    if target.read_bytes() != EDIT:
        return "uncertain"
    pause("read-back")
    return "confirmed" if target.read_bytes() == EDIT else "uncertain"


if __name__ == "__main__":
    directory = Path.cwd()
    assert sys.platform == "win32" and (directory / "trial-marker").read_bytes() == b"synthetic"
    result = run(directory, sys.argv[1] == "restart")
    record(directory / "result", result.encode())
