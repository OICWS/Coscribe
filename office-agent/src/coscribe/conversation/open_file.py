"""An open viewer supplies context only. It never advances a tool's read revision."""

from __future__ import annotations

import hashlib
import os
from io import BytesIO
from pathlib import Path
from typing import BinaryIO
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from ..tools import WorkspaceScope
from .wire import OpenFile

_OFFICE = {
    ".xlsx": ("xl/workbook.xml", "workbook"),
    ".docx": ("word/document.xml", "document"),
    ".pptx": ("ppt/presentation.xml", "presentation"),
}


def _type(file: Path, stream: BinaryIO) -> str | None:
    suffix = file.suffix.lower()
    if suffix in _OFFICE:
        part, root = _OFFICE[suffix]
        with ZipFile(stream) as package:
            package.getinfo("[Content_Types].xml")
            # Bound the read even when the archive expands into a huge document.
            with package.open(part) as body:
                header = BytesIO(body.read(16_384))
                _, first = next(ET.iterparse(header, events=("start",)))
                if first.tag.endswith("}" + root):
                    return suffix[1:]
        return None
    if suffix == ".pdf":
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            return "pdf" if PdfReader(stream).root_object.get("/Type") == "/Catalog" else None
        except PdfReadError:
            return None
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".avif"}:
        from PIL import Image

        with Image.open(stream) as image:
            return image.format.lower() if image.format else None
    sample = stream.read(8192)
    if b"\0" in sample:
        return None
    return {
        ".md": "markdown",
        ".markdown": "markdown",
        ".csv": "csv",
        ".tsv": "tsv",
        ".html": "html",
        ".htm": "html",
        ".svg": "svg",
        ".json": "json",
    }.get(suffix, "text")


def viewer_file(scope: WorkspaceScope, path: str) -> OpenFile | None:
    try:
        file = scope.resolve(path)
        if not file.is_file():
            return None
        with file.open("rb") as stream:
            before = os.fstat(stream.fileno())
            kind = _type(file, stream)
            if not kind:
                return None
            stream.seek(0)
            revision = hashlib.file_digest(stream, "sha256").hexdigest()
            after = file.stat()
            if not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns:
                return None
        return OpenFile(path=str(file), type=kind, revision=revision)
    except (OSError, ValueError, RuntimeError, KeyError, BadZipFile, ET.ParseError):
        return None


def still_open(
    scope: WorkspaceScope, history: WorkspaceScope | None, expected: dict[str, str]
) -> bool:
    # WebSocket JSON is untrusted. Compare the whole record, including the canonical path.
    if (
        history is None
        or not isinstance(expected, dict)
        or not isinstance(expected.get("path"), str)
    ):
        return False
    try:
        history.resolve(expected["path"])
    except (OSError, ValueError, RuntimeError):
        return False
    return viewer_file(scope, expected["path"]) == expected
