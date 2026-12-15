"""Image inputs to a generated deck. Never resolve a path supplied by a saved receipt."""

from __future__ import annotations

import hashlib
from typing import Any

from coscribe_pptx.compiler import PageReport
from coscribe_pptx.section_format import SectionError


class PictureChanged(SectionError):
    user_message = (
        "Change not saved. A linked picture changed. Restore the original picture or "
        "ask Coscribe to rebuild the presentation with the new picture."
    )


class UnverifiedPicture(SectionError):
    user_message = (
        "Change not saved. This version has no record of its linked pictures. "
        "Check the pictures and ask Coscribe to rebuild the presentation first."
    )


def picture_inputs(pages: list[PageReport]) -> dict[str, str]:
    # The reference belongs to the source, so renumbering a page or moving the whole
    # folder keeps it. Only fingerprints go into the manifest and undo log.
    inputs: dict[str, str] = {}
    for page in pages:
        for href, digest in page.image_inputs:
            key = hashlib.sha256(href.encode("utf-8")).hexdigest()
            if inputs.setdefault(key, digest) != digest:
                # A non-panel authoring build can report errors and still write a preview.
                # Neither observed version is evidence for a subsequent card edit.
                inputs[key] = ""
                page.errors.append("A picture changed during the build. Check it and build again.")
                page.unsafe_to_publish = True
    return inputs


def check_pictures(previous: dict[str, Any], inputs: dict[str, str], *, restoring: bool) -> None:
    expected = previous.get("pictures")
    if not isinstance(expected, dict):
        if inputs:
            raise UnverifiedPicture("unknown picture inputs")
        return
    # Edits may introduce and remove references. Restoring a saved state must
    # reproduce all and only the inputs that belonged to that particular state.
    if restoring and expected != inputs:
        raise PictureChanged("different pictures in history")
    if any(expected[key] != inputs[key] for key in expected.keys() & inputs.keys()):
        raise PictureChanged("linked picture changed")
