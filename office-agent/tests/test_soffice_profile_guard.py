"""Keep parallel tests from sharing a LibreOffice process."""

from pathlib import Path


def test_no_test_runs_soffice_on_the_shared_default_profile() -> None:
    """Parallel workers sharing one soffice profile hand each other their jobs and some convert
    nothing (#399): conversions go through `tests.libreoffice_probe.convert_with_libreoffice`."""
    tests = Path(__file__).parent
    offenders = [
        path.relative_to(tests).as_posix()
        for path in tests.rglob("*.py")
        if path != Path(__file__) and '"soffice",' in path.read_text(encoding="utf-8")
    ]
    assert offenders == []
