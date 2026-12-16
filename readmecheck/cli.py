import argparse
import json
import os
import sys

from . import __version__
from .check import check_readme, find_readme


def build_parser():
    parser = argparse.ArgumentParser(
        prog="readmecheck",
        description="Check a README's links, file paths and commands against the repo it sits in.",
    )
    parser.add_argument("repo", nargs="?", default=".", help="repository folder (default: current folder)")
    parser.add_argument("--readme", help="README file to check (default: README.md in the repo)")
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="TEXT",
        help="skip any link or path containing TEXT (repeatable), e.g. --ignore dist/",
    )
    parser.add_argument(
        "--no-gitignore",
        action="store_true",
        help="do not skip links and paths that match the repo's .gitignore",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--version", action="version", version=f"readmecheck {__version__}")
    return parser


def main(argv=None, out=None):
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    repo = os.path.abspath(args.repo)
    if not os.path.isdir(repo):
        print(f"readmecheck: not a folder: {args.repo}", file=sys.stderr)
        return 2
    readme = find_readme(repo, args.readme)
    if not readme:
        print("readmecheck: no README found", file=sys.stderr)
        return 2

    report = check_readme(repo, readme, ignore=args.ignore, use_gitignore=not args.no_gitignore)

    if args.json:
        payload = {
            "readme": report.readme,
            "checked": report.checked,
            "problems": [p.__dict__ for p in report.problems],
        }
        print(json.dumps(payload, indent=2), file=out)
    else:
        print(f"{report.readme}: {report.checked} checks", file=out)
        for p in report.problems:
            print(f"  line {p.line}: [{p.kind}] {p.text}  ->  {p.message}", file=out)
        if report.problems:
            print(f"{len(report.problems)} problem(s) found", file=out)
        else:
            print("No problems found", file=out)
    return 1 if report.problems else 0
