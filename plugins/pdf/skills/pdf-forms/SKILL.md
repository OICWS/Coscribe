---
name: pdf-forms
description: Fill in a PDF form using its interactive fields or placing answers in blank spaces.
license: Apache-2.0 (see LICENSE.txt)
---

Follow [FORMS.md](FORMS.md) from this directory. Use only answers the user
has provided or confirmed. Keep the original and write to a new file.
Keep temporary files with the user's work, outside the installed plugin.

Use a Python environment with the packages in [requirements.txt](requirements.txt).
For other PDF work, use the host's own tools.

Leave fields marked `read_only` unchanged. Give one answer for a field
that appears on several pages. Its value applies to every copy.

If a script refuses a change, explain the reason and stop. Do not bypass
protection or substitute different text. Before returning a filled copy,
render it with `scripts/convert_pdf_to_images.py` and check the answers in place.
