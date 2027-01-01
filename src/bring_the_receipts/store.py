"""Saves the cases and their answers, and proves that the answers did not change.

- ``cases/ID/``: the documents and ``seal.txt``, the SHA-256 of the salt and the answers.
- ``private/ID/``: ``answers.json`` and ``salt.txt``. Git ignores this folder.
- ``revealed/ID/``: a copy of the private files, when the case ends.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from pathlib import Path

from bring_the_receipts.documents import to_json, write_case
from bring_the_receipts.generator import GENERATOR_VERSION, Generated, generate
from bring_the_receipts.models import Ref, Size

CASES, PRIVATE, REVEALED = "cases", "private", "revealed"
SEAL, ANSWERS, SALT = "seal.txt", "answers.json", "salt.txt"
CASE_ID = re.compile(r"(small|large)-[0-9a-f]{8}")


class Problem(Exception):
    """Something that the user has to know. It never has the seed or the answers."""


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _refs(refs: frozenset[Ref]) -> list[dict[str, str]]:
    return [{"document": ref.kind, "id": ref.id} for ref in sorted(refs)]


def write_answers(made: Generated, seed: str, clean: bool, documents: dict[str, bytes]) -> bytes:
    case, answers = made.case, made.answers
    errors = sorted(answers.errors, key=lambda e: (e.type, sorted(e.proof)))
    traps = sorted(answers.traps, key=lambda t: (t.type, sorted(t.proof)))
    return to_json(
        {
            "case_id": case.id,
            "generator_version": case.generator_version,
            "seed": seed,
            "options": {"size": case.size, "clean": clean, "sealed": case.sealed},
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
            "documents_sha256": {name: sha256(documents[name]) for name in sorted(documents)},
        }
    )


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


def create(root: Path, size: Size, seed: str | None, *, clean: bool = False) -> str:
    """Create a case and return its name. Without a seed, the case is sealed."""
    sealed = seed is None
    if seed is None:
        seed = secrets.token_hex(32)
        name, salt = secrets.token_hex(4), secrets.token_hex(32)
    else:
        key = f"{GENERATOR_VERSION}\n{size}\n{clean}\n{seed}"
        name, salt = sha256(f"name\n{key}".encode())[:8], sha256(f"salt\n{key}".encode())
    case_id = f"{size}-{name}"
    for folder in (CASES, PRIVATE, REVEALED):
        if (root / folder / case_id).exists():
            raise Problem(f"{folder}/{case_id} already exists. Nothing was changed.")

    made = generate(seed, size, case_id, clean=clean, sealed=sealed)
    documents = write_case(made.case)
    answers = write_answers(made, seed, clean, documents)
    salt_file = f"{salt}\n".encode()
    seal = f"{sha256(salt_file + answers)}\n".encode()
    _write(root / PRIVATE / case_id, {ANSWERS: answers, SALT: salt_file})
    _write(root / CASES / case_id, {**documents, SEAL: seal})
    return case_id


def _check_seal(root: Path, case_id: str, folder: str) -> tuple[bytes, bytes]:
    """Check the answers of ``folder`` against the case, and return them with their salt."""
    case_folder = root / CASES / case_id
    answers = _read(root / folder / case_id / ANSWERS)
    salt = _read(root / folder / case_id / SALT)
    if sha256(salt + answers) != _read(case_folder / SEAL).decode("utf-8", "replace").strip():
        raise Problem("The answers or the salt are not the ones that were sealed.")
    hashes = json.loads(answers)["documents_sha256"]
    found = {path.name for path in case_folder.iterdir()} - {SEAL}
    if found != set(hashes):
        raise Problem(f"The case has other files: {', '.join(sorted(found ^ set(hashes)))}.")
    for name, expected in hashes.items():
        if sha256(_read(case_folder / name)) != expected:
            raise Problem(f"{name} changed after the case was created.")
    return answers, salt


def reveal(root: Path, case_id: str) -> Path:
    """Publish the answers and the salt, only if they are the sealed ones."""
    _check_id(case_id)
    target = root / REVEALED / case_id
    if target.exists():
        raise Problem(f"{REVEALED}/{case_id} already exists. Nothing was changed.")
    answers, salt = _check_seal(root, case_id, PRIVATE)
    _write(target, {ANSWERS: answers, SALT: salt})
    return target


def verify(root: Path, case_id: str) -> None:
    """Check a revealed case without private/, and create it again from its seed."""
    _check_id(case_id)
    answers, _ = _check_seal(root, case_id, REVEALED)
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
    for name, content in documents.items():
        if _read(root / CASES / case_id / name) != content:
            raise Problem(f"The seal is right, but the seed creates another {name}.")
    if write_answers(made, data["seed"], clean, documents) != answers:
        raise Problem("The seal is right, but the seed creates other answers.")
