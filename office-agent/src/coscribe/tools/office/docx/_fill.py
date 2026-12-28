"""Pass the app's open document, placeholder styles and protection to the form engine."""

from typing import Any

from coscribe_docx.filling import Form as WordForm
from coscribe_docx.package import W


class Form(WordForm):
    def __init__(self, document: Any) -> None:
        prompts = {style.style_id for style in document.styles if style.name == "Placeholder Text"}
        protection = document.settings.element.find(W + "documentProtection")
        mode = (
            protection.get(W + "edit", "none")
            if protection is not None and protection.get(W + "enforcement") in ("1", "true", "on")
            else "none"
        )
        super().__init__(document.element, prompts, mode)
