# Modified by Coscribe from anthropics/skills@719bc4d7 (Apache-2.0).
# A single /Opt string is both the export value and the display text.
# One named field can own unnamed widgets on several pages.
# Read-only flags can be inherited from the parent field.
# Checkboxes can have multiple widgets without being a radio group.

import json
import sys

from pypdf import PdfReader
from pypdf.constants import FieldDictionaryAttributes




def get_full_annotation_field_id(annotation):
    components = []
    while annotation:
        field_name = annotation.get('/T')
        if field_name:
            components.append(field_name)
        annotation = annotation.get('/Parent')
    return ".".join(reversed(components)) if components else None


def make_field_dict(field, field_id):
    field_dict = {"field_id": field_id}
    ft = field.get('/FT')
    if ft == "/Tx":
        field_dict["type"] = "text"
    elif ft == "/Btn":
        field_dict["type"] = "checkbox"  
        states = field.get("/_States_", [])
        if len(states) == 2:
            if "/Off" in states:
                field_dict["checked_value"] = states[0] if states[0] != "/Off" else states[1]
                field_dict["unchecked_value"] = "/Off"
            else:
                print(f"Unexpected state values for checkbox `${field_id}`. Its checked and unchecked values may not be correct; if you're trying to check it, visually verify the results.")
                field_dict["checked_value"] = states[0]
                field_dict["unchecked_value"] = states[1]
    elif ft == "/Ch":
        field_dict["type"] = "choice"
        states = field.get("/_States_", [])
        field_dict["choice_options"] = [
            {"value": state, "text": state} if isinstance(state, str)
            else {"value": state[0], "text": state[1]}
            for state in states
        ]
    else:
        field_dict["type"] = f"unknown ({ft})"
    return field_dict


def get_field_info(reader: PdfReader):
    fields = reader.get_fields()

    field_info_by_id = {}
    possible_radio_names = set()

    for field_id, field in fields.items():
        if field.get("/Kids") and field.get("/FT") not in ("/Tx", "/Ch"):
            if field.get("/FT") == "/Btn":
                possible_radio_names.add(field_id)
            continue
        field_info_by_id[field_id] = make_field_dict(field, field_id)


    radio_fields_by_page = {}
    fields_with_location = []

    for page_index, page in enumerate(reader.pages):
        annotations = page.get('/Annots', [])
        for ann in annotations:
            field_id = get_full_annotation_field_id(ann)
            if field_id in field_info_by_id and ann.get("/Subtype") == "/Widget":
                fields_with_location.append({
                    **field_info_by_id[field_id],
                    "page": page_index + 1,
                    "rect": ann.get("/Rect"),
                })
            elif field_id in possible_radio_names:
                try:
                    on_values = [v for v in ann["/AP"]["/N"] if v != "/Off"]
                except KeyError:
                    continue
                if len(on_values) == 1:
                    rect = ann.get("/Rect")
                    flags = fields[field_id].get_inherited("/Ff", 0)
                    if not flags & FieldDictionaryAttributes.FfBits.Radio:
                        fields_with_location.append({
                            "field_id": field_id,
                            "type": "checkbox",
                            "page": page_index + 1,
                            "rect": rect,
                            "checked_value": on_values[0],
                            "unchecked_value": "/Off",
                        })
                        continue
                    group = (field_id, page_index)
                    if group not in radio_fields_by_page:
                        radio_fields_by_page[group] = {
                            "field_id": field_id,
                            "type": "radio_group",
                            "page": page_index + 1,
                            "radio_options": [],
                        }
                    radio_fields_by_page[group]["radio_options"].append({
                        "value": on_values[0],
                        "rect": rect,
                    })

    for field_id in field_info_by_id.keys() - {f["field_id"] for f in fields_with_location}:
        print(f"Unable to determine location for field id: {field_id}, ignoring")

    def sort_key(f):
        if "radio_options" in f:
            rect = f["radio_options"][0]["rect"] or [0, 0, 0, 0]
        else:
            rect = f.get("rect") or [0, 0, 0, 0]
        adjusted_position = [-rect[1], rect[0]]
        return [f.get("page"), adjusted_position]
    
    sorted_fields = fields_with_location + list(radio_fields_by_page.values())
    for info in sorted_fields:
        flags = fields[info["field_id"]].get_inherited("/Ff", 0)
        if flags & FieldDictionaryAttributes.FfBits.ReadOnly:
            info["read_only"] = True
    sorted_fields.sort(key=sort_key)

    return sorted_fields


def write_field_info(pdf_path: str, json_output_path: str):
    reader = PdfReader(pdf_path)
    field_info = get_field_info(reader)
    with open(json_output_path, "w") as f:
        json.dump(field_info, f, indent=2)
    print(f"Wrote {len(field_info)} fields to {json_output_path}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: extract_form_field_info.py [input pdf] [output json]")
        sys.exit(1)
    write_field_info(sys.argv[1], sys.argv[2])
