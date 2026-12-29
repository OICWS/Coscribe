# Modified by Coscribe from anthropics/skills@719bc4d7 (Apache-2.0).
# PDFium can draw the saved answers without a separate Poppler installation.

import os
import sys
from contextlib import closing

import pypdfium2 as pdfium




def convert(pdf_path, output_dir, max_dim=1000):
    with pdfium.PdfDocument(pdf_path) as pdf:
        pdf.init_forms(config=pdfium.raw.FPDF_FORMFILLINFO(version=2, xfa_disabled=True))
        for i in range(len(pdf)):
            with closing(pdf[i]) as page:
                scale = min(200 / 72, max_dim / max(page.get_size()))
                with closing(page.render(scale=scale, draw_annots=True)) as bitmap:
                    image = bitmap.to_pil()
                    image_path = os.path.join(output_dir, f"page_{i+1}.png")
                    image.save(image_path)
                    print(f"Saved page {i+1} as {image_path} (size: {image.size})")

        print(f"Converted {len(pdf)} pages to PNG images")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: convert_pdf_to_images.py [input pdf] [output directory]")
        sys.exit(1)
    pdf_path = sys.argv[1]
    output_directory = sys.argv[2]
    convert(pdf_path, output_directory)
