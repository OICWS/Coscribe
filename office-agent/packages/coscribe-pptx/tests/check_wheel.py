"""Exercise the installed PowerPoint command without the app or MCP adapter."""

import json
import shutil
import subprocess
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from coscribe_pptx import compile_pages, compile_sections
from pptx import Presentation


def check() -> None:
    assert find_spec("coscribe") is None and find_spec("coscribe_mcp") is None
    assert callable(compile_pages) and callable(compile_sections)
    command = shutil.which("coscribe-pptx")
    assert command is not None, "The standalone wheel did not install its command"

    with TemporaryDirectory(prefix="coscribe pptx ") as folder:
        pages = Path(folder) / "pages"
        pages.mkdir()
        (pages / "01.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">'
            '<text id="title" x="80" y="100" font-size="36" fill="#111111">Results</text></svg>',
            encoding="utf-8",
        )
        for args in (["build", "pages", "out.pptx"], ["check", "out.pptx"]):
            result = json.loads(subprocess.check_output([command, *args], cwd=folder))
            assert result["ok"] and result["slides"] == 1, result

        manifest = json.loads((pages / "build.json").read_text(encoding="utf-8"))
        assert [p["page"] for p in manifest["pages"]] == ["01.svg"]
        assert not (pages / ".history").exists()
        slides = Presentation(Path(folder) / "out.pptx").slides
        assert len(slides) == 1
        assert any(shape.has_text_frame and shape.text == "Results" for shape in slides[0].shapes)


if __name__ == "__main__":
    check()
