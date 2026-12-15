"""Replay #1359 on Linux. From office-agent run python -m scripts.measure_slide_paths."""

from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

CASES = ("fresh", "template", "style", "save", "undo")


def recording(case: str, setup: bool = False):
    """Fixed fake model replies. The first turn writes pages, the second requests a build."""
    from langchain_core.messages import AIMessage

    template = case == "template"
    pages = [15] if template and not setup else range(1, 31)
    attr = 'data-template-slide="2"' if template else ""
    colour = "#05604a" if case == "style" and not setup else "#163478"
    writes = []
    for number in pages:
        title = "Revised" if template and not setup else "Report"
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" '
            f'font-family="Arial" {attr}><rect x="64" y="52" width="12" height="72" '
            f'fill="{colour}"/><text x="100" y="100" font-size="40" fill="{colour}">'
            f"{title} {number}</text></svg>"
        )
        args = {"path": f"pages/{number:02}.svg", "content": svg}
        writes.append({"name": "Write", "id": str(number), "args": args})
    build = {"pages_dir": "pages", "path": "report.pptx"}
    if template:
        build["template"] = "template.pptx"
    return [
        AIMessage(content="", tool_calls=writes),
        AIMessage(content="", tool_calls=[{"id": "build", "name": "Build", "args": build}]),
    ]


def measure(case: str, root: Path) -> dict:
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from pptx import Presentation

    from coscribe.tools.files import FileToolkit
    from coscribe.tools.office.pptx.engine import build, tool, view_edit, view_history
    from coscribe.tools.office.pptx.engine.view import slide_svg

    deck = root / "report.pptx"
    (root / "pages").mkdir()
    if case == "template":
        from tests.test_deck_engine_template import _template

        _template(root / "template.pptx")
    (compile_deck,) = tool.build_engine_tools(root)
    tools = {"Write": FileToolkit(root).write_file, "Build": compile_deck}

    def replay(model):
        for prompt in ("Write the changes", "Build the deck"):
            for call in model.invoke(prompt).tool_calls:
                result = tools[call["name"]](**call["args"])
                if call["name"] == "Build":
                    assert result["ok"] and result["slides"] == 30, result

    if case != "fresh":
        replay(FakeMessagesListChatModel(responses=recording(case, setup=True)))
    if case in ("save", "undo"):
        parts = view_edit.slide_parts(deck, 14, root)

        def save():
            view_edit.save_slide(
                deck,
                14,
                resource_root=root,
                version=parts["version"],
                source=parts["source"].replace("Report", "Revised"),
            )

        if case == "undo":
            save()
            assert "Revised" in slide_svg(deck, 14, root)
    else:
        model = FakeMessagesListChatModel(responses=recording(case))

    with (
        patch.object(build, "_build_and_publish", wraps=build._build_and_publish) as builds,
        patch.object(build, "compile_sources", wraps=build.compile_sources) as compiles,
    ):
        start = perf_counter()
        if case == "undo":
            view_history.step_history(deck, -1, resource_root=root)
        elif case == "save":
            save()
        else:
            replay(model)
        saved = perf_counter()
        svg = slide_svg(deck, 0 if case == "fresh" else 14, root)
        preview = perf_counter()
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    expected = {"save": "Revised", "template": "Revised", "style": "05604a"}
    assert expected.get(case, "Report").lower() in svg.lower(), svg[:300]
    assert len(Presentation(str(deck)).slides) == 30
    assert builds.call_count == compiles.call_count > 0
    return dict(
        case=case,
        builds=builds.call_count,
        preview_ms=round((preview - start) * 1000, 1),
        save_ms=round((saved - start) * 1000, 1),
        peak_mib=round(peak, 1),
    )


if __name__ == "__main__":
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    if len(sys.argv) == 1:
        for name in CASES:
            subprocess.run([sys.executable, "-m", "scripts.measure_slide_paths", name], check=True)
    elif sys.argv[1] in CASES:
        with tempfile.TemporaryDirectory() as folder:
            print(json.dumps(measure(sys.argv[1], Path(folder))))
    else:
        raise SystemExit(f"Choose one of {CASES} or omit to run all five")
