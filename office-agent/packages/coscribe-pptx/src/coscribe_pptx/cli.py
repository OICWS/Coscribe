"""Build a PowerPoint deck or check an existing one from the command line."""

import argparse
import json
from pathlib import Path

from .build import build_deck, check_file


def main() -> int:
    parser = argparse.ArgumentParser(prog="coscribe-pptx")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="Build and check a folder of SVG or HTML pages")
    build.add_argument("pages", type=Path)
    build.add_argument("output", type=Path)
    check = commands.add_parser("check", help="Check an existing PowerPoint deck")
    check.add_argument("deck", type=Path)
    args = parser.parse_args()

    try:
        if args.command == "build":
            report = build_deck(args.pages, args.output)
        else:
            report = check_file(args.deck)
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        return 2
    print(json.dumps(report.as_dict()))
    return 0 if report.ok else 1
