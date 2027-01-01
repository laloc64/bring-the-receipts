"""The command ``receipts``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from bring_the_receipts import store
from bring_the_receipts.models import Size


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="receipts", description="Create accounting cases with hidden errors."
    )
    parser.add_argument(
        "--folder", type=Path, default=Path("."), help="where cases/ is (default: this folder)"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="create a case")
    origin = new.add_mutually_exclusive_group(required=True)
    origin.add_argument("--seed", help="any text: the same seed creates the same files")
    origin.add_argument("--sealed", action="store_true", help="use a secret random seed")
    new.add_argument("--size", type=Size, choices=list(Size), default=Size.SMALL)
    new.add_argument("--clean", action="store_true", help="hide traps, but no errors")
    new.add_argument(
        "--pdf", action="store_true", help="invoices and bank statement in PDF (needs [pdf])"
    )

    for name, text in (
        ("reveal", "publish the answers of a case and check its seal"),
        ("verify", "check a revealed case and create it again from its seed"),
    ):
        commands.add_parser(name, help=text).add_argument("case", help="such as small-0123abcd")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    root = args.folder
    try:
        if args.command == "new":
            case_id = store.create(root, args.size, args.seed, clean=args.clean, pdf=args.pdf)
            print(f"Case: {root / store.CASES / case_id}")
            print(f"Its answers are in {store.PRIVATE}/. Do not open them before you play.")
        elif args.command == "reveal":
            print(f"The seal is right. Answers: {store.reveal(root, args.case)}")
        else:
            has_pdf = store.verify(root, args.case)
            print("The seal is right, and the seed creates exactly the same case and answers.")
            if has_pdf:
                print("The PDF files are the sealed ones. They were not created again.")
    except store.Problem as problem:
        print(problem, file=sys.stderr)
        return 1
    return 0
