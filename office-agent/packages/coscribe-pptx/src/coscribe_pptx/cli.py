"""Build, check, inspect or edit PowerPoint files from the command line."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from ._output import publish_copy
from .build import build_deck, check_file
from .editing import MAX_ASSET_BYTES, EditOperation, edit_deck
from .inspection import MAX_DECK_BYTES, inspect_deck


def _read(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{path.name} exceeds {limit} bytes")
    return data


def _operations(path: Path) -> list[EditOperation]:
    batch = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(batch, list) or not batch:
        raise ValueError("Expected a non-empty JSON array of operations")
    operations = []
    for item in batch:
        if not isinstance(item, dict):
            raise ValueError("Expected an operation object")
        action = item.get("action")
        fields = {"slide_id", "action"}
        if action == "picture":
            fields.add("image")
        elif action in ("text", "fill", "delete"):
            fields.add("shape_id")
            if action != "delete":
                fields.add("value")
        else:
            raise ValueError("Unknown edit action")
        if set(item) != fields or not isinstance(item.get("value", ""), str):
            raise ValueError(f"Invalid fields for {action}")
        if action == "picture":
            item["image"] = _read(path.parent / item["image"], MAX_ASSET_BYTES)
        operations.append(EditOperation(**item))
    return operations


def _edit(args: argparse.Namespace) -> None:
    if args.output.suffix.lower() != ".pptx":
        raise ValueError("Choose a new .pptx file")
    data = _read(args.deck, MAX_DECK_BYTES)
    result = edit_deck(data, args.revision, _operations(args.operations))
    if _read(args.deck, MAX_DECK_BYTES) != data:
        raise ValueError("Source changed during editing")
    publish_copy(args.output, result.data)
    print(
        json.dumps(
            {
                "ok": True,
                "path": str(args.output),
                "revision": result.revision,
                "affected": result.affected,
                "changed_members": result.changed_members,
                "diagnostics": result.diagnostics,
            }
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(prog="coscribe-pptx")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="Build and check a folder of SVG or HTML pages")
    build.add_argument("pages", type=Path)
    build.add_argument("output", type=Path)
    check = commands.add_parser("check", help="Check an existing PowerPoint deck")
    check.add_argument("deck", type=Path)
    inspect = commands.add_parser("inspect", help="List slide and shape IDs and permitted edits")
    inspect.add_argument("deck", type=Path)
    edit = commands.add_parser("edit", help="Apply a JSON batch to a new .pptx file")
    edit.add_argument("deck", type=Path)
    edit.add_argument("output", type=Path)
    edit.add_argument("--revision", required=True, help="SHA-256 from inspect")
    edit.add_argument("--operations", required=True, type=Path, help="UTF-8 JSON file")
    args = parser.parse_args()

    try:
        if args.command == "inspect":
            snapshot = inspect_deck(_read(args.deck, MAX_DECK_BYTES))
            print(json.dumps({"ok": True, **asdict(snapshot)}))
            return 0
        if args.command == "edit":
            _edit(args)
            return 0
        if args.command == "build":
            report = build_deck(args.pages, args.output)
        else:
            report = check_file(args.deck)
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        return 2
    print(json.dumps(report.as_dict()))
    return 0 if report.ok else 1
