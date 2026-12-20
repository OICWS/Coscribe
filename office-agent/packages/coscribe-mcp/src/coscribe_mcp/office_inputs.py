"""Bound the two local document inputs before passing immutable bytes to an engine."""

from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from mcp.server.fastmcp.exceptions import ToolError

from .workspace import MAX_FILE_BYTES

_MAX_EXPANDED_BYTES = 100 * 1024 * 1024
_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_DOCUMENT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
_FORMATS = {
    ".xlsx": ("xl/workbook.xml", "spreadsheetml.sheet"),
    ".pptx": ("ppt/presentation.xml", "presentationml.presentation"),
    ".docx": ("word/document.xml", "wordprocessingml.document"),
}
EXTENSIONS = frozenset(_FORMATS) | {".pdf"}


def read_package(path: Path) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ToolError("The file exceeds the 64 MiB read limit.")
    if path.suffix.lower() == ".pdf":
        return data
    main, kind = _FORMATS[path.suffix.lower()]
    expected = f"application/vnd.openxmlformats-officedocument.{kind}.main+xml"
    with ZipFile(BytesIO(data)) as archive:
        if sum(part.file_size for part in archive.infolist()) > _MAX_EXPANDED_BYTES:
            raise ToolError("The expanded document exceeds 100 MiB.")
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ToolError("Duplicate document parts.")
        types = ET.fromstring(archive.read("[Content_Types].xml"))
        roots = ET.fromstring(archive.read("_rels/.rels"))
        declared = [
            node.get("ContentType")
            for node in types.findall(_TYPES + "Override")
            if node.get("PartName") == "/" + main
        ]
        links = [
            node for node in roots.findall(_RELS + "Relationship") if node.get("Type") == _DOCUMENT
        ]
        if (
            declared != [expected]
            or len(links) != 1
            or links[0].get("TargetMode", "Internal") != "Internal"
            or links[0].get("Target") not in (main, "/" + main)
            or main not in archive.namelist()
        ):
            raise ToolError("The document package does not match its format.")
    return data
