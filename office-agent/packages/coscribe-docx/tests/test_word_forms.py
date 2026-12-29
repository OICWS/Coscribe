"""Word uses a control or a legacy field to keep an answer, sometimes in two places."""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_docx import (
    EditRefused,
    FormAnswer,
    StaleRevision,
    editing,
    fill_copy,
    fill_form,
    filling,
    inspect_form,
    inspect_form_file,
)
from coscribe_docx.package import W14, W15, W15_NS, Package, W
from test_word_inspection import _p, _word

_BOX = (
    '<w14:checkbox><w14:checked w14:val="0"/>'
    '<w14:checkedState w14:val="2611" w14:font="Segoe UI Symbol"/></w14:checkbox>'
)
_LIST = (
    '<w:dropDownList><w:listItem w:displayText="Blue" w:value="B"/>'
    '<w:listItem w:displayText="Red" w:value="R"/></w:dropDownList>'
)
_LOCK = '<w:lock w:val="contentLocked"/>'
_ON = FormAnswer("Consent", False, True)
_DAY = '<w:date><w:dateFormat w:val="yyyy-MM-dd"/></w:date>'
_ENTRY = '<w:ddList><w:listEntry w:val="One"/><w:listEntry w:val="Two"/></w:ddList>'


def _control(name: str, properties: str = "<w:text/>", value: str = "Draft") -> str:
    return (
        f'<w:sdt><w:sdtPr><w:alias w:val="{name}"/>{properties}</w:sdtPr>'
        '<w:sdtContent><w:r w:rsidR="11112222"><w:rPr><w:b/></w:rPr>'
        f'<w:t xml:space="preserve">{value}</w:t></w:r></w:sdtContent></w:sdt>'
    )


def _legacy(name: str, code: str, spec: str, value: str | None = None) -> str:
    saved = (
        ""
        if value is None
        else (
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            f"<w:r><w:rPr><w:i/></w:rPr><w:t>{value}</w:t></w:r>"
        )
    )
    return (
        '<w:r><w:fldChar w:fldCharType="begin"><w:ffData>'
        f'<w:name w:val="{name}"/>{spec}</w:ffData></w:fldChar></w:r>'
        f'<w:r><w:instrText xml:space="preserve"> {code} </w:instrText></w:r>{saved}'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )


def _form(contents: str, **options: str) -> bytes:
    return _word(
        f"<w:p><w:r><w:t>Before</w:t></w:r>{contents}<w:r><w:t>After</w:t></w:r></w:p>"
        + _p("Last"),
        **options,
    )


def _fill(data: bytes, *operations: FormAnswer) -> bytes:
    return fill_form(data, sha256(data).hexdigest(), operations).data


def _styled_form() -> bytes:
    look = '<w15:color w:val="336699"/><w15:appearance w15:val="tags"/>'
    name = _control("Name", look + "<w:text/>")
    box = _control("Consent", look + _BOX, "☐")
    return _word(f'<w:p xmlns:w15="{W15_NS}" mc:Ignorable="w15">{name}{box}</w:p>')


def test_color_and_appearance_survive_filling_text_and_checking_a_box(tmp_path: Path) -> None:
    data = _styled_form()
    source, output = tmp_path / "styled.docx", tmp_path / "filled.docx"
    source.write_bytes(data)
    page = inspect_form_file(source)
    assert [(v.value, v.reason) for v in page.fields] == [("Draft", None), (False, None)]
    fill_copy(source, output, page.revision, [FormAnswer("Name", "Draft", "Ada"), _ON])
    assert sha256(source.read_bytes()).hexdigest() == page.revision
    assert [v.value for v in inspect_form_file(output).fields] == ["Ada", True]
    props = Package(output.read_bytes()).document.findall(f".//{W}sdtPr")
    assert len(props) == 2
    for element in props:
        assert element.find(W15 + "color").get(W + "val") == "336699"
        assert element.find(W15 + "appearance").get(W15 + "val") == "tags"


def test_changing_a_check_box_color_is_still_collateral(monkeypatch: pytest.MonkeyPatch) -> None:
    tick = filling._tick

    def recolor(field: Any, on: bool) -> None:
        tick(field, on)
        next(field.element.iter(W15 + "color")).set(W + "val", "FF0000")

    monkeypatch.setattr(filling, "_tick", recolor)
    with pytest.raises(EditRefused, match="Collateral"):
        _fill(_styled_form(), _ON)


def test_body_table_and_legacy_answers_are_read_back_from_a_new_copy(tmp_path: Path) -> None:
    prompt = _control("Name", '<w:showingPlcHdr/><w:text w:multiLine="1"/>', "Click here")
    table = (
        "<w:tbl><w:tblPr/><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:tc><w:p>"
        + _control("Ink", _LIST, "Blue")
        + "</w:p></w:tc></w:tr></w:tbl>"
    )
    block = (
        _control("Date", _DAY, "2025-12-31")
        .replace("<w:sdtContent>", "<w:sdtContent><w:p>")
        .replace("</w:sdtContent>", "</w:p></w:sdtContent>")
    )
    old = (
        _legacy("ID", "FORMTEXT", "<w:textInput/>", " 001 ")
        + _legacy("Receipt", "FORMCHECKBOX", "<w:checkBox><w:sizeAuto/></w:checkBox>")
        + _legacy("Rank", "FORMDROPDOWN", _ENTRY, "One")
    )
    source, output = tmp_path / "form.docx", tmp_path / "answers.docx"
    data = _word(
        f"<w:p>{prompt}{_control('Consent', _BOX, '☐')}</w:p>{table}{block}<w:p>{old}</w:p>",
        main="custom.xml",
    )
    source.write_bytes(data)
    first = inspect_form_file(source, limit=2)
    assert first == inspect_form(data, limit=2)
    assert first.next_offset == 2 and first.revision == sha256(data).hexdigest()
    assert first.fields[0].prompt and first.fields[1].value is False
    more = inspect_form_file(source, offset=2)
    assert more.next_offset is None and more.revision == first.revision
    assert more.fields[0].location == "table 1, row 1, column 1, paragraph 1"
    assert more.fields[0].choices == ("Blue", "Red")
    assert more.fields[2].value == " 001 "
    answers = [
        FormAnswer("Name", "Click here", "李 & Ada\nOK\tA"),
        _ON,
        FormAnswer("Ink", "Blue", "Red"),
        FormAnswer("Date", "2025-12-31", "2026-01-01"),
        FormAnswer("ID", " 001 ", "002"),
        FormAnswer("Receipt", False, True),
        FormAnswer("Rank", "One", "Two"),
    ]
    result = fill_copy(source, output, first.revision, answers)
    assert result == fill_form(data, first.revision, answers)
    assert result.changed_members == ("word/custom.xml",)
    assert result.revision == sha256(output.read_bytes()).hexdigest()
    assert result.receipt["collateral"] == [] and len(result.receipt["requested"]) == 7
    assert "f2 (check box, 'Consent')" in result.receipt["requested"]
    page = inspect_form_file(output)
    assert [f.value for f in page.fields] == [op.new_value for op in answers]
    assert not any(f.prompt for f in page.fields)
    main = Package(result.data).document
    assert next(main.iter(W14 + "checked")).get(W14 + "val") == "1"
    assert "☑" in [t.text for t in main.iter(W + "t")]
    assert next(main.iter(W + "dropDownList")).get(W + "lastValue") == "R"
    assert next(main.iter(W + "date")).get(W + "fullDate") == "2026-01-01T00:00:00Z"
    assert next(main.iter(W + "checked")).get(W + "val") == "1"
    assert next(main.iter(W + "result")).get(W + "val") == "1"
    assert next(main.iter(W + "r")).get(W + "rsidR") == "11112222"
    with pytest.raises(FileExistsError):
        fill_copy(source, output, first.revision, answers)
    assert source.read_bytes() == data and output.read_bytes() == result.data
    with ZipFile(BytesIO(data)) as before, ZipFile(output) as after:
        assert [k for k in before.namelist() if before.read(k) != after.read(k)] == [
            "word/custom.xml"
        ]


@pytest.mark.parametrize(
    ("field", "reason"),
    [
        (_control("Total", _LOCK + "<w:text/>"), "locked"),
        (_control("Total", '<w:lock w:val="sdtLocked"/><w:text/>'), "locked"),
        (_control("Group", _LOCK, "</w:t></w:r>" + _control("Total") + "<w:r><w:t>"), "Group"),
        (_control("Total", '<w:dataBinding w:xpath="/value" w:storeItemID="{1}"/>'), "own data"),
        (_legacy("Total", "FORMTEXT", '<w:enabled w:val="0"/><w:textInput/>'), "switched it off"),
        (
            _legacy("Total", "FORMTEXT", "<w:textInput/>").replace(
                'w:fldCharType="begin"', 'w:fldLock="1" w:fldCharType="begin"'
            ),
            "locked",
        ),
        (
            _legacy("Total", "FORMTEXT", '<w:textInput><w:type w:val="calculated"/></w:textInput>'),
            "works out",
        ),
        (_legacy("Total", "DATE", "<w:textInput/>"), "instruction"),
        (_control("Total", _LIST.replace("Red", "Blue")), "ambiguous"),
        (_control("Total", _LIST.replace('value="R"', 'value="B"')), "Ambiguous"),
        (
            _control("Total", _LIST.replace("List>", 'List w:lastValue="R">', 1), "Blue"),
            "disagrees",
        ),
        (_control("Total", _BOX, "☑"), "disagrees"),
        (_control("Total", _BOX, "☐ keep this note"), "disagrees"),
        (_control("Total", _BOX.replace('val="0"', 'val="maybe"'), "☐"), "Invalid"),
        (_control("Total", _BOX.replace("2611", "0000"), "☐"), "symbol"),
        (_control("Total", _BOX.replace("2611", "0020"), "☐"), "symbol"),
        (_control("Total", _BOX.replace("2611", "2610"), "☐"), "same symbol"),
        (_control("Total", _BOX.replace("Segoe UI Symbol", "Wingdings"), "☐"), "symbol"),
        (
            _control("Total", _BOX.replace("<w14:checked ", "<w14:checked/><w14:checked "), "☐"),
            "Ambiguous",
        ),
        (_control("Total", "<w14:otherControl/>"), "Unsupported"),
        (_control("Total", '<w14:color w:val="000000"/><w:text/>'), "Unsupported"),
        (
            _control("Total", f'<w15:other xmlns:w15="{W15_NS}" mc:Ignorable="w15"/><w:text/>'),
            "Unsupported",
        ),
        (_control("Total", _DAY.replace("yyyy-MM-dd", "yyyy-MM-dd hh:mm")), "date format"),
        (_control("Total", _DAY.replace("yyyy-MM-dd", "MMMM d, yyyy")), "language"),
        (
            _control(
                "Total",
                _DAY.replace("<w:date>", '<w:date w:fullDate="2026-01-02T00:00:00Z">'),
                "2026-01-01",
            ),
            "disagrees",
        ),
        (_legacy("Total", "FORMDROPDOWN", _ENTRY, "Two"), "disagrees"),
        (
            _legacy(
                "Total",
                "FORMDROPDOWN",
                _ENTRY.replace("<w:ddList>", '<w:ddList><w:result w:val="2"/>'),
            ),
            "index",
        ),
        (_control("Total", "<w:text/>", 'a</w:t><w:br w:type="page"/><w:t>b'), "formatting"),
        (_control("Total", "<w:showingPlcHdr/><w:text/>", "x</w:t><w:drawing/><w:t>y"), "objects"),
        (_control("Total", "<w:temporary/><w:text/>"), "temporary"),
        (_control("Total", "<w:text/>", "a</w:t></w:r><w:r><w:t>b"), "several runs"),
    ],
)
def test_one_unwritable_answer_refuses_the_batch_by_name(
    tmp_path: Path, field: str, reason: str
) -> None:
    data = _form(_control("Consent", _BOX, "☐") + field)
    source = tmp_path / "form.docx"
    source.write_bytes(data)
    page = inspect_form(data)
    denied = page.fields[1]
    assert denied.name == "Total" and reason in str(denied.reason)
    with pytest.raises(EditRefused, match=f"Total.*{reason}"):
        fill_copy(
            source,
            tmp_path / "bad.docx",
            page.revision,
            [_ON, FormAnswer("Total", str(denied.value), "5")],
        )
    assert list(tmp_path.iterdir()) == [source] and source.read_bytes() == data


def test_symbol_font_round_trip_checks_the_private_character_and_font() -> None:
    box = _BOX.replace("2611", "00FE").replace("Segoe UI Symbol", "Wingdings")
    data = _form(_control("Consent", box, "☐"))
    checked = _fill(data, _ON)
    sign = next(Package(checked).document.iter(W + "sym"))
    assert dict(sign.attrib) == {W + "font": "Wingdings", W + "char": "F0FE"}
    assert inspect_form(checked).fields[0].value is True
    unchecked = _fill(checked, FormAnswer("Consent", True, False))
    assert inspect_form(unchecked).fields[0].value is False
    assert next(Package(unchecked).document.iter(W + "sym"), None) is None


def test_the_same_symbol_slot_cannot_distinguish_states_by_font_name_case() -> None:
    box = (
        '<w14:checkbox><w14:checked w14:val="0"/>'
        '<w14:checkedState w14:font="wingdings" w14:val="00FE"/>'
        '<w14:uncheckedState w14:font="Wingdings" w14:val="F0FE"/></w14:checkbox>'
    )
    data = _form(
        _control("Consent", box, "!").replace(
            '<w:t xml:space="preserve">!</w:t>', '<w:sym w:font="Wingdings" w:char="F0FE"/>'
        )
    )
    assert "same symbol" in str(inspect_form(data).fields[0].reason)
    with pytest.raises(EditRefused, match="Consent.*same symbol"):
        _fill(data, _ON)


def test_malformed_legacy_index_does_not_hide_the_other_fields() -> None:
    invalid = _ENTRY.replace("<w:ddList>", '<w:ddList><w:result w:val="bad"/>')
    data = _form(_legacy("Total", "FORMDROPDOWN", invalid) + _control("Name"))
    first, second = inspect_form(data).fields
    assert first.name == "Total" and "index" in str(first.reason)
    assert second.value == "Draft" and second.place == "f2"
    with pytest.raises(EditRefused, match="original Word file"):
        _fill(data, FormAnswer("Name", "Draft", "New"))


def test_never_relax_document_protection_or_original_schema_checks() -> None:
    data = _form(
        _control("Consent", _BOX, "☐"),
        settings='<w:documentProtection w:edit="forms" w:enforcement="1"/>',
    )
    assert "protected" in str(inspect_form(data).reason)
    with pytest.raises(EditRefused, match="Consent.*protected"):
        _fill(data, _ON)
    invalid = _word(
        '<w:p><w:pPr><w:pBdr><w:top w:val="single" w:color="FF000000"/>'
        "</w:pBdr></w:pPr>" + _control("Consent", _BOX, "☐") + "</w:p>"
    )
    with pytest.raises(EditRefused, match="original Word file.*format error"):
        _fill(invalid, _ON)


def test_names_are_exact_and_can_be_disambiguated_by_inspected_place() -> None:
    data = _form(_control("Name") + _control("Name") + _control(""))
    with pytest.raises(EditRefused, match="ambiguous"):
        _fill(data, FormAnswer("Name", "Draft", "Rose"))
    with pytest.raises(EditRefused, match="unnamed"):
        _fill(data, FormAnswer("", "Draft", "Rose"))
    with pytest.raises(EditRefused, match="Unknown"):
        _fill(data, FormAnswer("Name", "Draft", "Rose", "f99"))
    with pytest.raises(StaleRevision, match="name mismatch"):
        _fill(data, FormAnswer("Other", "Draft", "Rose", "f2"))
    answer = FormAnswer("Name", "Draft", "Rose", "f2")
    with pytest.raises(EditRefused, match="Duplicate"):
        _fill(data, answer, answer)
    result = _fill(data, answer, FormAnswer("", "Draft", "Tom", "f3"))
    assert [item.value for item in inspect_form(result).fields] == ["Draft", "Rose", "Tom"]


def test_original_values_are_exact_even_for_a_checkbox_or_prompt(tmp_path: Path) -> None:
    source = tmp_path / "form.docx"
    data = _form(_control("Consent", _BOX, "☐") + _control("Prompt", "<w:showingPlcHdr/>", " X "))
    source.write_bytes(data)
    page = inspect_form_file(source)
    assert page.fields[1].prompt and page.fields[1].value == " X "
    for op in (FormAnswer("Consent", True, False), FormAnswer("Prompt", "X", "Tom")):
        with pytest.raises(StaleRevision, match="Old value"):
            _fill(data, op)
    with pytest.raises(EditRefused, match="No change"):
        _fill(data, FormAnswer("Consent", False, False))
    with pytest.raises(EditRefused, match="true or false"):
        _fill(data, FormAnswer("Consent", False, "true"))
    with pytest.raises(EditRefused, match="typed|boolean"):
        _fill(data, FormAnswer("Consent", False, 1))  # type: ignore[arg-type]
    updated = _form(_control("Consent", _BOX, "☐") + _control("Prompt"))
    source.write_bytes(updated)
    with pytest.raises(StaleRevision, match="file changed"):
        fill_copy(source, tmp_path / "refused.docx", page.revision, [_ON])
    assert source.read_bytes() == updated and not (tmp_path / "refused.docx").exists()


def test_a_paragraph_tab_stop_is_not_a_tab_in_the_answer() -> None:
    tabs = '<w:pPr><w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs></w:pPr>'
    control = _control("Applicant", value="Lee</w:t><w:tab/><w:t>A")
    block = control.replace("<w:sdtContent>", f"<w:sdtContent><w:p>{tabs}").replace(
        "</w:sdtContent>", "</w:p></w:sdtContent>"
    )
    data = _word(_p("Before") + block + _p("After"))
    assert inspect_form(data).fields[0].value == "Lee\tA"
    result = _fill(data, FormAnswer("Applicant", "Lee\tA", "Ada\tB"))
    assert inspect_form(result).fields[0].value == "Ada\tB"
    stop = Package(result).document.find(f".//{W}tabs/{W}tab")
    assert stop is not None and stop.get(W + "pos") == "720"


def test_form_reads_and_batches_are_bounded() -> None:
    data = _word("".join(f"<w:p>{_control(str(i))}</w:p>" for i in range(101)))
    page = inspect_form(data)
    assert len(page.fields) == page.next_offset == 100
    assert inspect_form(data, offset=100).fields[0].place == "f101"
    for opts in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
        with pytest.raises(EditRefused):
            inspect_form(data, **opts)
    for batch in ([], [_ON] * 101, [FormAnswer("0", "Draft", "0" * 32_001)]):
        with pytest.raises(EditRefused, match="Supply"):
            _fill(data, *batch)
    data = _form(_control("A", value="x" * 31_999) + _control("B", value="y" * 32_001))
    page = inspect_form(data, limit=1)
    assert page.next_offset == 1 and page.fields[0].value == "x" * 31_999
    second = inspect_form(data, offset=1).fields[0]
    assert second.value is None and "partial" in str(second.reason)


@pytest.mark.parametrize(
    "fault", ["sibling", "state", "symbol", "font", "lock", "other part", "label"]
)
def test_a_change_even_in_the_same_paragraph_stops_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    data = _form(_control("Consent", _BOX, "☐") + _control("Total", _LOCK + "<w:text/>", "400"))
    source = tmp_path / "form.docx"
    target = tmp_path / "out.docx"
    source.write_bytes(data)
    tick = filling._tick
    write = editing._write

    def corrupt(field: Any, on: bool) -> None:
        tick(field, on)
        paragraph = field.element.getparent()
        if fault == "sibling":
            paragraph.find(f"{W}r/{W}t").text = "Unrequested"
        elif fault == "state":
            next(field.element.iter(W14 + "checked")).set(W14 + "val", "0")
        elif fault == "symbol":
            next(field.element.iter(W + "t")).text = "☐"
        elif fault == "font":
            next(field.element.iter(W + "rFonts")).set(W + "ascii", "Arial")
        elif fault == "lock":
            next(paragraph.iter(W + "lock")).set(W + "val", "unlocked")
        elif fault == "label":
            next(field.element.iter(W + "alias")).set(W + "val", "Other")

    def extras(blob: bytes, main: str, body: bytes) -> bytes:
        out = BytesIO(write(blob, main, body))
        with ZipFile(out, "a") as package:
            package.writestr("customXml/extra.xml", b"<extra/>")
        return out.getvalue()

    monkeypatch.setattr(filling, "_tick", corrupt)
    if fault == "other part":
        monkeypatch.setattr(editing, "_write", extras)
    with pytest.raises(EditRefused, match="Collateral|Unexpected saved|Cannot verify"):
        fill_copy(source, target, sha256(data).hexdigest(), [_ON])
    assert not target.exists() and source.read_bytes() == data


@pytest.mark.parametrize(
    ("spec", "code", "old", "new", "value"),
    [
        ("<w:textInput/>", "FORMTEXT", None, "Ada", "Ada"),
        ('<w:textInput><w:format w:val="UPPERCASE"/></w:textInput>', "FORMTEXT", "x", "Ada", "ADA"),
        (
            '<w:textInput><w:type w:val="number"/><w:format w:val="#,##0.00"/></w:textInput>',
            "FORMTEXT",
            None,
            "2388",
            "2,388.00",
        ),
        (_ENTRY, "FORMDROPDOWN", None, "Two", "Two"),
    ],
)
def test_legacy_format_and_a_missing_result_are_handled(
    spec: str, code: str, old: str | None, new: str, value: str
) -> None:
    data = _form(_legacy("Answer", code, spec, old))
    expected = "One" if code == "FORMDROPDOWN" else (old or "")
    result = _fill(data, FormAnswer("Answer", expected, new))
    assert inspect_form(result).fields[0].value == value


def _arrival(picture: str) -> bytes:
    spec = f'<w:textInput><w:type w:val="date"/><w:format w:val="{picture}"/></w:textInput>'
    return _form(_legacy("Arrival", "FORMTEXT", spec))


@pytest.mark.parametrize("picture", ["yyyy", "MM-dd", "yy-MM-dd", "yyyyMd", "yyyy-d-d"])
def test_the_only_stored_date_must_identify_the_whole_day(picture: str) -> None:
    data = _arrival(picture)
    assert "date" in str(inspect_form(data).fields[0].reason)
    with pytest.raises(EditRefused, match="Arrival.*date"):
        _fill(data, FormAnswer("Arrival", "", "2027-11-03"))


@pytest.mark.parametrize(
    ("picture", "shown"),
    [("yyyyMMdd", "20271103"), ("d/M/yyyy", "3/11/2027"), ("yyyy年M月d日", "2027年11月3日")],
)
def test_legacy_date_preserves_the_exact_day(picture: str, shown: str) -> None:
    data = _arrival(picture)
    result = _fill(data, FormAnswer("Arrival", "", "2027-11-03"))
    assert inspect_form(result).fields[0].value == shown


def test_a_legacy_date_formatter_cannot_change_the_month(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(filling, "_formatted", lambda *_: "2027-12-03")
    with pytest.raises(EditRefused, match="Arrival.*date"):
        _fill(_arrival("yyyy-MM-dd"), FormAnswer("Arrival", "", "2027-11-03"))


def test_moving_an_answer_to_a_different_run_is_not_a_valid_fill(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty = "<w:r><w:rPr><w:b/></w:rPr></w:r>"
    field = _legacy("Name", "FORMTEXT", "<w:textInput/>", "Lee").replace(
        '<w:r><w:fldChar w:fldCharType="end"', empty + '<w:r><w:fldChar w:fldCharType="end"'
    )
    data = _form(field)
    change = FormAnswer("Name", "Lee", "Alex")
    assert inspect_form(_fill(data, change)).fields[0].value == "Alex"
    write = filling._set_result

    def moved(begin: Any, words: str) -> None:
        write(begin, words)
        paragraph = next(begin.iterancestors(W + "p"))
        result = next(t for t in paragraph.iter(W + "t") if t.text == "Alex")
        result.getparent().getnext().append(result)

    monkeypatch.setattr(filling, "_set_result", moved)
    with pytest.raises(EditRefused, match="Collateral"):
        _fill(data, change)


def test_mismatched_stored_list_value_and_date_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _form(_control("Ink", _LIST, "Blue") + _control("Due", _DAY, "2026-01-01"))
    choose = filling.Form._choose
    day = filling.Form._date

    def wrong_choice(self: Any, field: Any, words: str, stored: str) -> None:
        choose(self, field, words, "B")

    def wrong_date(self: Any, field: Any, words: str, value: Any) -> None:
        day(self, field, words, value.replace(year=2000))

    monkeypatch.setattr(filling.Form, "_choose", wrong_choice)
    monkeypatch.setattr(filling.Form, "_date", wrong_date)
    for op in (FormAnswer("Ink", "Blue", "Red"), FormAnswer("Due", "2026-01-01", "2026-01-02")):
        with pytest.raises(EditRefused, match="Unexpected saved"):
            _fill(data, op)


def _amount(picture: str) -> bytes:
    fmt = f'<w:format w:val="{picture}"/>' if picture else ""
    spec = f'<w:textInput><w:type w:val="number"/>{fmt}</w:textInput>'
    return _form(_control("Consent", _BOX, "☐") + _legacy("Amount", "FORMTEXT", spec))


@pytest.mark.parametrize(
    ("picture", "value"),
    [
        ("", "A12"),
        ("", "1/2"),
        ("#,##0.00", "50%"),
        ("#,##0.00", "1 2"),
        ("#,##0.00", "12.345"),
        ("$#,##0.00", "10$20"),
        ("0.00%", "0.2333%"),
    ],
)
def test_a_legacy_number_must_retain_its_value_and_unit(
    tmp_path: Path, picture: str, value: str
) -> None:
    source = tmp_path / "amount.docx"
    data = _amount(picture)
    source.write_bytes(data)
    with pytest.raises(EditRefused, match="Amount.*number"):
        fill_copy(
            source,
            tmp_path / "bad.docx",
            sha256(data).hexdigest(),
            [_ON, FormAnswer("Amount", "", value)],
        )
    assert source.read_bytes() == data and list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize(
    ("picture", "value", "display"),
    [
        ("", "-12.3", "-12.3"),
        ("0.00%", "50%", "50.00%"),
        ("$#,##0.00", "-$1,234.500", "-$1,234.50"),
        ("#,##0.00;(#,##0.00)", "-12", "(12.00)"),
    ],
)
def test_legacy_numbers_with_exact_formats(picture: str, value: str, display: str) -> None:
    result = _fill(_amount(picture), FormAnswer("Amount", "", value))
    assert inspect_form(result).fields[1].value == display


@pytest.mark.parametrize(
    ("picture", "value", "wrong"),
    [("0.00%", "50%", "51.00%"), ("$0.00", "1", "1.00")],
)
def test_legacy_number_check_catches_an_incorrect_formatter(
    monkeypatch: pytest.MonkeyPatch, picture: str, value: str, wrong: str
) -> None:
    monkeypatch.setattr(filling, "_number", lambda *_: wrong)
    with pytest.raises(EditRefused, match="Amount.*number"):
        _fill(_amount(picture), FormAnswer("Amount", "", value))


def test_legacy_number_must_fit_after_formatting() -> None:
    spec = (
        '<w:textInput><w:type w:val="number"/><w:maxLength w:val="4"/>'
        '<w:format w:val="0.00"/></w:textInput>'
    )
    data = _form(_legacy("Amount", "FORMTEXT", spec))
    with pytest.raises(EditRefused, match="Amount.*length"):
        _fill(data, FormAnswer("Amount", "", "12"))
    saved = _fill(data, FormAnswer("Amount", "", "1"))
    assert inspect_form(saved).fields[0].value == "1.00"
