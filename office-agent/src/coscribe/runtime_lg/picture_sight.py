"""Whether a chat model reads pictures. A tool may add a picture the model did not ask for; a model
that takes only text refuses the whole request over it, and every later one with it."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ..runtime.models import catalog_provider, model_info
from ..tools.office.pptx import settle_slide_picture

# The mark `coscribe.tools` sets on an image block (`tools/_thumbnail.py`).
UNASKED_PICTURE = "unasked"

_OWN_PROVIDER = {
    "ChatAnthropic": "anthropic",
    "ChatGoogleGenerativeAI": "google",
    "ChatOpenAI": "openai",
}


def _endpoint(model: Any) -> str:
    # Coscribe's custom OpenAI and Azure adapters both set an endpoint.
    return str(
        getattr(model, "openai_api_base", None) or getattr(model, "azure_endpoint", None) or ""
    )


def sees_pictures(model: Any) -> bool:
    """True only where the model catalog or the chat model's library says so."""
    name = str(getattr(model, "model_name", None) or getattr(model, "model", "") or "")
    base_url = _endpoint(model)
    owner = _OWN_PROVIDER.get(type(model).__name__, "")
    provider = "" if base_url else owner
    info = model_info(name.removeprefix("models/"), provider=provider, base_url=base_url)
    if info is not None:
        return "image" in info.inputs
    if base_url and (not owner or catalog_provider(base_url=base_url) != owner):
        # A library may infer its profile just from the model name, even for an unrelated
        # custom endpoint serving a different model with that alias.
        return False
    profile = getattr(model, "profile", None)
    return isinstance(profile, dict) and bool(profile.get("image_inputs"))


def _capability(model: Any) -> tuple[str, str, str]:
    name = str(getattr(model, "model_name", None) or getattr(model, "model", "") or "")
    base = _endpoint(model)
    return type(model).__name__, name, hashlib.sha256(base.encode()).hexdigest()


def _replace_picture_claim(blocks: list[Any], notice: str) -> list[Any]:
    replaced = []
    for block in blocks:
        if isinstance(block, dict) and block.get("type") == "text":
            try:
                data = json.loads(block.get("text", ""))
            except (TypeError, ValueError):
                data = None
            if isinstance(data, dict) and "picture" in data:
                block = {
                    **block, "text": json.dumps({**data, "picture": notice}, ensure_ascii=False)
                }
        replaced.append(block)
    return replaced


def for_this_model(blocks: list[Any], model: Any) -> list[Any]:
    """Forward only supported, revision-matched unsolicited images, without their receipts."""
    if not any(isinstance(b, dict) and UNASKED_PICTURE in b for b in blocks):
        return blocks
    sees = sees_pictures(model)
    kept: list[Any] = []
    notice = None
    for block in blocks:
        if not isinstance(block, dict) or UNASKED_PICTURE not in block:
            kept.append(block)
            continue
        receipt = block[UNASKED_PICTURE]
        refusal = (
            settle_slide_picture(receipt, _capability(model), sees)
            if isinstance(receipt, str)
            else None if sees else "No picture: this model is not known to read pictures."
        )
        if refusal is None:
            kept.append({key: value for key, value in block.items() if key != UNASKED_PICTURE})
        else:
            notice = refusal
            kept.append({"type": "text", "text": refusal})
    return _replace_picture_claim(kept, notice) if notice else kept
