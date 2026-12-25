"""Pictures of a Doc: kept in `assets/` of its side folder, so they travel with it, and named in the
markdown by the path from the Doc's own folder (`plan.doc/assets/chart.png`)."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from PIL import Image

from ..._doc_marker import own_picture
from ..._file_locks import file_lock
from .files import side_folder

MAX_ASSET_BYTES = 8 * 1024 * 1024
_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "GIF": ".gif", "WEBP": ".webp"}
_MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


class DocAssetRefused(ValueError):
    """A picture this module will not keep. `code` says why (`too_big`, `not_a_picture` or
    `format`); the caller shows its own text for it, never this exception's."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _gif_ends(data: bytes) -> bool:
    """Walks the blocks to the trailer: a file cut short runs out before it."""

    def blocks(at: int) -> int:
        while data[at]:
            at += data[at] + 1
        return at + 1

    def palette(flags: int) -> int:
        return 3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0

    try:
        at = 13 + palette(data[10])
        while data[at] != 0x3B:
            if data[at] == 0x21:
                at = blocks(at + 2)
            elif data[at] == 0x2C:
                at = blocks(at + 11 + palette(data[at + 9]))
            else:
                return False
    except IndexError:
        return False
    return True


def _whole(image: Image.Image, data: bytes) -> bool:
    """Whether the picture is all there, found without decoding it at full size, which a small file
    can make very large."""
    if image.format == "PNG":
        image.verify()  # every chunk to the last, with its checksum
    elif image.format == "JPEG":
        image.draft("L", (1, 1))  # decodes at an eighth of the size
        image.load()
    elif image.format == "GIF":
        return _gif_ends(data)
    elif image.format == "WEBP":
        return len(data) >= 8 + int.from_bytes(data[4:8], "little")
    return True


def add_doc_asset(path: Path, name: str, data: bytes) -> dict[str, Any]:
    """Keeps a picture the person adds under a free name and returns `src`, the path the markdown
    names it by, and its size in px. `DocAssetRefused` for anything that is not a PNG, JPEG, GIF or
    WebP picture, or is over 8 MB."""
    if len(data) > MAX_ASSET_BYTES:
        raise DocAssetRefused("too_big")
    try:
        with Image.open(io.BytesIO(data)) as image:
            kind, (width, height) = image.format, image.size
            whole = _whole(image, data)
    # A damaged PNG raises SyntaxError.
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise DocAssetRefused("not_a_picture") from error
    if kind not in _FORMATS:
        raise DocAssetRefused("format")
    if not whole:
        raise DocAssetRefused("not_a_picture")
    folder = side_folder(path)
    assets = folder / "assets"
    # Block saves bind the picture set until the published body has been confirmed.
    with file_lock(path):
        assets.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^\w-]+", "-", Path(name).stem).strip("-")[:60] or "picture"
        ext = _FORMATS[kind]
        target = assets / f"{stem}{ext}"
        n = 1
        while target.exists():
            n += 1
            target = assets / f"{stem}-{n}{ext}"
        target.write_bytes(data)
    return {"src": f"{folder.name}/assets/{target.name}", "width": width, "height": height}


def read_doc_asset(path: Path, src: str) -> tuple[bytes, str] | None:
    """The bytes and media type of a picture of this Doc named by its markdown path, or None for
    a path that is not one of its pictures (another folder, a parent, a file that is not one)."""
    folder = side_folder(path)
    name = own_picture(src, folder.name)
    if name is None:
        return None
    media = _MEDIA.get(Path(name).suffix.lower())
    file = folder / "assets" / name
    if media is None or not file.is_file():
        return None
    # A link in the side folder must not turn a Doc export into an external file read.
    if file.resolve() != path.parent.resolve() / folder.name / "assets" / name:
        return None
    return file.read_bytes(), media
