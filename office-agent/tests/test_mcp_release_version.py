from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "mcp_release_version", ROOT / "office-agent/scripts/mcp_release_version.py"
)
assert _spec and _spec.loader
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)


@pytest.fixture
def packages(tmp_path: Path) -> Path:
    for name in (release.ADAPTER, *release.ENGINES):
        target = tmp_path / name
        target.mkdir()
        for file in ("pyproject.toml", "server.json", "CHANGELOG.md", "README.md"):
            source = release.PACKAGES / name / file
            if source.exists():
                shutil.copy(source, target / file)
    return tmp_path


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_the_repository_agrees_on_one_version() -> None:
    version, problems = release.check()
    assert problems == []
    assert version == json.loads(
        (release.PACKAGES / "coscribe-mcp/server.json").read_text(encoding="utf-8")
    )["version"]


def test_an_engine_left_behind_is_named(packages: Path) -> None:
    version, _ = release.check(packages)
    _edit(packages / "coscribe-pdf/pyproject.toml", f'version = "{version}"', 'version = "9.9.9"')
    _, problems = release.check(packages)
    assert problems == [f"coscribe-pdf version 9.9.9 is not {version}"]


def test_a_loose_engine_pin_is_named(packages: Path) -> None:
    version, _ = release.check(packages)
    pyproject = packages / "coscribe-mcp/pyproject.toml"
    _edit(pyproject, f'"coscribe-xlsx=={version}"', '"coscribe-xlsx>=0.1"')
    _, problems = release.check(packages)
    assert problems == [f"coscribe-mcp pins coscribe-xlsx as >=0.1, not =={version}"]


def test_the_manifest_package_version_must_match(packages: Path) -> None:
    manifest_path = packages / "coscribe-mcp/server.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    version = manifest["version"]
    manifest["packages"][0]["version"] = "9.9.9"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    _, problems = release.check(packages)
    assert problems == [f"server.json package version 9.9.9 is not {version}"]


def test_an_unreleased_changelog_heading_blocks_the_release(packages: Path) -> None:
    changelog = packages / "coscribe-mcp/CHANGELOG.md"
    version, _ = release.check(packages)
    text = changelog.read_text(encoding="utf-8")
    heading = next(line for line in text.splitlines() if line.startswith(f"## {version}"))
    _edit(changelog, heading, f"## {version} (unreleased)")
    _, problems = release.check(packages)
    assert problems == [f"CHANGELOG.md still marks {version} unreleased"]


def test_a_readme_without_the_registry_name_is_named(packages: Path) -> None:
    readme = packages / "coscribe-mcp/README.md"
    line = "mcp-name: io.github.OICWS/coscribe-mcp"
    _edit(readme, line, line.lower())
    _, problems = release.check(packages)
    assert problems == ["README.md has no 'mcp-name: io.github.OICWS/coscribe-mcp' line"]


def test_a_longer_registry_name_in_the_readme_does_not_count(packages: Path) -> None:
    line = "mcp-name: io.github.OICWS/coscribe-mcp"
    _edit(packages / "coscribe-mcp/README.md", line, line + "-other")
    _, problems = release.check(packages)
    assert problems == ["README.md has no 'mcp-name: io.github.OICWS/coscribe-mcp' line"]


def test_a_heading_for_a_longer_version_does_not_count(packages: Path) -> None:
    changelog = packages / "coscribe-mcp/CHANGELOG.md"
    version, _ = release.check(packages)
    _edit(changelog, f"## {version} ", f"## {version}.post1 ")
    _, problems = release.check(packages)
    assert problems == [f"CHANGELOG.md has no '## {version}' heading"]
