"""Score seeded edits through the CLI, without a model or an external download."""

import hashlib
import json
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest
from docx import Document

from evals import docx_checks, fidelity, run


def test_manifest_and_readme_example_parse_without_fetching(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1] / "evals"
    readme = (root / "README.md").read_text(encoding="utf-8")
    sample = tmp_path / "example.toml"
    sample.write_text(readme.split("```toml")[1].split("```")[0], encoding="utf-8")
    [example] = fidelity.load_manifest(sample)
    assert example.task().edit_checks == ("facts",)
    for entry in fidelity.load_manifest(root / "fidelity" / "tasks.toml"):
        assert entry.task().edit_checks


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(fidelity, "MANIFEST", tmp_path / "tasks.toml")
    monkeypatch.setattr(fidelity, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(docx_checks, "render_pages", lambda *_: {"ok": False})
    doc = Document()
    doc.add_paragraph("Draft")
    doc.add_paragraph("Keep this")
    doc.save(tmp_path / "original.docx")
    data = (tmp_path / "original.docx").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(data)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        try:
            yield f"""
[[task]]
name = "01-title"
kind = "docx"
split = "dev"
url = "http://127.0.0.1:{server.server_port}/original.docx"
licence = "CC0-1.0"
sha256 = "{hashlib.sha256(data).hexdigest()}"
size = {len(data)}
prompt = "In input.docx replace Draft with Final."
may_change = ["Draft"]
[task.checks]
facts = ["Final"]
absent = ["Draft"]
"""
        finally:
            server.shutdown()
            thread.join()


def test_recheck_reports_correctness_preservation_and_cost(source: str, tmp_path: Path) -> None:
    bad = source.replace("01-title", "02-other").replace('"dev"', '"held"')
    digest = hashlib.sha256(Path("original.docx").read_bytes()).hexdigest()
    bad = bad.replace(digest, "0" * 64)
    fidelity.MANIFEST.write_text(source + bad, encoding="utf-8")
    out = tmp_path / "run"
    task = out / "01-title"
    workspace = task / "workspace"
    workspace.mkdir(parents=True)
    doc = Document(tmp_path / "original.docx")
    doc.paragraphs[0].text = "Final"
    doc.save(workspace / "answer.docx")
    result = {
        "kind": "docx",
        "task": task.name,
        "status": "ok",
        "output": "answer.docx",
        "wall_seconds": 12,
        "model_calls": 4,
        "tool_call_count": 3,
        "input_tokens": 1000,
        "cached_tokens": 800,
        "output_tokens": 100,
        "cost": 0.123,
    }
    (task / "result.json").write_text(json.dumps(result), encoding="utf-8")
    args = ["--suite", "fidelity", "--split", "dev", "--out", str(out), "--check-only"]
    assert run.main(args) == 0
    [row] = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert row["edit_correct"] is True and row["preservation"] == 1
    assert row["facts"] == "1/1" and row["model_calls"] == 4 and row["cost"] == 0.123
    assert row["kind"] == "docx" and row["task"] == task.name
    assert row["collateral_changes"] == 0 and row["failed_selected_artifact_on_ok_run"] is False
    table = (out / "summary.md").read_text(encoding="utf-8")
    assert "collateral_changes" in table and "failed_selected_artifact_on_ok_run" in table
    [cached] = fidelity.CACHE.rglob("input.docx")
    assert cached.read_bytes() == (tmp_path / "original.docx").read_bytes()

    doc.paragraphs[0].text = "Final Draft"
    doc.save(workspace / "answer.docx")
    assert run.main(args) == 0
    [row] = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert row["edit_correct"] is False and row["preservation"] == 1
    assert row["failed_selected_artifact_on_ok_run"] is True

    doc.paragraphs[0].text = "Final"
    doc.sections[0].header.paragraphs[0].text = "Unrequested header"
    doc.save(workspace / "answer.docx")
    assert run.main(args) == 0
    [row] = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert row["edit_correct"] is True and row["collateral_changes"] > 0
    assert row["failed_selected_artifact_on_ok_run"] is True
    result["status"] = "error"
    (task / "result.json").write_text(json.dumps(result), encoding="utf-8")
    assert run.main(args) == 0
    [row] = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert row["failed_selected_artifact_on_ok_run"] is False

    cached.write_bytes(b"x" * cached.stat().st_size)
    with pytest.raises(ValueError, match="sha256 mismatch"):
        run.main(args)


def test_wrong_digest_stops_whole_split_before_run(
    source: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    digest = hashlib.sha256(Path("original.docx").read_bytes()).hexdigest()
    bad = source.replace("01-title", "02-other").replace(digest, "0" * 64)
    fidelity.MANIFEST.write_text((source + bad).replace('"dev"', '"held"'), encoding="utf-8")
    monkeypatch.setattr(run, "has_key", lambda _: pytest.fail("reached the model path"))
    with pytest.raises(ValueError, match="02-other: sha256 mismatch"):
        run.main(["--suite", "fidelity", "--split", "held", "--out", "run"])
    assert not Path("run").exists()
    assert not list((fidelity.CACHE / ("0" * 64)).rglob("*.docx"))
