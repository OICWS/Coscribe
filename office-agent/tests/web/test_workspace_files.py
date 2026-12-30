# ruff: noqa: E402
"""Web tests: the Files panel's routes list, search and serve a conversation's folders."""

import os
from pathlib import Path

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from coscribe.web.routes import workspace as routes
from coscribe.web.routes.workspace import find_files, list_folder

from .helpers import FakeToolCallingChatModel, _client_lg


def _tree(root: Path) -> None:
    (root / "docs" / "notes").mkdir(parents=True)
    (root / "docs" / "notes" / "plan.md").write_text("# Plan\n", encoding="utf-8")
    (root / "Readme.md").write_text("hi", encoding="utf-8")
    # Bytes, so Windows doesn't write CRLF and change the size the listing reports.
    (root / "app.py").write_bytes(b"print(1)\n")
    (root / ".git").mkdir()
    (root / "node_modules" / "plan").mkdir(parents=True)
    (root / "~$report.docx").write_text("lock", encoding="utf-8")


def test_a_listing_puts_coscribe_and_folders_first_hides_lock_files_and_greys_heavy_folders(
    tmp_path: Path,
) -> None:
    _tree(tmp_path)
    (tmp_path / ".coscribe").mkdir()
    entries = list_folder(tmp_path)["entries"]

    names = [".coscribe", "docs", "node_modules", "app.py", "Readme.md"]
    assert [e["name"] for e in entries] == names
    assert entries[2].get("dim") is True and "dim" not in entries[1]
    assert entries[3]["size"] == len("print(1)\n") and entries[1]["size"] is None


def test_a_search_finds_names_at_any_depth_but_not_inside_heavy_folders(tmp_path: Path) -> None:
    _tree(tmp_path)
    found = find_files(tmp_path, "PLAN")["entries"]

    assert [e["path"] for e in found] == ["docs/notes/plan.md"]


def test_the_routes_serve_the_conversations_folder_and_nothing_outside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        workspace = tmp_path / "workspace"
        _tree(workspace)
        (workspace / "page.html").write_text("<p>x</p><script>1</script>", encoding="utf-8")
        (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
        base = "/api/threads/t_files/workspace"

        roots = client.get(base).json()["roots"]
        top = client.get(f"{base}/0/list").json()["entries"]
        inner = client.get(f"{base}/0/list", params={"path": "docs/notes"}).json()["entries"]
        found = client.get(f"{base}/0/search", params={"q": "plan"}).json()["entries"]
        page = client.get(f"{base}/0/raw/page.html")
        outside = client.get(f"{base}/0/list", params={"path": ".."})
        escaped = client.get(f"{base}/0/raw/..%2Fsecret.txt")
        no_root = client.get(f"{base}/3/list")

    assert roots == [{"name": "workspace", "path": str(workspace.resolve())}]
    assert "docs" in [e["name"] for e in top]
    assert [e["name"] for e in inner] == ["plan.md"]
    assert [e["path"] for e in found] == ["docs/notes/plan.md"]
    assert page.status_code == 200 and page.text.startswith("<p>x</p>")
    # Shown, never run: no script, also when the file is opened in a tab of its own.
    assert "script-src 'none'" in page.headers["content-security-policy"]
    assert "attachment" not in page.headers.get("content-disposition", "")
    assert outside.status_code == 404 and escaped.status_code == 404
    assert no_root.status_code == 404


@pytest.mark.parametrize(("closed", "status"), [("", 403), ("docs", 200)])
def test_a_search_says_when_the_whole_folder_could_not_be_read(
    closed: str, status: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug 109: a folder that can't be read was searched as an empty one."""
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        workspace = (tmp_path / "workspace").resolve()
        _tree(workspace)
        scan = os.scandir

        def refuse(folder: Path) -> object:
            if Path(folder) == workspace / closed:
                raise PermissionError(13, "Permission denied")
            return scan(folder)

        monkeypatch.setattr(routes.os, "scandir", refuse)
        answer = client.get("/api/threads/t_files/workspace/0/search", params={"q": "read"})

    assert answer.status_code == status
    if status == 200:
        assert [e["path"] for e in answer.json()["entries"]] == ["Readme.md"]
    else:
        assert "Permission denied" in answer.json()["error"]


# Bug 370: GB18030 text was shown as UTF-8, so distinct names became the same replacement marks.
_CSV = '仓库,备注\r\n北架B,"复点,封箱\r\n二次"\r\n𠀀区,ḿ\r\n'


@pytest.mark.parametrize(
    ("raw", "shown", "converted"),
    [
        ("苏州,27\r\n杭州,18\r\n".encode("gbk"), "苏州,27\r\n杭州,18\r\n", True),
        # `𠀀` takes four bytes; a browser's own GB18030 reads `ḿ` as another character.
        (_CSV.encode("gb18030"), _CSV, True),
        (_CSV.encode("utf-8"), _CSV, False),
        (_CSV.encode("utf-8-sig"), "\ufeff" + _CSV, False),
        (b"site,units\r\nNorth,007\r\n", "site,units\r\nNorth,007\r\n", False),
        # Valid in both encodings, so UTF-8; and a replacement mark the file really holds stays.
        (b"\xc3\xa9,\xef\xbf\xbd", "é,\ufffd", False),
        (b"", "", False),
    ],
)
def test_a_table_is_shown_in_its_own_encoding_and_downloaded_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: bytes, shown: str, converted: bool
) -> None:
    base = "/api/threads/enc/workspace/0/raw/stock.csv"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        workspace = tmp_path / "workspace"
        workspace.mkdir(exist_ok=True)
        (workspace / "stock.csv").write_bytes(raw)
        preview = client.get(base, params={"decoded": "true"})
        whole = client.get(base)
        download = client.get("/api/threads/enc/files/download", params={"path": "stock.csv"})

    assert preview.status_code == 200 and preview.content.decode("utf-8") == shown
    assert ("x-decoded-from" in preview.headers) is converted
    assert whole.content == raw and download.content == raw


def test_bytes_that_are_no_text_are_refused_not_guessed_and_a_long_file_is_sent_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    long = "北架".encode("gbk") * 10
    monkeypatch.setattr(routes, "_MAX_TEXT_BYTES", 30)
    base = "/api/threads/enc/workspace/0/raw"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        workspace = tmp_path / "workspace"
        workspace.mkdir(exist_ok=True)
        (workspace / "broken.csv").write_bytes(b"site\xff\xff,1\r\n")
        (workspace / "book.csv").write_bytes(b"PK\x03\x04\x00\xb1\xb1")
        # A NUL far into a file that is UTF-8 otherwise.
        (workspace / "late.csv").write_bytes(b"a,b\r\n" * 4 + b"\x00")
        (workspace / "long.csv").write_bytes(long)
        refused = [
            client.get(f"{base}/{name}", params={"decoded": "true"}).status_code
            for name in ("broken.csv", "book.csv", "late.csv")
        ]
        sent = client.get(f"{base}/long.csv", params={"decoded": "true"})

    assert refused == [415, 415, 415]
    assert sent.content == long and "x-decoded-from" not in sent.headers
