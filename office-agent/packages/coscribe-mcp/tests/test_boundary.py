"""Contract checks on private fixtures. No network listener or user files."""

import os
import shutil
import sys
from pathlib import Path

import pytest
from coscribe_mcp.dashboards import _run
from coscribe_mcp.decks import _build
from coscribe_mcp.http import authenticated_app
from coscribe_mcp.server import create_server
from coscribe_mcp.workspace import scoped_file, scoped_path
from mcp.server.fastmcp.exceptions import ToolError
from starlette.testclient import TestClient


@pytest.mark.parametrize("token", ["", "two words", "line\nbreak"])
def test_http_factory_has_the_same_token_requirements_as_the_cli(tmp_path: Path, token: str):
    with pytest.raises(ValueError):
        authenticated_app(create_server(tmp_path), token)


def test_http_requires_exactly_one_authorization_header(tmp_path: Path):
    app = authenticated_app(create_server(tmp_path), "fixture")
    with TestClient(app) as client:
        header = ("Authorization", "Bearer fixture")
        response = client.post("/mcp", headers=[header, header])
        assert response.status_code == 401
        assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("name", ["NUL.pptx", "report:stream.pptx"])
def test_build_requires_an_ordinary_windows_file_name(tmp_path: Path, name: str):
    with pytest.raises(ToolError, match="relative"):
        _build(tmp_path, ".", name)
    assert not list(tmp_path.iterdir())


def test_linked_inputs_are_not_regular_shared_documents(tmp_path: Path):
    root = tmp_path / "share"
    root.mkdir()
    original = tmp_path / "original.pdf"
    original.write_bytes(b"fixture")
    try:
        (root / "alias.pdf").hardlink_to(original)
    except OSError:
        pytest.skip("This filesystem cannot create hard links")
    with pytest.raises(ToolError):
        scoped_file(root, "alias.pdf", frozenset({".pdf"}))


def test_build_checks_the_resolved_parent_and_the_output_leaf(tmp_path: Path):
    root = tmp_path / "share"
    root.mkdir()
    try:
        (root / "linked").symlink_to(tmp_path, target_is_directory=True)
        (root / "output.pptx").symlink_to(tmp_path / "target.pptx")
    except OSError:
        pytest.skip("Symbolic links unavailable")
    for output in ("linked/result.pptx", "output.pptx"):
        with pytest.raises(ToolError):
            _build(root, ".", output)
    assert not (tmp_path / "target.pptx").exists()
    assert not (tmp_path / "result.pptx").exists()


@pytest.mark.parametrize(
    "companion",
    [
        "sales.dashboard",
        "sales.dashboard/datasets.json",
        "sales.dashboard/data",
        "sales.dashboard/data/orders.json",
    ],
)
def test_dashboard_checks_implicit_inputs_before_reading(tmp_path: Path, companion: str):
    sample = Path(__file__).resolve().parents[2] / "coscribe-dashboard/tests/sample"
    root = shutil.copytree(sample, tmp_path / "shared")
    member = root / companion
    outside = member.rename(tmp_path / member.name)
    try:
        if outside.is_dir():
            member.symlink_to(outside, target_is_directory=True)
        else:
            member.hardlink_to(outside)
    except OSError:
        pytest.skip("This filesystem cannot create the test link")
    for output in (None, "report.html"):
        with pytest.raises(ToolError, match="local Dashboard"):
            _run(root, "sales.html", output)
    assert not (root / "report.html").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junction and NTFS aliases")
def test_windows_directory_identity(tmp_path: Path):
    import ctypes
    import subprocess

    root = (tmp_path / "Shared").resolve()
    root.mkdir()
    folder = root / "Long folder name"
    folder.mkdir()
    assert scoped_path(root, "LONG FOLDER NAME").samefile(folder)
    short = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(folder), short, len(short))
    assert 0 < length < len(short)
    assert scoped_path(root, Path(short.value).name).samefile(folder)
    link = root / "junction"
    other = tmp_path / "unshared"
    other.mkdir()
    subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(link), str(other)], check=True)
    try:
        with pytest.raises(ToolError):
            scoped_path(root, "junction")
    finally:
        os.rmdir(link)
