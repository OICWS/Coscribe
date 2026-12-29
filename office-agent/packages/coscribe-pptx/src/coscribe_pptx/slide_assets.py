"""Check the parts behind a generated slide's pictures and charts.

This is an extra reason to select the current file. Neither the package
digest nor the field checks on publication are derived from it.
"""

from __future__ import annotations

import json
from hashlib import sha256
from io import BytesIO
from typing import Any
from zipfile import BadZipFile, ZipFile

from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from .inspection import MAX_DECK_BYTES
from .verification import VerificationError


def workbook(blob: bytes) -> dict[str, bytes]:
    """Ignore ZIP metadata and the chart writer's own two timestamps only."""
    result = {}
    try:
        with ZipFile(BytesIO(blob)) as book:
            for member in book.infolist():
                name = member.filename
                if name in result:
                    raise VerificationError("Ambiguous embedded workbook")
                data = book.read(member)
                if name == "docProps/core.xml":
                    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False))
                    for key in ("created", "modified"):
                        stamp = root.find(f"{{http://purl.org/dc/terms/}}{key}")
                        if stamp is not None:
                            stamp.text = None
                    data = etree.tostring(root)
                result[name] = sha256(data).digest()
    except (BadZipFile, etree.XMLSyntaxError) as exc:
        raise VerificationError("Invalid embedded workbook") from exc
    return result


def _embedded(blob: bytes) -> str:
    # This runs on panel open. Skip the shortcut for large or unusual books.
    with ZipFile(BytesIO(blob)) as book:
        if sum(m.file_size for m in book.infolist()) > MAX_DECK_BYTES:
            raise VerificationError("Oversized chart workbook")
    return _hash({k: v.hex() for k, v in workbook(blob).items()})


def _hash(parts: dict[str, str]) -> str:
    return sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _chart(part: Any) -> str:
    values = {"chart": sha256(part.blob).hexdigest()}
    for rel in part.rels.values():
        if rel.is_external:
            raise VerificationError("External chart data")
        data = rel.target_part.blob
        values[rel.rId + "/" + rel.reltype] = (
            _embedded(data) if rel.reltype == RT.PACKAGE else sha256(data).hexdigest()
        )
    return _hash(values)


def asset_digest(slide: Any) -> str | None:
    """No assets need no record. An unreadable dependency can never match."""
    values: dict[str, str] = {}
    try:
        for rel in slide.part.rels.values():
            if rel.reltype == RT.IMAGE:
                if rel.is_external:
                    return ""
                values["picture/" + rel.rId] = sha256(rel.target_part.blob).hexdigest()
            elif rel.reltype.endswith(("/chart", "/chartEx")):
                if rel.is_external:
                    return ""
                # Office may have exchanged its rId with that of the notes.
                # The drawing digest already binds each use to this target.
                values["chart/" + rel.target_ref] = _chart(rel.target_part)
    except (BadZipFile, KeyError, OSError, RuntimeError, VerificationError):
        return ""
    return _hash(values) if values else None


def assets_match(entry: dict[str, Any], slide: Any) -> bool:
    digest = asset_digest(slide)
    return digest != "" and digest == entry.get("assets")
