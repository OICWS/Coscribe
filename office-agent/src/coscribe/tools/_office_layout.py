"""A complete, static Office layout can serve several tools of one reader in one turn.

Keep only immutable PDF bytes. The caller has already resolved its own permissions and still
owns the temporary destination, publication, page selection, drawing and all checks.
"""

from __future__ import annotations

import threading
import zlib
from collections.abc import Callable
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from lxml import etree

from ._file_locks import file_lock
from ._pdfium import PDFIUM_LOCK
from ._revisions import TurnCheck, mark_this_turn, marked_this_turn
from ._workspace import _TURN_FOLDERS

_MAX_PDF = 8 * 1024 * 1024
_SLOTS = 4
_slot_lock = threading.Lock()
_MAIN = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}
_DYNAMIC = (
    "fldSimple",
    "delInstrText",
    "f",
    "formula",
    "definedName",
    "headerFooter",
    "externalReference",
    "oleObject",
    "altChunk",
    "connection",
    "queryTable",
    "dataBinding",
    "subDoc",
)


def _room(source: Path) -> bool:
    # TurnCheck replaces the previous version at the same path. Different paths can be
    # converting on different workers, so claim a bounded number of slots atomically.
    with _slot_lock:
        if marked_this_turn("layout", source):
            return True
        if all(mark_this_turn("layout slot", i) for i in range(_SLOTS)):
            return False
        mark_this_turn("layout", source)
        return True


def _static_xml(name: str, data: bytes) -> bool:
    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        return False
    if name.endswith(".rels"):
        for link in root:
            target = link.get("Target", "")
            if link.get("TargetMode", "Internal") != "Internal" or not target:
                return False
            if ":" in target or "\\" in target or target.startswith("//"):
                return False
        return True
    # Even without an external relationship, fields, spreadsheet formulas and header codes
    # can consult the clock or open another file. The Word writer adds a PAGE footer.
    for node in root.iter("{*}instrText"):
        if (node.text or "").strip().upper() not in {"PAGE", "NUMPAGES"}:
            return False
    if next(root.iter(*("{*}" + tag for tag in _DYNAMIC)), None) is not None:
        return False
    # The standard PowerPoint template contains unused date placeholders on the master.
    for field in root.iter("{*}fld"):
        if field.get("type") == "slidenum":
            continue
        if not name.startswith(("ppt/slidemasters/", "ppt/slidelayouts/")):
            return False
        shape = next(field.iterancestors("{*}sp"), None)
        if shape is None or shape.find(".//{*}ph[@type='dt']") is None:
            return False
    if name.startswith("ppt/slides/") and root.find(".//{*}ph[@type='dt']") is not None:
        return False
    return True


def _self_contained(source: Path) -> bool:
    try:
        with ZipFile(source) as package:
            entries = package.infolist()
            names = {part.filename.lower() for part in entries}
            if (
                len(entries) > 4096
                or len(names) != len(entries)
                or sum(part.file_size for part in entries) > 64 * 1024 * 1024
                or _MAIN[source.suffix.lower()] not in names
            ):
                return False
            for part in entries:
                name = part.filename.lower()
                if name.endswith((".xml", ".rels")):
                    if not _static_xml(name, package.read(part)):
                        return False
                elif not (
                    part.is_dir()
                    or name.startswith("ppt/printersettings/")
                    or name.endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp"))
                ):
                    return False
            return True
    except (OSError, BadZipFile, ValueError, RuntimeError, etree.XMLSyntaxError, zlib.error):
        return False


def _pdf(target: Path) -> bytes | None:
    import pypdfium2 as pdfium

    try:
        if target.is_symlink() or not target.is_file() or target.stat().st_size > _MAX_PDF:
            return None
        with target.open("rb") as stream:
            data = stream.read(_MAX_PDF + 1)
        if len(data) <= _MAX_PDF and data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"):
            with PDFIUM_LOCK, pdfium.PdfDocument(data) as document:
                if len(document):
                    return data
    except (OSError, ValueError, pdfium.PdfiumError):
        return None
    return None


def _stamp(path: Path) -> tuple[int, ...]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _dependencies(launcher: Path, profile: Path | None) -> list[Path]:
    # The launcher may be a small wrapper. A first run may also create the settings file.
    files = [launcher]
    if profile is not None:
        for path in (
            launcher.with_name("soffice.bin"),
            profile / "user" / "registrymodifications.xcu",
        ):
            if path.is_file():
                files.append(path)
    return files


def write_layout(
    source: Path,
    target: Path,
    render: Callable[[], None],
    program: str,
    executable: Path | None,
    profile: Path | None = None,
) -> None:
    folders = _TURN_FOLDERS.get()
    if (
        folders is None
        or executable is None
        or source.suffix.lower() not in _MAIN
        or target.exists()
        or target.is_symlink()
    ):
        render()
        return
    with file_lock(source):
        try:
            launcher = executable.resolve(strict=True)
            if profile is not None:
                profile = profile.resolve()
            before = _stamp(source), _stamp(launcher), tuple(folders[1])
        except (OSError, RuntimeError):
            render()
            return
        # TurnCheck hashes the entire source on each call and again before remembering.
        # The stamp also catches a replacement during conversion, including a save and undo.
        basis = program, launcher, profile, before
        check = TurnCheck("OfficeLayout", source, basis=basis)
        prior = check.previous()
        if prior and prior["files"] == _dependencies(launcher, profile):
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(prior["pdf"])
        else:
            prior = None
            render()
        if before != (_stamp(source), _stamp(launcher), tuple(folders[1])):
            raise ValueError("The file, office program or folder access changed during conversion.")
        if not prior and _self_contained(source) and (data := _pdf(target)) and _room(source):
            files = _dependencies(launcher, profile)
            check.remember({"pdf": data, "files": files}, files)
