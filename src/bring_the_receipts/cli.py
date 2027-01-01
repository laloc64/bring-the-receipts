"""The command ``receipts``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from bring_the_receipts import store
from bring_the_receipts.judge import Judge
from bring_the_receipts.models import Findings, Size
from bring_the_receipts.phrases import LANGUAGES
from bring_the_receipts.report import explained, judged


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="receipts", description="Accounting cases with hidden errors, and their judge."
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
        ("judge", "say if the documents of a case prove some accusations"),
        ("explain", "tell every error and every trap of a revealed case"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("case", help="such as small-0123abcd")
        if name == "judge":
            command.add_argument("accusations", type=Path, help="a JSON file: see the README")
        if name in ("judge", "explain"):
            command.add_argument("--lang", choices=LANGUAGES, default="en", help="default: en")
    return parser


def _open(root: Path, case_id: str) -> tuple[Judge, Findings | None]:
    case, answers = store.open_case(root, case_id)
    judge = Judge(case)
    if answers is not None and judge.findings != answers:
        raise store.Problem(f"{case_id} has other answers than the ones of this judge.")
    return judge, answers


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
        elif args.command == "judge":
            judge, answers = _open(root, args.case)
            accusations = store.open_accusations(args.accusations, args.case)
            print(*judged(judge, accusations, answers, args.lang), sep="\n")
        elif args.command == "explain":
            judge, answers = _open(root, args.case)
            if answers is None:
                raise store.Problem(f"{args.case} is not revealed yet.")
            print(*explained(judge, answers, args.lang), sep="\n")
        else:
            has_pdf = store.verify(root, args.case)
            print("The seal is right, and the seed creates exactly the same case and answers.")
            if has_pdf:
                print("The PDF files are the sealed ones. They were not created again.")
    except store.Problem as problem:
        print(problem, file=sys.stderr)
        return 1
    return 0
