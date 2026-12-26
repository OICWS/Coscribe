"""WritePdf must not replace a recipient's name with a row of black squares."""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from pypdf import PdfReader

from coscribe.tools.office.pdf import PdfToolkit, build_pdf_tools, cyrillic
from coscribe.tools.office.pdf.verified import PdfWrite


def _stage(tmp_path: Path, text: str, monkeypatch: pytest.MonkeyPatch) -> PdfReader:
    class Prepared(Exception):
        pass

    stage = tmp_path / "stage.pdf"

    def capture(write: PdfWrite, files: object) -> None:
        write.prepare({}, stage)
        raise Prepared

    monkeypatch.setattr(PdfWrite, "commit", capture)
    write = next(
        tool for tool in build_pdf_tools(PdfToolkit(tmp_path)) if tool.__name__ == "WritePdf"
    )
    with pytest.raises(Prepared):
        write(path="output.pdf", content=text)
    return PdfReader(BytesIO(stage.read_bytes()))


def test_regular_bold_and_italic_cyrillic_are_present_with_their_own_faces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    try:
        for bold, italic in ((False, False), (True, False), (False, True), (True, True)):
            cyrillic.cyrillic_runs("Мария", bold=bold, italic=italic)
    except ValueError:
        pytest.skip("No installed, embeddable Cyrillic font family with all four styles")
    reader = _stage(
        tmp_path,
        "# Сводка\n\n## Счёт\n\n### Схема\n\n"
        "Recipient: Мария Иванова\n\n**ИТОГ** / *Срок* / Order 42",
        monkeypatch,
    )
    faces = {}

    def record(text, cm, tm, font, size):
        if text.strip():
            faces[text.strip()] = str(font["/BaseFont"])

    reader.pages[0].extract_text(visitor_text=record)
    assert faces["Сводка"] == faces["Счёт"] == faces["ИТОГ"]
    assert faces["Мария"] == faces["Иванова"]
    assert len({faces[word] for word in ("Мария", "Сводка", "Срок", "Схема")}) == 4
    assert faces["Recipient:"] == "/Helvetica"
    for ref in reader.pages[0]["/Resources"]["/Font"].values():
        font = ref.get_object()
        if str(font["/BaseFont"]) in {faces[w] for w in ("Мария", "Сводка", "Срок", "Схема")}:
            assert "/FontFile2" in font["/FontDescriptor"] and "/ToUnicode" in font


def test_no_font_refuses_before_replacing_existing_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cyrillic, "_FACES", ())
    target = tmp_path / "output.pdf"
    target.write_bytes(b"existing output")
    with pytest.raises(ValueError, match="No installed PDF font"):
        _stage(tmp_path, "Send to Мария", monkeypatch)
    assert target.read_bytes() == b"existing output" and not (tmp_path / "stage.pdf").exists()


@pytest.mark.parametrize("bits", [0x0002, 0x0004, 0x0108, 0x0208])
def test_font_with_restricted_embedding_or_subsetting_is_not_used(
    bits: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import reportlab.pdfbase.ttfonts as ttfonts

    path = tmp_path / "probe.ttf"
    path.touch()
    candidate = Mock()
    candidate.face.get_table.return_value = bytes(8) + bits.to_bytes(2, "big")
    monkeypatch.setattr(ttfonts, "TTFont", lambda *args: candidate)
    assert cyrillic._load(path, "probe") is None


def test_ascii_and_chinese_keep_the_existing_paths_without_cyrillic_fonts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cyrillic, "_FACES", ())
    english = _stage(tmp_path, "Invoice **total** 42", monkeypatch)
    normal = english.pages[0]["/Resources"]["/Font"]
    assert {str(f.get_object()["/BaseFont"]) for f in normal.values()} == {
        "/Helvetica",
        "/Helvetica-Bold",
    }
    chinese = _stage(tmp_path, "发票金额 42", monkeypatch)
    assert "发票金额" in chinese.pages[0].extract_text()
