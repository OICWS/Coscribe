"""Build or check a Dashboard without the app."""

import argparse
import json
from pathlib import Path

from . import build_dashboard, check_dashboard


def main() -> int:
    parser = argparse.ArgumentParser(prog="coscribe-dashboard")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Check a Dashboard page and its data")
    check.add_argument("page", type=Path)
    build = commands.add_parser("build", help="Check and write one offline HTML file")
    build.add_argument("page", type=Path)
    build.add_argument("-o", "--output", type=Path, help="New file (default: <name>.offline.html)")
    args = parser.parse_args()
    if args.command == "build":
        report = build_dashboard(args.page, args.output)
    else:
        report = check_dashboard(args.page)
    print(json.dumps(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
