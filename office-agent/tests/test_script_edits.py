"""Exercise the real script, guard, format engines and commit with a simulated Windows launch."""

import json
import subprocess
import sys
from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation

from coscribe.tools import document_files
from coscribe.tools.exec import (
    Capabilities,
    Detachable,
    Isolation,
    build_script_tools,
    isolation,
    scripts,
    stop_commands,
)

_NAME = "sub/sales.xlsx"
_SCOPE = [dict(sheet="Sheet", cell="A1", field="value", expected=7)]
_PYTHON = f"""
import openpyxl
book = openpyxl.load_workbook('{_NAME}')
book.active["A1"] = 7
book.save('{_NAME}')
open("ignored.txt", "w").close()
"""


@pytest.fixture
def case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.chdir(tmp_path)
    root, state = tmp_path / "workspace", tmp_path / "state"
    live = root / _NAME
    live.parent.mkdir(parents=True)
    book = Workbook()
    book.active.append([1, 2])
    book.save(live)
    original = live.read_bytes()
    read = {live: sha256(original).digest()}
    detach = Detachable("thread", lambda *_: pytest.fail("handed off a protected edit"))
    (run,) = build_script_tools(
        root, state, extra_writable=[tmp_path], revisions={"": read}, detachable=detach
    )
    return SimpleNamespace(
        root=root,
        state=state,
        live=live,
        original=original,
        read=read,
        run=run,
        args=dict(script=_PYTHON, description="set A1", path=_NAME, scope=_SCOPE),
        calls=0,
    )


@pytest.fixture
def sandbox(case: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    def spec(state: Path, **kwargs: Any) -> Isolation:
        assert kwargs["writable"] == ()
        return Isolation(state, scratch=(state / "script-scratch",))

    def start(argv: list[str], cwd: str, env: dict[str, str], spec: Isolation) -> Any:
        (scratch,) = spec.scratch
        assert scratch.parent == case.state / "script-edits" and spec.edit_job == 1
        assert not (spec.writable or spec.readable or spec.network)
        if "-c" in argv:
            assert argv[-1] == str(case.root / case.args["path"])
            return SimpleNamespace(wait=lambda _: 0, stdout=BytesIO(b"protected"))
        assert Path(cwd) == scratch / "work" and Path(env["TEMP"]) == scratch
        assert spec.inputs and json.loads((spec.inputs / "guard.json").read_bytes()) == {
            "write": [str(scratch)]
        }
        copy = Path(cwd) / case.args["path"]
        live = case.root / case.args["path"]
        assert copy.read_bytes() == live.read_bytes() and not copy.samefile(live)
        case.calls += 1
        return subprocess.Popen(
            argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )

    monkeypatch.setattr(isolation, "for_scripts", spec)
    monkeypatch.setattr(scripts, "venv_python", lambda _: Path(sys.executable))
    monkeypatch.setattr(isolation._appcontainer, "edit_job", lambda: nullcontext(1))
    monkeypatch.setattr(isolation, "start", start)
    return case


def test_scoped_python_publishes_only_verified_bytes(sandbox: Any) -> None:
    c = sandbox
    result = c.run(**c.args)
    digest = sha256(c.live.read_bytes())
    assert result.get("files_written") == [_NAME] and result["files_created"] == [], result
    assert not (c.root / "ignored.txt").exists() and result["exit_code"] == 0
    assert c.read[c.live] == digest.digest()
    assert list(load_workbook(c.live).active.values) == [(7, 2)]
    receipt = result["receipt"]
    assert receipt == {
        "operation_id": receipt["operation_id"],
        "outcome": "verified",
        "base_sha256": sha256(c.original).hexdigest(),
        "candidate_sha256": digest.hexdigest(),
        "requested": ["cell Sheet!A1"],
        "allowed_consequences": [],
        "collateral": [],
        "unverified": [],
    }
    (record,) = (c.state / "script-commits").iterdir()
    assert json.loads(record.read_bytes())["verified"] is True
    assert not list((c.state / "script-edits").iterdir())


@pytest.mark.parametrize(
    ("change", "failure"),
    [
        ('book.active["B1"] = 9', "collateral"),
        ('book.active["B1"] = "=A1+1"', "unverified"),
        ('book.active["A1"] = 8', "unverified"),
        ('book.active["A1"] = 1', "unverified"),
        ('raise RuntimeError("stopped")', "error"),
    ],
)
def test_python_refusals_keep_the_original(sandbox: Any, change: str, failure: str) -> None:
    c = sandbox
    c.args["script"] = _PYTHON.replace("book.save", change + "\nbook.save")
    result = c.run(**c.args)
    assert result["receipt"]["outcome"] == "refused" and "files_written" not in result
    assert result["error"] if failure == "error" else result["receipt"][failure], result
    assert c.live.read_bytes() == c.original and c.read[c.live] == sha256(c.original).digest()
    assert not list((c.state / "script-edits").iterdir())


@pytest.mark.parametrize("race", ["external", "stop", "revoke"])
def test_change_before_claim(sandbox: Any, race: str, monkeypatch: pytest.MonkeyPatch) -> None:
    c = sandbox
    launch = isolation.start

    def during(*args: Any, **kwargs: Any) -> Any:
        started = launch(*args, **kwargs)
        if c.calls == 0:
            return started
        if race == "external":
            c.live.write_bytes(b"external")
        elif race == "stop":
            stop_commands("thread")
        else:
            Capabilities(c.state).set("files", False)
        return started

    monkeypatch.setattr(isolation, "start", during)
    result = c.run(**c.args)
    assert result["exit_code"] == 0 and result["receipt"]["requested"] == ["cell Sheet!A1"]
    assert result["receipt"]["outcome"] == "refused" and "files_written" not in result
    assert c.live.read_bytes() == (b"external" if race == "external" else c.original)
    assert c.read[c.live] == sha256(c.original).digest()


@pytest.mark.parametrize("intervened", [True, False])
def test_claim_reconciles_without_a_second_run(
    sandbox: Any, monkeypatch: pytest.MonkeyPatch, intervened: bool
) -> None:
    c = sandbox
    save = document_files.write_state_json

    def persist(path: Path, data: dict[str, Any], **kw: Any) -> None:
        if data.get("verified"):
            raise OSError("lost confirmation")
        assert c.live.read_bytes() == c.original
        save(path, data, **kw)

    monkeypatch.setattr(document_files, "write_state_json", persist)
    pending = c.run(**c.args)
    assert pending["receipt"]["outcome"] == "pending" and "files_written" not in pending
    assert c.read[c.live] == sha256(c.original).digest()
    monkeypatch.setattr(document_files, "write_state_json", save)
    if intervened:
        c.live.write_bytes(b"external")
    recovered = c.run(**c.args)
    assert recovered["receipt"]["operation_id"] == pending["receipt"]["operation_id"]
    assert c.calls == 1
    if intervened:
        assert recovered["receipt"]["outcome"] == "pending" and "files_written" not in recovered
        assert c.live.read_bytes() == b"external" and c.read[c.live] == sha256(c.original).digest()
    else:
        assert recovered["files_written"] == [_NAME]
        assert c.read[c.live] == sha256(c.live.read_bytes()).digest()


def test_named_edits_always_require_isolation(case: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolation, "for_scripts", lambda *a, **kw: None)
    result = case.run(**case.args)
    assert "isolation" in result["error"] and case.live.read_bytes() == case.original


def test_aliases_cannot_point_to_the_live_file(sandbox: Any) -> None:
    c = sandbox
    alias = c.root / "alias.xlsx"
    alias.hardlink_to(c.live)
    assert "unlinked" in c.run(**c.args)["error"] and c.calls == 0
    alias.unlink()
    c.args["script"] = _PYTHON + f"import os; os.link('{_NAME}', 'alias.xlsx')"
    result = c.run(**c.args)
    assert "unlinked" in result["error"] and c.live.read_bytes() == c.original


def test_intent_is_checked_before_launch(sandbox: Any) -> None:
    c = sandbox
    for bad in [
        {"path": "../sales.xlsx"},
        {"path": str(c.live)},
        {"scope": []},
        {"path": None},
        {"scope": [{"cell": "A1", "field": "value", "sheet": "Sheet"}]},
    ]:
        with pytest.raises(ValueError):
            c.run(**{**c.args, **bad})
    assert "error" in c.run(**{**c.args, "scope": _SCOPE * 2})
    c.live.write_bytes(b"external")
    assert "Read it again" in c.run(**c.args)["error"] and c.calls == 0


@pytest.mark.parametrize("correct", [True, False])
def test_word_text_is_bound_to_the_original(sandbox: Any, correct: bool) -> None:
    c = sandbox
    doc = Document()
    doc.add_paragraph("old")
    live = c.root / "note.docx"
    doc.save(live)
    original = live.read_bytes()
    c.args.update(
        path=live.name,
        scope=[dict(anchor="old", field="text", expected="new" if correct else "wrong")],
        script="""from docx import Document
doc = Document("note.docx")
doc.paragraphs[0].runs[0].text = "new"
doc.save("note.docx")
""",
    )
    result = c.run(**c.args)
    if correct:
        assert result.get("files_written") == [live.name], result
        assert Document(live).paragraphs[0].text == "new"
    else:
        assert result["receipt"]["unverified"] and live.read_bytes() == original


def test_slide_text_uses_slide_and_shape_ids(sandbox: Any) -> None:
    c = sandbox
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    title = slide.shapes.title
    title.text = "old"
    live = c.root / "slides.pptx"
    deck.save(live)
    c.args.update(
        path=live.name,
        scope=[
            dict(slide_id=slide.slide_id, shape_id=title.shape_id, field="text", expected="new")
        ],
        script="""from pptx import Presentation
deck = Presentation("slides.pptx")
deck.slides[0].shapes.title.text = "new"
deck.save("slides.pptx")
""",
    )
    result = c.run(**c.args)
    assert result.get("files_written") == [live.name], result
    assert Presentation(live).slides[0].shapes.title.text == "new"


def test_inconclusive_access_probe_prevents_script_launch(
    sandbox: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    denied = SimpleNamespace(wait=lambda _: 0, stdout=BytesIO())
    monkeypatch.setattr(isolation, "start", lambda *args: denied)
    result = sandbox.run(**sandbox.args)
    assert "protected" in result["error"] and sandbox.live.read_bytes() == sandbox.original
