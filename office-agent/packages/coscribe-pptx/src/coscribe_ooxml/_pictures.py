"""Pictures as Office draws them: Word and PowerPoint ignore the note in a photo's EXIF data that
says which way up it is, so the pixels themselves have to be turned."""

from __future__ import annotations

import io

from PIL import Image, ImageOps

_ORIENTATION = 274
# Above this a photo saved without loss is several times the size of the JPEG it was.
_LOSSLESS_PIXELS = 1_000_000
_ONE_PICTURE = {"JPEG", "MPO", "PNG", "TIFF", "WEBP"}


def upright_picture(data: bytes) -> bytes:
    """The same picture with its pixels the way up it is meant to be seen. A picture without such
    a note, or one Pillow can't read, comes back as the bytes given."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            way = image.getexif().get(_ORIENTATION, 1)
            if image.format not in _ONE_PICTURE or way not in range(2, 9):
                return data
            # Every MPO photo has more frames; only the first one is the picture.
            if image.format != "MPO" and getattr(image, "is_animated", False):
                return data
            photo = (
                image.format in ("JPEG", "MPO") and image.width * image.height > _LOSSLESS_PIXELS
            )
            tables = getattr(image, "quantization", None)
            turned = ImageOps.exif_transpose(image)
            icc = image.info.get("icc_profile")
            # Office takes a picture's size on the page from its resolution.
            keep = {}
            if dpi := image.info.get("dpi"):
                keep["dpi"] = dpi[::-1] if way >= 5 else dpi
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return data
    if turned.mode == "CMYK":
        if icc:
            photo = True  # only the JPEG can keep the inks that the profile describes
        else:
            turned, tables = turned.convert("RGB"), None
    out = io.BytesIO()
    if photo:
        # The photo's own tables keep its size and quality through the second encoding.
        quality = {"qtables": tables} if tables else {"quality": 95}
        turned.save(out, "JPEG", icc_profile=icc, subsampling=0, **quality, **keep)
    else:
        turned.save(out, "PNG", icc_profile=icc, **keep)
    return out.getvalue()
