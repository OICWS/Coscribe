"""Embedded raster validation and replacement for native PowerPoint writers."""

from __future__ import annotations

import hashlib
import io
from collections.abc import Callable
from typing import Any

from PIL import Image
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from .verification import EditScope
from .xmlns import A14_NS, R_NS

MAX_ASSET_BYTES = 15 * 1024 * 1024
ASSET_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "GIF": ".gif", "WEBP": ".webp"}
LEGACY_RASTERS = {"BMP", "TIFF"}


def validated_picture(data: bytes, *, native: bool = False) -> dict[str, Any]:
    """The same content identity and intrinsic size for every insertion path."""
    if not data or len(data) > MAX_ASSET_BYTES:
        raise ValueError("invalid picture size")
    try:
        with Image.open(io.BytesIO(data)) as image:
            kind, (width, height) = image.format, image.size
            if (kind not in ASSET_FORMATS and kind not in LEGACY_RASTERS) or (
                native and kind == "WEBP"
            ):
                raise ValueError("unsupported picture")
            if width * height > 40_000_000:
                raise ValueError("picture too large")
            image.verify()
        with Image.open(io.BytesIO(data)) as decoded:
            decoded.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError("not a picture") from e
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "width": width,
        "height": height,
        "format": kind,
    }


def replaceable_picture(shape: Any) -> bool:
    """Exclude links, media posters and alternative renderings such as SVG fallbacks."""
    el = shape._element
    if not el.tag.endswith("}pic") or shape.is_placeholder:
        return False
    if el.xpath(
        ".//*[@noSelect='1' or @noSelect='true'] | .//p:extLst"
        " | ./p:nvPicPr/p:nvPr/*[local-name() != 'custDataLst']"
    ):
        return False
    # PowerPoint often writes useLocalDpi on an ordinary raster. An SVG
    # fallback or image layer can instead display a different relationship.
    for ext in el.xpath("./p:blipFill/a:blip/a:extLst/a:ext"):
        if len(ext) != 1 or ext[0].tag != f"{{{A14_NS}}}useLocalDpi":
            return False
    blips = el.xpath("./p:blipFill/a:blip")
    if len(blips) != 1 or blips[0].get(f"{{{R_NS}}}link") is not None:
        return False
    rid = blips[0].get(f"{{{R_NS}}}embed")
    if not rid or rid not in shape.part.rels:
        return False
    rel = shape.part.rels[rid]
    return bool(not rel.is_external and rel.reltype == RT.IMAGE)


def replace_picture(
    shape: Any,
    scope: EditScope,
    number: int,
    data: bytes,
    attach: Callable[[str], str] | None = None,
) -> None:
    """Repoint one blip. Never change a shared relationship or overwrite its part."""
    if not replaceable_picture(shape):
        raise ValueError("Expected a plain embedded picture")
    record = validated_picture(data, native=True)
    scope.picture_reference(number, shape.shape_id)
    if shape.image.blob == data:
        return
    if attach is None:
        part, rid = shape.part.get_or_add_image_part(io.BytesIO(data))
        if part.blob != data:
            raise ValueError("Picture content mismatch")
    else:
        rid = attach(record["format"].lower())
    shape._element.blipFill.blip.rEmbed = rid
