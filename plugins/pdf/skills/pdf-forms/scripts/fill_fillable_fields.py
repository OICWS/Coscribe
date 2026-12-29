# Modified by Coscribe from anthropics/skills@719bc4d7 (Apache-2.0).
# A field shares its value across pages but each widget needs its own appearance.
# Unsupported text must not be saved as question marks.
# pypdf will overwrite a read-only field unless we refuse it first.
# One list box can mix string options with export/display pairs.

import json
import sys

from pypdf import PdfReader, PdfWriter

from extract_form_field_info import get_field_info
from form_checks import check_input_pdf, check_text_appearance, has_usage_rights




def fill_pdf_fields(input_pdf_path: str, fields_json_path: str, output_pdf_path: str):
    with open(fields_json_path, encoding="utf-8") as f:
        fields = json.load(f)
    reader = PdfReader(input_pdf_path)
    check_input_pdf(reader)

    has_error = False
    field_info = get_field_info(reader)
    locations = {(f["field_id"], f["page"]): f for f in field_info}
    values = {}
    for field in fields:
        field_id = field["field_id"]
        existing_field = locations.get((field_id, field["page"]))
        if not existing_field:
            has_error = True
            print(f"ERROR: No field `{field_id}` on page {field['page']}")
        elif "value" in field:
            if existing_field.get("read_only"):
                sys.exit(f"ERROR: Field `{field_id}` is read-only. No PDF written.")
            if existing_field["type"] in ("text", "choice"):
                check_text_appearance(field["value"], f"field `{field_id}`")
            if field_id in values and values[field_id] != field["value"]:
                sys.exit(f"ERROR: Conflicting values for shared field `{field_id}`")
            err = validation_error_for_field_value(existing_field, field["value"])
            if err:
                print(err)
                has_error = True
            values[field_id] = field["value"]
    if has_error:
        sys.exit(1)
    if not values:
        sys.exit("ERROR: No field values supplied. No PDF written.")

    fields_by_page = {}
    for field_id, page in locations:
        if field_id in values:
            fields_by_page.setdefault(page, {})[field_id] = values[field_id]
    writer = PdfWriter(reader, incremental=has_usage_rights(reader))
    for page, field_values in fields_by_page.items():
        writer.update_page_form_field_values(writer.pages[page - 1], field_values, auto_regenerate=False)

    writer.set_need_appearances_writer(True)
    
    with open(output_pdf_path, "wb") as f:
        writer.write(f)


def validation_error_for_field_value(field_info, field_value):
    field_type = field_info["type"]
    field_id = field_info["field_id"]
    if field_type == "checkbox":
        checked_val = field_info["checked_value"]
        unchecked_val = field_info["unchecked_value"]
        if field_value != checked_val and field_value != unchecked_val:
            return f'ERROR: Invalid value "{field_value}" for checkbox field "{field_id}". The checked value is "{checked_val}" and the unchecked value is "{unchecked_val}"'
    elif field_type == "radio_group":
        option_values = [opt["value"] for opt in field_info["radio_options"]]
        if field_value not in option_values:
            return f'ERROR: Invalid value "{field_value}" for radio group field "{field_id}". Valid values are: {option_values}' 
    elif field_type == "choice":
        choice_values = [opt["value"] for opt in field_info["choice_options"]]
        if field_value not in choice_values:
            return f'ERROR: Invalid value "{field_value}" for choice field "{field_id}". Valid values are: {choice_values}'
    return None


def monkeypatch_pydpf_method():
    from pypdf.generic import DictionaryObject
    from pypdf.constants import FieldDictionaryAttributes

    original_get_inherited = DictionaryObject.get_inherited

    def patched_get_inherited(self, key: str, default = None):
        result = original_get_inherited(self, key, default)
        if key == FieldDictionaryAttributes.Opt:
            if isinstance(result, list):
                result = [v[0] if isinstance(v, list) and len(v) == 2 else v for v in result]
        return result

    DictionaryObject.get_inherited = patched_get_inherited


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: fill_fillable_fields.py [input pdf] [field_values.json] [output pdf]")
        sys.exit(1)
    monkeypatch_pydpf_method()
    input_pdf = sys.argv[1]
    fields_json = sys.argv[2]
    output_pdf = sys.argv[3]
    fill_pdf_fields(input_pdf, fields_json, output_pdf)
