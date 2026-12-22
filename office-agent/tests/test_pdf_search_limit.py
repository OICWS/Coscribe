"""The PDF search cap counts physical pages, not only pages with text."""

from pathlib import Path

import pytest

from .test_office_search import _search, _write_pdf


def test_blank_pdf_page_just_past_the_search_limit_still_reports_partial_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import _office_search

    monkeypatch.setattr(_office_search, "_MAX_PDF_PAGES", 2)
    _write_pdf(tmp_path / "binder.pdf", "", "Visible receipt", "", "Signed annex")
    grep = _search(tmp_path)
    for term in ("Signed annex", "Visible receipt"):
        result = grep(query=term, path="binder.pdf")
        assert result.get("partly_searched") == ["binder.pdf"]
        assert [hit["page"] for hit in result["matches"]] == (
            [2] if term == "Visible receipt" else []
        )
        assert result["truncated"] is False  # Result pagination, not the page scan limit.
    assert not grep(query="^$", regex=True, path="binder.pdf")["matches"]


def test_a_pdf_ending_at_the_limit_is_fully_searched_even_if_last_page_is_blank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import _office_search

    monkeypatch.setattr(_office_search, "_MAX_PDF_PAGES", 2)
    _write_pdf(tmp_path / "exact.pdf", "First receipt", "")
    result = _search(tmp_path)(query="receipt", path="exact.pdf")
    assert [hit["page"] for hit in result["matches"]] == [1]
    assert "partly_searched" not in result and result["truncated"] is False
