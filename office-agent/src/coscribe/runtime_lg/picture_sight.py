"""Whether a chat model reads pictures. A tool may add a picture the model did not ask for; a model
that takes only text refuses the whole request over it, and every later one with it."""

from __future__ import annotations

from typing import Any

from ..runtime.models import model_info

# The mark `coscribe.tools` sets on an image block (`tools/_thumbnail.py`).
UNASKED_PICTURE = "unasked"

_OWN_PROVIDER = {
    "ChatAnthropic": "anthropic",
    "ChatGoogleGenerativeAI": "google",
    "ChatOpenAI": "openai",
}


def sees_pictures(model: Any) -> bool:
    """True only where the model catalog or the chat model's library says so."""
    name = str(getattr(model, "model_name", None) or getattr(model, "model", "") or "")
    base_url = str(getattr(model, "openai_api_base", None) or "")
    provider = "" if base_url else _OWN_PROVIDER.get(type(model).__name__, "")
    info = model_info(name.removeprefix("models/"), provider=provider, base_url=base_url)
    if info is not None:
        return "image" in info.inputs
    profile = getattr(model, "profile", None)
    return isinstance(profile, dict) and bool(profile.get("image_inputs"))


def for_this_model(blocks: list[Any], model: Any) -> list[Any]:
    """`blocks` of a tool's result as `model` can take them: a picture it did not ask for is
    left out for a model not known to read pictures. The mark on it is ours, not the API's."""
    if not any(isinstance(b, dict) and UNASKED_PICTURE in b for b in blocks):
        return blocks
    sees = sees_pictures(model)
    kept: list[Any] = []
    for block in blocks:
        if not isinstance(block, dict) or UNASKED_PICTURE not in block:
            kept.append(block)
        elif sees:
            kept.append({key: value for key, value in block.items() if key != UNASKED_PICTURE})
        else:
            kept.append({"type": "text", "text": "(No picture: this model reads only text.)"})
    return kept
