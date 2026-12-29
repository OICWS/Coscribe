# Modified by Coscribe from anthropics/skills@719bc4d7 (Apache-2.0).
# PDFium needs a saved normal appearance to display a FreeText annotation.
# Unsupported text must not be saved as question marks.
# Preview coordinates include page rotation, but annotation rectangles do not.

import json
import sys

from pypdf import PdfReader, PdfWriter
from pypdf.annotations import FreeText
from pypdf.generic import DictionaryObject, NameObject, RectangleObject
from pypdf.generic._appearance_stream import BaseStreamConfig, TextStreamAppearance
from pypdf.generic._color import Color
from pypdf.generic._font import Font

from form_checks import check_input_pdf, check_text_appearance, has_usage_rights




def transform_from_image_coords(bbox, image_width, image_height, pdf_width, pdf_height):
    x_scale = pdf_width / image_width
    y_scale = pdf_height / image_height

    left = bbox[0] * x_scale
    right = bbox[2] * x_scale

    top = pdf_height - (bbox[1] * y_scale)
    bottom = pdf_height - (bbox[3] * y_scale)

    return left, bottom, right, top


def transform_from_pdf_coords(bbox, pdf_height):
    left = bbox[0]
    right = bbox[2]

    pypdf_top = pdf_height - bbox[1]      
    pypdf_bottom = pdf_height - bbox[3]   

    return left, pypdf_bottom, right, pypdf_top


def page_rect(box, width, height, rotation, origin):
    # Undo each clockwise quarter-turn without moving existing page content or links.
    left, bottom, right, top = box
    for _ in range(rotation // 90):
        left, bottom, right, top = height - top, left, height - bottom, right
        width, height = height, width
    x, y = origin
    return left + x, bottom + y, right + x, top + y


def fill_pdf_form(input_pdf_path, fields_json_path, output_pdf_path):
    
    with open(fields_json_path, encoding="utf-8") as f:
        fields_data = json.load(f)
    
    reader = PdfReader(input_pdf_path)
    check_input_pdf(reader)
    if has_usage_rights(reader):
        writer = PdfWriter(reader, incremental=True)
    else:
        writer = PdfWriter()
        writer.append(reader)
    
    pages = dict(enumerate(reader.pages, start=1))
    
    annotations = []
    for field in fields_data["form_fields"]:
        page_num = field["page_number"]

        page_info = next(p for p in fields_data["pages"] if p["page_number"] == page_num)
        page = pages[page_num]
        # PDFium previews start at the crop box. pdfplumber coordinates include the offset.
        pdf_coords = "pdf_width" in page_info
        frame = page.mediabox if pdf_coords else page.cropbox
        origin = (0, 0) if pdf_coords else frame.lower_left
        pdf_width, pdf_height = frame.width, frame.height
        rotation = page.rotation % 360
        if rotation in (90, 270):
            pdf_width, pdf_height = pdf_height, pdf_width

        if pdf_coords:
            transformed_entry_box = transform_from_pdf_coords(
                field["entry_bounding_box"],
                float(pdf_height)
            )
        else:
            image_width = page_info["image_width"]
            image_height = page_info["image_height"]
            transformed_entry_box = transform_from_image_coords(
                field["entry_bounding_box"],
                image_width, image_height,
                float(pdf_width), float(pdf_height)
            )
        
        if "entry_text" not in field or "text" not in field["entry_text"]:
            continue
        entry_text = field["entry_text"]
        text = entry_text["text"]
        if not text:
            continue
        check_text_appearance(text, f"the entry on page {page_num}")
        
        font_name = entry_text.get("font", "Arial")
        font_size = str(entry_text.get("font_size", 14)) + "pt"
        font_color = entry_text.get("font_color", "000000")

        annotation = FreeText(
            text=text,
            rect=page_rect(transformed_entry_box, pdf_width, pdf_height, rotation, origin),
            font=font_name,
            font_size=font_size,
            font_color=font_color,
            border_color=None,
            background_color=None,
        )
        annotations.append(annotation)
        saved = writer.add_annotation(page_number=page_num - 1, annotation=annotation)
        left, bottom, right, top = transformed_entry_box
        try:
            font = Font.from_core_font_name(font_name)
        except KeyError:
            # Arial and other system fonts aren't part of the PDF core fonts.
            font = Font.from_core_font_name()
        appearance = TextStreamAppearance(
            layout=BaseStreamConfig(
                rectangle=RectangleObject((0, 0, right - left, top - bottom)),
                border_width=0,
                rotation=rotation,
            ),
            text=text,
            font=font,
            font_resource=font.as_font_resource(),
            font_size=float(entry_text.get("font_size", 14)),
            font_color=Color.from_normalized_values(
                [c / 255 for c in bytes.fromhex(font_color.lstrip("#"))]
            ),
            is_multiline="\n" in text,
        )
        saved[NameObject("/AP")] = DictionaryObject({
            NameObject("/N"): writer._add_object(appearance)
        })
        
    with open(output_pdf_path, "wb") as output:
        writer.write(output)
    
    print(f"Successfully filled PDF form and saved to {output_pdf_path}")
    print(f"Added {len(annotations)} text annotations")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: fill_pdf_form_with_annotations.py [input pdf] [fields.json] [output pdf]")
        sys.exit(1)
    input_pdf = sys.argv[1]
    fields_json = sys.argv[2]
    output_pdf = sys.argv[3]
    
    fill_pdf_form(input_pdf, fields_json, output_pdf)
