"""Keep the engine's protected module list complete as the compiler evolves."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_all_private_pptx_modules_are_protected() -> None:
    engine = ROOT / "packages/coscribe-pptx/src/coscribe_pptx"
    modules = {
        f"coscribe_pptx.{p.stem}"
        for p in engine.glob("_*")
        if not p.name.startswith("__") and (p.suffix == ".py" or (p / "__init__.py").exists())
    }
    with (ROOT / "pyproject.toml").open("rb") as stream:
        contracts = tomllib.load(stream)["tool"]["importlinter"]["contracts"]
    assert any(
        c["type"] == "protected"
        and c["allowed_importers"] == ["coscribe_pptx"]
        and modules == set(c["protected_modules"])
        for c in contracts
    ), modules


def test_desktop_collects_the_schema_package() -> None:
    """Frozen sidecars must ship the same XSD tree as the wheel."""
    from coscribe_ooxml import WORD_SCHEMA

    package = WORD_SCHEMA.relative_to(ROOT / "packages/coscribe-pptx/src").parts[0]
    spec = (ROOT / "packaging/coscribe-server.spec").read_text(encoding="utf-8")
    assert f'datas += collect_data_files("{package}")' in spec.splitlines()
