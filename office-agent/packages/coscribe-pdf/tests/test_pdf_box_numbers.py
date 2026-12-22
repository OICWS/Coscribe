"""Page box coordinates are PDF numbers, not type-sensitive identifiers."""

from io import BytesIO

import pytest
from coscribe_pdf import Scope, compare
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, FloatObject, NameObject, NumberObject


class _SpelledReal(FloatObject):
    # The writer normally shortens 400.0 to 400; keep the legal real spelling in the file.
    def write_to_stream(self, stream, encryption_key=None) -> None:
        stream.write(f"{float(self):.9f}".encode("ascii"))


def _pdf(key: str, *, decimals: bool = False, delta: float = 0, title: str = "Source") -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=500)
    make = _SpelledReal if decimals else NumberObject
    page[NameObject(key)] = ArrayObject([make(n) for n in (0, 0, 400 + delta, 500)])
    writer.add_metadata({"/Title": title})
    data = BytesIO()
    writer.write(data)
    return data.getvalue()


@pytest.mark.parametrize("key", ["/MediaBox", "/CropBox", "/ArtBox", "/BleedBox", "/TrimBox"])
def test_integer_and_real_spellings_of_an_unchanged_rectangle_are_equivalent(key: str) -> None:
    scope = Scope(properties=frozenset({"/Title"}))
    original = _pdf(key)
    same_box = _pdf(key, decimals=True, title="Revision")
    assert b"400.000000000" in same_box
    report = compare(original, same_box, scope)
    assert report.requested == ["property /Title"]
    assert report.collateral == [] and report.unverified == []


@pytest.mark.parametrize("delta", [0.25, 0.00000001])
def test_actual_fractional_coordinate_changes_remain_collateral(delta: float) -> None:
    scope = Scope(properties=frozenset({"/Title"}))
    changed = _pdf("/MediaBox", decimals=True, delta=delta, title="Revision")
    report = compare(_pdf("/MediaBox", decimals=True), changed, scope)
    assert report.requested == ["property /Title"]
    assert report.collateral == ["geometry on page 1"]


def test_a_missing_box_is_not_the_same_as_a_new_explicit_box() -> None:
    report = compare(_pdf("/MediaBox"), _pdf("/TrimBox", decimals=True), Scope())
    assert report.collateral == ["geometry on page 1"]
