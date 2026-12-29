"""Check the published folders without relying on a client's manifest search order."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

PLUGINS = Path(__file__).resolve().parents[2] / "plugins"
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "folder", sorted(p for p in PLUGINS.iterdir() if p.is_dir()), ids=lambda p: p.name
)
def test_portable_plugin_matches_client_manifests(folder: Path) -> None:
    path = folder / "plugin.json"
    assert path.is_file(), f"Missing portable manifest for {folder.name}"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    # Codex 0.180 rejects a 1.1 root before it can load the PDF plugin's vendor manifest.
    version = "1.0.0" if folder.name == "pdf" else "1.1.0"
    schema_path = FIXTURES / f"agent-plugins-{version}/plugin.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(manifest)
    assert manifest["name"] == folder.name
    assert manifest["version"]
    for client in (".claude-plugin", ".codex-plugin"):
        vendor = folder / client / "plugin.json"
        existing = json.loads(vendor.read_text(encoding="utf-8"))
        assert manifest["name"] == existing["name"], vendor
        assert manifest["version"] == existing["version"], vendor


@pytest.mark.parametrize("name", ["xlsx-editing", "docx-editing"])
def test_editing_marketplaces_install_the_same_guide(name: str) -> None:
    root = PLUGINS.parent

    def entry(path: str) -> dict:
        catalog = json.loads((root / path).read_text(encoding="utf-8"))
        (plugin,) = [item for item in catalog["plugins"] if item["name"] == name]
        return plugin

    claude = root / entry(".claude-plugin/marketplace.json")["source"]
    codex = root / entry(".agents/plugins/marketplace.json")["source"]["path"]
    assert claude == PLUGINS / name
    # Codex rejects a 1.1.0 root manifest before it can read the vendor manifest.
    # A default skill search from this alternate root would miss the guide.
    assert codex == claude / "skills"
    assert not (codex / "plugin.json").exists()
    vendor = Path(".codex-plugin/plugin.json")
    portable = json.loads((claude / "plugin.json").read_text(encoding="utf-8"))
    portable.pop("$schema")
    for path in (vendor, Path(".claude-plugin/plugin.json")):
        assert json.loads((claude / path).read_text(encoding="utf-8")) == portable
    descriptor = json.loads((codex / vendor).read_text(encoding="utf-8"))
    assert descriptor == {**portable, "skills": f"./{name}"}
    guide = claude / "skills" / name / "SKILL.md"
    assert (codex / descriptor["skills"] / "SKILL.md").samefile(guide)
