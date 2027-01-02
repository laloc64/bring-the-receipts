"""Create the page of the game in web/dist/. It is only HTML, CSS, JavaScript, pictures and JSON.

Run ``python web/build.py --open`` to play it in this computer. It needs the ``[pdf]`` libraries.

It accepts only cases that are already revealed, so it never reads private/.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import webbrowser
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from bring_the_receipts import store
from bring_the_receipts.documents import BANK_PDF, credit_note_pdf, invoice_pdf
from bring_the_receipts.judge import Judge
from bring_the_receipts.models import Case
from bring_the_receipts.page import Level, envelope_data, level_data
from bring_the_receipts.phrases import LANGUAGES
from bring_the_receipts.rng import Rng

WEB = Path(__file__).parent
SOURCES = ("index.html", "icon.svg", "style.css", "texts.json", "fonts", "js")
SITE = "site.json"
BANK_PHOTO = "bank-statement"
DPI, PHOTO_SIZE, QUALITY = 132, (1092, 1544), 80
PORT = 8642  # Always the same one, because the browser saves the games of each address


def open_case(root: Path, case_id: str) -> Judge:
    """A revealed case, after checking its seal and that this judge finds the sealed answers."""
    if not (root / store.REVEALED / case_id).is_dir():
        raise store.Problem(f"{case_id} is not revealed yet, so it cannot be in the page.")
    case, answers = store.open_case(root, case_id)
    judge = Judge(case)
    if judge.findings != answers:
        raise store.Problem(f"{case_id} has other answers than the ones of this judge.")
    return judge


# The photos


def draw_photos(root: Path, case: Case, language: str, folder: Path, cover: list[str]) -> None:
    """A photo of each invoice and credit note. Only the cover shows the bank statement.

    The documents in English are the sealed ones. The others are drawn again, with the same data.
    """
    from bring_the_receipts.pdf import draw_case
    from bring_the_receipts.pdf_check import render

    sealed = root / store.CASES / case.id
    files = {}
    if language == "en" and (sealed / BANK_PDF).exists():
        files = {path.name: path.read_bytes() for path in sealed.glob("*.pdf")}
    else:
        answers = json.loads((root / store.REVEALED / case.id / store.ANSWERS).read_bytes())
        files = draw_case(case, Rng("pdf", answers["seed"]), language)
    names = {invoice.number: invoice_pdf(i) for i, invoice in enumerate(case.invoices, 1)}
    names |= {note.number: credit_note_pdf(i) for i, note in enumerate(case.credit_notes, 1)}
    if cover:
        names[BANK_PHOTO] = BANK_PDF
    folder.mkdir(parents=True)
    for number, name in names.items():
        photo = render(files[name], 0, DPI)
        if photo.size != PHOTO_SIZE:
            raise store.Problem(f"{name} has another size: {photo.size}.")
        photo.save(folder / f"{number}.jpg", quality=QUALITY, optimize=True, progressive=True)


# The data


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_bytes(text.encode("utf-8"))


def build(root: Path, settings: Path, out: Path) -> None:
    """Create the page in ``out``. If something is wrong, the page that was there stays."""
    if out.exists() and not (out / SITE).exists():
        raise store.Problem(f"{out} is not a page of this game. Nothing was changed.")
    site = json.loads(settings.read_text(encoding="utf-8"))
    levels, cover = site["levels"], site["cover"]
    judges = {
        case_id: open_case(root, case_id)
        for case_id in {*(level["case"] for level in levels.values()), cover["case"]}
    }

    new = out.with_name(f"{out.name}.new")
    shutil.rmtree(new, ignore_errors=True)
    for name in SOURCES:
        copy = shutil.copytree if (WEB / name).is_dir() else shutil.copyfile
        (new / name).parent.mkdir(parents=True, exist_ok=True)
        copy(WEB / name, new / name)
    for name, level in levels.items():
        judge, seal = judges[level["case"]], read_seal(root, level["case"])
        write_json(
            new / "levels" / f"{name}.json", {**level_data(judge, Level(name)), "seal": seal}
        )
    for case_id, judge in judges.items():
        write_json(new / store.CASES / case_id / "envelope.json", envelope_data(judge))
        for name in (store.ANSWERS, store.SALT):
            content = (root / store.REVEALED / case_id / name).read_bytes()
            (new / store.CASES / case_id / name).write_bytes(content)
    with ProcessPoolExecutor() as pool:
        photos = [
            pool.submit(
                draw_photos,
                root,
                judge.case,
                language,
                new / store.CASES / case_id / language,
                cover["invoices"] if case_id == cover["case"] else [],
            )
            for case_id, judge in judges.items()
            for language in LANGUAGES
        ]
        for photo in photos:
            photo.result()
    write_json(
        new / SITE,
        {
            "address": site["address"],
            "offer": site["offer"],
            "levels": {
                name: {
                    "invoices": len(judges[level["case"]].case.invoices),
                    "seal": read_seal(root, level["case"]),
                    "seal_link": f"{site['repository']}/commit/{level['seal_commit']}",
                }
                for name, level in levels.items()
            },
            "cover": {
                language: [
                    f"{store.CASES}/{cover['case']}/{language}/{name}.jpg"
                    for name in (BANK_PHOTO, *cover["invoices"])
                ]
                for language in LANGUAGES
            },
        },
    )
    shutil.rmtree(out, ignore_errors=True)
    new.rename(out)


def read_seal(root: Path, case_id: str) -> str:
    return (root / store.CASES / case_id / store.SEAL).read_text(encoding="utf-8").strip()


# To play in this computer


class Handler(SimpleHTTPRequestHandler):
    # Windows can say other types, and then the browser refuses the JavaScript.
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".css": "text/css",
        ".html": "text/html",
        ".jpg": "image/jpeg",
        ".js": "text/javascript",
        ".json": "application/json",
        ".svg": "image/svg+xml",
        ".txt": "text/plain",
        ".woff2": "font/woff2",
    }

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *_: object) -> None:
        pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # In Windows, two programs would share the port


def serve(out: Path) -> None:
    handler = partial(Handler, directory=str(out))
    try:
        server = Server(("127.0.0.1", PORT), handler)
    except OSError:  # Something else is using that port
        server = Server(("127.0.0.1", 0), handler)
    address = f"http://127.0.0.1:{server.server_port}/"
    print(f"Play in {address}\nTo stop, press Ctrl+C.", flush=True)
    webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the page of the game.")
    parser.add_argument("--open", action="store_true", help="play it in this computer")
    parser.add_argument(
        "--folder", type=Path, default=WEB.parent, help="where cases/ and revealed/ are"
    )
    parser.add_argument("--settings", type=Path, default=WEB / SITE, help="default: web/site.json")
    parser.add_argument("--out", type=Path, default=WEB / "dist", help="default: web/dist")
    args = parser.parse_args()
    try:
        build(args.folder, args.settings, args.out)
    except store.Problem as problem:
        print(problem, file=sys.stderr)
        return 1
    except ModuleNotFoundError as error:
        print(f'The page needs {error.name}: pip install -e ".[pdf]"', file=sys.stderr)
        return 1
    print(f"Page: {args.out}")
    if args.open:
        serve(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
