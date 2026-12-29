"""Checks shared by the two Coscribe PDF form writers."""

import sys


def check_input_pdf(reader):
    # Even a document that opens with an empty password can be encrypted.
    if reader.is_encrypted:
        sys.exit("ERROR: This PDF is encrypted. Cannot preserve its protection. No PDF written.")


def check_text_appearance(text, location):
    # The default PDF fonts use WinAnsi. A Unicode /V or /Contents alone
    # cannot make missing glyphs appear when the viewer draws /AP.
    try:
        str(text).encode("cp1252")
    except UnicodeEncodeError:
        sys.exit(
            f"ERROR: Cannot save a reliable text appearance for {location}. "
            "This text needs an embedded font the script cannot supply. No PDF written."
        )
