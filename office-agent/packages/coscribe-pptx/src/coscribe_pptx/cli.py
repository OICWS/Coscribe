"""Build, check, inspect or edit PowerPoint files from the command line."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .build import build_deck, check_file
from .editing import EditOperation
from .file_edit import edit_copy, inspect_file, read_picture
from .geometry import Bounds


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
        if action in ("picture", "replace_picture"):
            fields.add("image")
            if action == "replace_picture":
                fields.add("shape_id")
        elif action == "bounds":
            fields.update(("shape_id", "bounds_emu"))
            item["bounds_emu"] = Bounds(**item["bounds_emu"])
        elif action == "cell":
            fields.update(("shape_id", "row", "col", "value"))
        elif action in ("text", "fill", "delete"):
            fields.add("shape_id")
            if action != "delete":
                fields.add("value")
        else:
            raise ValueError("Unknown edit action")
        if set(item) != fields or not isinstance(item.get("value", ""), str):
            raise ValueError(f"Invalid fields for {action}")
        if action in ("picture", "replace_picture"):
            item["image"] = read_picture(path.parent / item["image"])
        operations.append(EditOperation(**item))
    return operations


def _edit(args: argparse.Namespace) -> None:
    result = edit_copy(args.deck, args.output, args.revision, _operations(args.operations))
    print(
        json.dumps(
            {
                "ok": True,
                "path": str(args.output),
                "revision": result.revision,
                "affected": result.affected,
                "changed_members": result.changed_members,
                "diagnostics": result.diagnostics,
                "receipt": result.receipt,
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
            snapshot = inspect_file(args.deck)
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
