import argparse
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .discover import scan_repo
from .report import render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="modelfit",
        description="Report what changing Claude models in a repo would involve. Works offline.",
    )
    parser.add_argument("path", nargs="?", default=".", help="repository to scan")
    parser.add_argument("-o", "--output", help="write the report to a file")
    parser.add_argument(
        "--detailed", action="store_true", help="explain each finding and how to fix and test it"
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"modelfit: not a directory: {args.path}", file=sys.stderr)
        return 2
    text = render(scan_repo(root), root.name, date.today(), args.detailed)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"Report written to {args.output}")
    else:
        print(text, end="")
    return 0
