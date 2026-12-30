"""The merge candidate's catalog downloads for the browser suite."""

from functools import partial
from pathlib import Path
from unittest.mock import Mock, call

import httpx
import pytest

from coscribe.tools import skill_catalog
from scripts import e2e_server

from .test_skill_catalog import _plugin_catalog

_COMMIT = "a" * 40
_URL = f"https://raw.githubusercontent.com/o/r/{_COMMIT}/pl/LICENSE"


def _failure(url: str, status: int, method: str = "GET") -> httpx.HTTPStatusError:
    request = httpx.Request(method, url)
    response = httpx.Response(status, request=request)
    return httpx.HTTPStatusError("unavailable", request=request, response=response)


@pytest.mark.parametrize("corrupt", [False, True])
def test_only_the_busy_file_is_fetched_again_and_its_hash_still_matters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, corrupt: bool
) -> None:
    catalog, served = _plugin_catalog()
    for skill in catalog["skills"]:
        skill["commit"] = _COMMIT
    monkeypatch.setattr(skill_catalog, "load_catalog", lambda: catalog)
    monkeypatch.setattr(e2e_server.time, "sleep", lambda _: None)
    requests: list[str] = []

    def fetch(url: str) -> bytes:
        requests.append(url)
        if url == _URL and requests.count(url) == 2:
            raise _failure(url, 503)
        if corrupt and url == _URL and requests.count(url) == 3:
            return b"truncated"
        return served[url.replace(_COMMIT, "ccc")]

    download = partial(e2e_server.download, fetch)
    if corrupt:
        with pytest.raises(skill_catalog.SkillCatalogError, match="expected contents"):
            skill_catalog.install_plugin(tmp_path, "pl", fetch=download)
        assert list(tmp_path.iterdir()) == []
    else:
        assert skill_catalog.install_plugin(tmp_path, "pl", fetch=download) == ["one", "two"]
    assert [url.rsplit("/", 1)[1] for url in requests] == [
        "SKILL.md", "LICENSE", "SKILL.md", "LICENSE", "LICENSE"
    ]


@pytest.mark.parametrize(
    "url, method, status, calls",
    [
        (_URL, "GET", 503, 2),
        (_URL, "POST", 503, 1),
        (_URL, "GET", 404, 1),
        (_URL.replace(_COMMIT, "main"), "GET", 503, 1),
        (_URL.replace("raw.githubusercontent.com", "example.org"), "GET", 503, 1),
    ],
)
def test_catalog_errors_propagate(
    url: str, method: str, status: int, calls: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(e2e_server.time, "sleep", lambda _: None)
    fetch = Mock(side_effect=_failure(url, status, method))
    with pytest.raises(httpx.HTTPStatusError):
        e2e_server.download(fetch, url)
    assert fetch.call_args_list == [call(url)] * calls


def test_a_server_requested_delay_is_never_ignored() -> None:
    error = _failure(_URL, 503)
    error.response.headers["Retry-After"] = "120"
    fetch = Mock(side_effect=error)
    with pytest.raises(httpx.HTTPStatusError):
        e2e_server.download(fetch, _URL)
    fetch.assert_called_once_with(_URL)
