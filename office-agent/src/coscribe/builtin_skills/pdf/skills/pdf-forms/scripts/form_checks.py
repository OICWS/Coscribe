"""Checks shared by the two Coscribe PDF form writers."""

import sys

from pypdf import PdfReader
from pypdf.generic import is_null_or_none


def check_input_pdf(reader: PdfReader) -> None:
    # Even a document that opens with an empty password can be encrypted.
    if reader.is_encrypted:
        sys.exit(
            "ERROR: This PDF is encrypted. Cannot preserve its protection. No PDF written."
        )
    # A blank signature field or Reader usage rights (/UR3 on IRS forms)
    # do not mean the person has signed the document.
    permissions = reader.root_object.get("/Perms", {})
    if permissions.get("/DocMDP") or any(
        field.get_inherited("/FT") == "/Sig" and not is_null_or_none(field.get("/V"))
        for field in (reader.get_fields() or {}).values()
    ):
        sys.exit(
            "ERROR: This PDF is signed. Filling it could invalidate the signature. No PDF written."
        )


def has_usage_rights(reader: PdfReader) -> bool:
    # Append changes so Reader's usage-rights signature still covers the original bytes.
    return "/UR3" in reader.root_object.get("/Perms", {})


def check_text_appearance(text: object, location: str) -> None:
    # The default PDF fonts use WinAnsi. A Unicode /V or /Contents alone
    # cannot make missing glyphs appear when the viewer draws /AP.
    try:
        str(text).encode("cp1252")
    except UnicodeEncodeError:
        sys.exit(
            f"ERROR: Cannot save a reliable text appearance for {location}. "
            "This text needs an embedded font the script cannot supply. No PDF written."
        )
