"""A check may leave files in the script's temporary folder even on a failed run."""

import shutil
import sys
from pathlib import Path

import pytest

from coscribe.tools.exec import node_scripts, scripts


@pytest.mark.parametrize("language", ["python", "node"])
def test_check_files_disappear_without_touching_lookalikes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, language: str
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    state = tmp_path / "state"
    state.mkdir()
    (workspace / "trial.pdf").write_bytes(b"original")
    for key in ("TEMP", "TMP", "TMPDIR"):
        monkeypatch.setenv(key, str(workspace))

    if language == "python":
        monkeypatch.setattr(scripts, "for_scripts", lambda *a, **k: None)
        monkeypatch.setattr(scripts, "ensure_script_env", lambda state: Path(sys.prefix))
        monkeypatch.setattr(scripts, "venv_python", lambda env: Path(sys.executable))
        run = scripts.build_script_tools(workspace, state)[0]
        script = """
from pathlib import Path
from tempfile import mkdtemp
check = Path(mkdtemp())
for file in ["trial.pdf", "page-1.png", "page-2.png", "verify.txt"]:
    (check / file).write_bytes(b"check")
print(check)
Path("page-1-form.pdf").write_bytes(b"finished")
"""
    else:
        if not shutil.which("node"):
            pytest.skip("Node.js is unavailable")
        monkeypatch.setattr(node_scripts, "for_scripts", lambda *a, **k: None)
        monkeypatch.setattr(node_scripts, "ensure_node_env", lambda state: state)
        run = node_scripts.build_node_script_tools(workspace, state)[0]
        script = """
const fs = require('fs'), path = require('path')
const check = fs.mkdtempSync(path.join(require('os').tmpdir(), 'check-'))
fs.writeFileSync(path.join(check, 'preview.png'), 'check')
console.log(check)
fs.writeFileSync('page-1-form.pdf', 'finished')
"""
    result = run(script=script, description="check the export")
    assert result["exit_code"] == 0, result
    assert not Path(result["stdout"].strip()).exists()
    assert result["files_written"] == ["page-1-form.pdf"]
    assert (workspace / "page-1-form.pdf").read_bytes() == b"finished"
    assert (workspace / "trial.pdf").read_bytes() == b"original"
    assert sorted(p.name for p in workspace.iterdir()) == ["page-1-form.pdf", "trial.pdf"]
