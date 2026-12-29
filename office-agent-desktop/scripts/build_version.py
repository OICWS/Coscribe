"""Choose a desktop bundle version in the build checkout, not a release."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

# Publishable version identifiers have precedence; build metadata alone does
# not make a newer release. A prerelease can use any SemVer identifiers.
_VERSION = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?\Z"
)
_SERVER_VERSION = re.compile(r'^__version__ = "([^"]+)"$', re.MULTILINE)
_SERVER_CHANNEL = re.compile(r'^__desktop_update_channel__ = "([^"]+)"$', re.MULTILINE)


def validate(version: str) -> str:
    match = _VERSION.fullmatch(version)
    if not match or (
        match[1]
        and any(
            part.isdigit() and len(part) > 1 and part.startswith("0")
            for part in match[1].split(".")
        )
    ):
        raise ValueError("Expected major.minor.patch with optional SemVer prerelease")
    return version


def stage(root: Path, requested: str = "", update_channel: str = "unknown") -> str:
    """Check the checked-in versions agree, then stage an optional selected
    bundle version. Standalone server distribution metadata is separate."""
    package = root / "office-agent-desktop/package.json"
    lock = root / "office-agent-desktop/package-lock.json"
    server = root / "office-agent/src/coscribe/__init__.py"
    manifest = json.loads(package.read_text(encoding="utf-8"))
    locked = json.loads(lock.read_text(encoding="utf-8"))
    source = server.read_text(encoding="utf-8")
    matches = _SERVER_VERSION.findall(source)
    checked_in = validate(manifest["version"])
    existing_channel = manifest.get("coscribeUpdateChannel")
    if (
        matches != [checked_in]
        or locked["version"] != checked_in
        or (locked["packages"][""]["version"] != checked_in)
    ):
        raise ValueError("Desktop package, lock and server version differ")
    if existing_channel not in ("unknown", "stable") or _SERVER_CHANNEL.findall(source) != [
        existing_channel
    ]:
        raise ValueError("Desktop package and server update channel differ")
    version = validate(requested) if requested else checked_in
    if update_channel not in ("unknown", "stable") or (
        update_channel == "stable" and (not requested or "-" in version)
    ):
        raise ValueError("Stable update channel requires an explicit non-prerelease version")
    if not requested and existing_channel == update_channel:
        return checked_in
    manifest["coscribeUpdateChannel"] = update_channel
    manifest["version"] = locked["version"] = locked["packages"][""]["version"] = version
    package.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lock.write_text(json.dumps(locked, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    source = _SERVER_VERSION.sub(f'__version__ = "{version}"', source)
    server.write_text(
        _SERVER_CHANNEL.sub(f'__desktop_update_channel__ = "{update_channel}"', source),
        encoding="utf-8",
    )
    return version


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--version", default="", help="Optional owner-selected desktop build version"
    )
    parser.add_argument("--update-channel", default="unknown", choices=("unknown", "stable"))
    args = parser.parse_args()
    print(stage(Path(__file__).resolve().parents[2], args.version, args.update_channel))


if __name__ == "__main__":
    main()
