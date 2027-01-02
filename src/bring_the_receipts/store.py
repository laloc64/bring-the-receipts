"""Saves the cases and their answers, and proves that the answers did not change.

- ``cases/ID/``: the documents and ``seal.txt``, the SHA-256 of the salt and the answers.
- ``private/ID/``: ``answers.json`` and ``salt.txt``. Git ignores this folder. If the documents are
  PDF files, it also has the CSV files with their data.
- ``revealed/ID/``: a copy of the private files, when the case ends.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from decimal import Decimal
from pathlib import Path

from bring_the_receipts.documents import (
    BANK_PDF,
    DATA_FILES,
    REPLACED_BY_PDF,
    pdf_names,
    read_accusations,
    read_case,
    to_json,
    write_case,
)
from bring_the_receipts.generator import GENERATOR_VERSION, Generated, generate
from bring_the_receipts.models import (
    Accusation,
    Case,
    DocumentKind,
    Error,
    ErrorType,
    Findings,
    Ref,
    Size,
    Trap,
    TrapType,
)
from bring_the_receipts.rng import Rng

CASES, PRIVATE, REVEALED = "cases", "private", "revealed"
SEAL, ANSWERS, SALT = "seal.txt", "answers.json", "salt.txt"
CASE_ID = re.compile(rf"({'|'.join(Size)})-[0-9a-f]{{8}}")


class Problem(Exception):
    """Something that the user has to know. It never has the seed or the answers."""


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _refs(refs: frozenset[Ref]) -> list[dict[str, str]]:
    return [{"document": ref.kind, "id": ref.id} for ref in sorted(refs)]


def _hashes(files: dict[str, bytes]) -> dict[str, str]:
    return {name: sha256(files[name]) for name in sorted(files)}


def write_answers(
    made: Generated,
    seed: str,
    clean: bool,
    documents: dict[str, str],
    private: dict[str, str] | None = None,
) -> bytes:
    """``documents`` and ``private`` have the SHA-256 of each file.

    ``private`` is only for a case with PDF files: the others are still written as before.
    """
    case, answers = made.case, made.answers
    errors = sorted(answers.errors, key=lambda e: (e.type, sorted(e.proof)))
    traps = sorted(answers.traps, key=lambda t: (t.type, sorted(t.proof)))
    options = {"size": case.size, "clean": clean, "sealed": case.sealed}
    if private is not None:
        options["pdf"] = True
    data = {
        "case_id": case.id,
        "generator_version": case.generator_version,
        "seed": seed,
        "options": options,
        "errors": [
            {
                "type": error.type,
                "also_accepted": list(error.also_accepted),
                "proof": _refs(error.proof),
                "point_at_any_of": _refs(error.point_at),
                "money_at_stake": str(error.money_at_stake),
            }
            for error in errors
        ],
        "traps": [{"type": trap.type, "proof": _refs(trap.proof)} for trap in traps],
        "documents_sha256": documents,
    }
    if private is not None:
        data["private_sha256"] = private
    return to_json(data)


def read_answers(content: bytes) -> Findings:
    """Read the errors and the traps of ``answers.json`` again."""
    data = json.loads(content)

    def refs(found: list[dict[str, str]]) -> frozenset[Ref]:
        return frozenset(Ref(DocumentKind(ref["document"]), ref["id"]) for ref in found)

    return Findings(
        frozenset(
            Error(
                ErrorType(error["type"]),
                refs(error["proof"]),
                refs(error["point_at_any_of"]),
                Decimal(error["money_at_stake"]),
            )
            for error in data["errors"]
        ),
        frozenset(Trap(TrapType(trap["type"]), refs(trap["proof"])) for trap in data["traps"]),
    )


def _draw(case: Case, seed: str) -> dict[str, bytes]:
    try:
        from bring_the_receipts.pdf import draw_case
        from bring_the_receipts.pdf_check import Unreadable
    except ModuleNotFoundError as error:
        raise Problem(
            f"The PDF files need {error.name}. Install them with: "
            'pip install "bring-the-receipts[pdf]", or use: uv run --extra pdf receipts ...'
        ) from None
    # Other random choices than the ones of the case, so the same seed gives the same data.
    try:
        return draw_case(case, Rng("pdf", seed))
    except Unreadable as error:
        raise Problem(f"A document could not be read, so nothing was saved: {error}.") from None


def _write(folder: Path, files: dict[str, bytes]) -> None:
    folder.mkdir(parents=True)
    for name, content in files.items():
        (folder / name).write_bytes(content)


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        raise Problem(f"{path} does not exist.") from None


def _check_id(case_id: str) -> str:
    if not CASE_ID.fullmatch(case_id):
        raise Problem(f"{case_id} is not the name of a case, such as small-0123abcd.")
    return case_id


def create(
    root: Path, size: Size, seed: str | None, *, clean: bool = False, pdf: bool = False
) -> str:
    """Create a case and return its name. Without a seed, the case is sealed."""
    sealed = seed is None
    if seed is None:
        seed = secrets.token_hex(32)
        name, salt = secrets.token_hex(4), secrets.token_hex(32)
    else:
        key = f"{GENERATOR_VERSION}\n{size}\n{clean}\n{seed}" + ("\npdf" if pdf else "")
        name, salt = sha256(f"name\n{key}".encode())[:8], sha256(f"salt\n{key}".encode())
    case_id = f"{size}-{name}"
    for folder in (CASES, PRIVATE, REVEALED):
        if (root / folder / case_id).exists():
            raise Problem(f"{folder}/{case_id} already exists. Nothing was changed.")

    made = generate(seed, size, case_id, clean=clean, sealed=sealed)
    documents = write_case(made.case)
    secret = {}
    if pdf:
        secret = {name: documents.pop(name) for name in REPLACED_BY_PDF}
        documents |= _draw(made.case, seed)
    answers = write_answers(made, seed, clean, _hashes(documents), _hashes(secret) if pdf else None)
    salt_file = f"{salt}\n".encode()
    seal = f"{sha256(salt_file + answers)}\n".encode()
    _write(root / PRIVATE / case_id, {ANSWERS: answers, SALT: salt_file, **secret})
    _write(root / CASES / case_id, {**documents, SEAL: seal})
    return case_id


def _check_seal(root: Path, case_id: str, folder: str) -> dict[str, bytes]:
    """Check the answers of ``folder`` against the case, and return its files."""
    case_folder = root / CASES / case_id
    answers = _read(root / folder / case_id / ANSWERS)
    salt = _read(root / folder / case_id / SALT)
    if sha256(salt + answers) != _read(case_folder / SEAL).decode("utf-8", "replace").strip():
        raise Problem("The answers or the salt are not the ones that were sealed.")
    data = json.loads(answers)
    hashes = data["documents_sha256"]
    found = {path.name for path in case_folder.iterdir()} - {SEAL}
    if found != set(hashes):
        raise Problem(f"The case has other files: {', '.join(sorted(found ^ set(hashes)))}.")
    for name, expected in hashes.items():
        if sha256(_read(case_folder / name)) != expected:
            raise Problem(f"{name} changed after the case was created.")
    files = {ANSWERS: answers, SALT: salt}
    if data["options"].get("pdf"):
        if set(data["private_sha256"]) != set(REPLACED_BY_PDF):
            raise Problem("The answers do not have the data of the PDF files.")
        for name, expected in data["private_sha256"].items():
            files[name] = _read(root / folder / case_id / name)
            if sha256(files[name]) != expected:
                raise Problem(f"{name} changed after the case was created.")
    return files


def reveal(root: Path, case_id: str) -> Path:
    """Publish the answers and the salt, only if they are the sealed ones."""
    _check_id(case_id)
    target = root / REVEALED / case_id
    if target.exists():
        raise Problem(f"{REVEALED}/{case_id} already exists. Nothing was changed.")
    _write(target, _check_seal(root, case_id, PRIVATE))
    return target


def verify(root: Path, case_id: str) -> bool:
    """Check a revealed case without private/, and create it again from its seed.

    Other systems compress the PDF files in another way, so they are not created again: only their
    names and their SHA-256 are checked. Returns whether the case has them.
    """
    _check_id(case_id)
    files = _check_seal(root, case_id, REVEALED)
    answers = files[ANSWERS]
    data = json.loads(answers)
    if data["generator_version"] != GENERATOR_VERSION:
        raise Problem(
            f"The seal is right, but the case comes from version {data['generator_version']} of "
            f"the generator and this one is {GENERATOR_VERSION}, so it cannot be created again."
        )
    options = data["options"]
    clean = options["clean"]
    made = generate(
        data["seed"], Size(options["size"]), case_id, clean=clean, sealed=options["sealed"]
    )
    documents = write_case(made.case)
    sealed_hashes, private = data["documents_sha256"], None
    hashes = _hashes(documents)
    if options.get("pdf"):
        private = {name: hashes.pop(name) for name in REPLACED_BY_PDF}
        drawn = set(sealed_hashes) - set(hashes)
        if drawn != pdf_names(made.case):
            raise Problem("The seal is right, but the seed creates other PDF files.")
        hashes = dict(sorted((hashes | {name: sealed_hashes[name] for name in drawn}).items()))
    for name, content in documents.items():
        found = files[name] if name in files else _read(root / CASES / case_id / name)
        if found != content:
            raise Problem(f"The seal is right, but the seed creates another {name}.")
    if write_answers(made, data["seed"], clean, hashes, private) != answers:
        raise Problem("The seal is right, but the seed creates other answers.")
    return private is not None


def open_case(root: Path, case_id: str) -> tuple[Case, Findings | None]:
    """Read the data of a case, and its answers only if they are revealed.

    Before that, this takes from private/ only the data of the PDF files, never the answers. So it
    cannot know if someone changed that data: their SHA-256 are with the answers.
    """
    _check_id(case_id)
    answers, folder = None, PRIVATE
    if (root / REVEALED / case_id).exists():
        answers, folder = read_answers(_check_seal(root, case_id, REVEALED)[ANSWERS]), REVEALED
    public, data = root / CASES / case_id, root / folder / case_id
    replaced = REPLACED_BY_PDF if (public / BANK_PDF).exists() else ()
    if replaced and not data.exists():
        raise Problem(
            f"{case_id} has PDF files, and their data is not here. Before it is revealed, only "
            "its author can judge it."
        )
    files = {name: _read((data if name in replaced else public) / name) for name in DATA_FILES}
    try:
        return read_case(files), answers
    except (ArithmeticError, LookupError, TypeError, ValueError):
        raise Problem(
            f"The files of {case_id} cannot be read. Did another program save them?"
        ) from None


def open_accusations(path: Path, case_id: str) -> list[Accusation]:
    try:
        accused, accusations = read_accusations(_read(path))
    except (OSError, ValueError) as error:
        raise Problem(f"{path} cannot be read: {error}.") from None
    if accused != case_id:
        raise Problem(f'The "case_id" of {path} is not {case_id}.')
    return accusations
