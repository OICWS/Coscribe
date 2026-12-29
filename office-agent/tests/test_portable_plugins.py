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
