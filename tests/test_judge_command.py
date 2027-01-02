"""The commands ``judge`` and ``explain``: what they read, and what they say before the reveal."""

import json
import re
import shutil
from pathlib import Path

import pytest

from bring_the_receipts import store
from bring_the_receipts.cli import main
from bring_the_receipts.documents import BANK_PDF, REPLACED_BY_PDF
from bring_the_receipts.generator import generate
from bring_the_receipts.models import DocumentKind, ErrorType, Size

ANSWERS = ("answers.json", "salt.txt")


@pytest.fixture(params=["csv", "pdf"])
def case_id(request, tmp_path, monkeypatch):
    """A practice case. The judge does not open the PDF files, so these are not real ones."""
    monkeypatch.setattr(store, "_draw", lambda case, seed: {BANK_PDF: b"%PDF"})
    return store.create(tmp_path, Size.SMALL, "judge", pdf=request.param == "pdf")


@pytest.fixture
def answers(case_id):
    return generate("judge", Size.SMALL, case_id).answers


def write(case_id, *accusations, path="accusations.json"):
    items = [{"type": kind, "documents": list(documents)} for kind, *documents in accusations]
    data = {"case_id": case_id, "accusations": items}
    Path(path).write_text(json.dumps(data), encoding="utf-8")
    return path


def proof(error):
    return [ref.id for ref in sorted(error.proof)]


def test_judge_without_the_answers(tmp_path, capsys, case_id, answers):
    for name in ANSWERS:
        (tmp_path / "private" / case_id / name).unlink()
    accusations = [(error.type, *proof(error)) for error in answers.errors]
    assert main(["judge", case_id, write(case_id, *accusations)]) == 0
    assert capsys.readouterr().out.count("PROVEN. ") == len(answers.errors)


def test_the_answers_are_not_even_opened(tmp_path, monkeypatch, case_id):
    opened = []
    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda path: opened.append(path) or read(path))
    assert main(["judge", case_id, write(case_id)]) == 0
    private = {path.name for path in opened if path.parent.parent.name == "private"}
    with_pdf = (tmp_path / "cases" / case_id / BANK_PDF).exists()
    assert private == (set(REPLACED_BY_PDF) if with_pdf else set())
    assert not {path.name for path in opened} & set(ANSWERS)


def test_before_the_reveal_it_does_not_say_what_is_left(capsys, case_id, answers):
    """The same output if there is one error left or all of them, but for the verdicts."""
    first, *_ = sorted(answers.errors, key=proof)
    assert main(["judge", case_id, write(case_id, (first.type, *proof(first)))]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == "The score comes when the case is revealed."
    for word in ("Score", "found", "Points", "False", " of "):
        assert word not in out.replace("Money at stake", "")
    for error in answers.errors - {first}:
        assert not any(number in out for number in proof(error) if not number.startswith("S0"))


def test_explain_waits_for_the_reveal(capsys, case_id, answers):
    assert main(["explain", case_id]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "not revealed yet" in captured.err
    assert main(["reveal", case_id]) == 0
    shutil.rmtree("private")
    capsys.readouterr()
    for language, label in (("en", "Proof: "), ("es", "Prueba: ")):
        assert main(["explain", case_id, "--lang", language]) == 0
        out = capsys.readouterr().out
        findings = (*answers.errors, *answers.traps)
        assert out.count(label) == len(findings)
        # The amounts are like the ones of the invoices: 1,725.98.
        assert re.search(r"\b\d,\d{3}\.\d\d\b", out) and not re.search(r"\d{4}\.\d\d\b", out)
        for found in findings:
            assert all(ref.id in out for ref in found.proof)


def test_the_score_of_a_revealed_case(capsys, case_id, answers):
    swapped = {ErrorType.SWAPPED_DIGITS, ErrorType.WRONG_AMOUNT}
    first, *missed = sorted(answers.errors, key=lambda error: (error.type in swapped, proof(error)))
    invoice = next(ref.id for ref in first.proof if ref.kind is DocumentKind.INVOICE)
    wrong_type = next(
        kind
        for kind in (ErrorType.WRONG_TAX, ErrorType.UNPAID_INVOICE)
        if kind not in (first.type, *first.also_accepted)
    )
    path = write(
        case_id,
        (first.type, *proof(first)),
        (wrong_type, invoice),
        # Without the proof, they are false.
        ("duplicate_invoice", invoice),
        ("wrong_tax", "S02"),
    )
    assert main(["reveal", case_id]) == 0
    capsys.readouterr()
    assert main(["judge", case_id, path, "--lang", "es"]) == 0
    out = capsys.readouterr().out
    total = sum(error.money_at_stake for error in answers.errors)
    for line in (
        f"Errores encontrados: 1 de {len(answers.errors)}",
        f"Errores sin encontrar: {len(missed)}",
        "Acusaciones falsas: 2",
        "Tipo equivocado: 1",
        "Puntos: -2 ",
        f"Dinero encontrado: {first.money_at_stake:,} de {total:,}",
    ):
        assert f"   {line}" in out
    assert out.count("      - ") == len(missed)


def test_a_case_without_accusations(capsys, case_id):
    assert main(["judge", case_id, write(case_id)]) == 0
    assert "There are no accusations." in capsys.readouterr().out


def test_a_case_of_other_people_before_the_reveal(tmp_path, capsys, case_id):
    """Without private/, the data of the PDF files is not here. The CSV files are public."""
    shutil.rmtree(tmp_path / "private")
    with_pdf = (tmp_path / "cases" / case_id / BANK_PDF).exists()
    assert main(["judge", case_id, write(case_id)]) == (1 if with_pdf else 0)
    assert ("only its author" in capsys.readouterr().err) == with_pdf


def test_a_revealed_case_that_changed(tmp_path, capsys, case_id):
    assert main(["reveal", case_id]) == 0
    path = tmp_path / "cases" / case_id / "suppliers.csv"
    path.write_bytes(path.read_bytes() + b"\n")
    for command in (["judge", case_id, write(case_id)], ["explain", case_id]):
        capsys.readouterr()
        assert main(command) == 1
        captured = capsys.readouterr()
        assert captured.out == "" and "suppliers.csv changed" in captured.err


def test_answers_of_other_rules(tmp_path, capsys, case_id):
    """The author sealed them, but they are not what the documents prove."""
    store.reveal(tmp_path, case_id)
    folder = tmp_path / "revealed" / case_id
    data = json.loads((folder / "answers.json").read_bytes())
    data["errors"].pop()
    answers = store.to_json(data)
    (folder / "answers.json").write_bytes(answers)
    seal = store.sha256((folder / "salt.txt").read_bytes() + answers)
    (tmp_path / "cases" / case_id / "seal.txt").write_text(seal, encoding="utf-8")
    for command in (["judge", case_id, write(case_id)], ["explain", case_id]):
        assert main(command) == 1
        captured = capsys.readouterr()
        assert captured.out == "" and "other answers" in captured.err


@pytest.mark.parametrize("bad", ["1/2/2025", ""])
def test_a_file_saved_by_another_program(tmp_path, capsys, monkeypatch, bad):
    """Spreadsheets change the dates."""
    case_id = store.create(tmp_path, Size.SMALL, "judge")
    path = tmp_path / "cases" / case_id / "bank.csv"
    header, first, *rest = path.read_text(encoding="utf-8").splitlines()
    number, _, *others = first.split(",")
    changed = [header, ",".join([number, bad, *others]), *rest]
    path.write_text("\n".join(changed), encoding="utf-8")
    assert main(["judge", case_id, write(case_id)]) == 1
    assert "cannot be read" in capsys.readouterr().err


def test_the_answers_are_read_as_they_were_written():
    for size in Size:
        made = generate("judge", size, f"{size}-0")
        assert store.read_answers(store.write_answers(made, "judge", False, {})) == made.answers


# The file of accusations


def test_a_file_with_the_mark_of_windows(capsys, case_id):
    path = Path(write(case_id, ("wrong_tax", "S01")))
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    assert main(["judge", case_id, str(path)]) == 0
    assert "1. Wrong tax: S01" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{", "line 1"),
        ("[]", '"accusations"'),
        ('{"case_id": "ID"}', '"accusations"'),
        ('{"case_id": "small-00000000", "accusations": []}', "is not small-"),
        ('{"accusations": []}', "is not small-"),
        ('{"case_id": "ID", "accusations": ["OP-001"]}', 'accusation 1 needs a "type"'),
        ('{"case_id": "ID", "accusations": [{"type": "x"}]}', "one of: duplicate_payment, "),
        ('{"case_id": "ID", "accusations": [{"type": []}]}', 'accusation 1 needs a "type"'),
        ('{"case_id": "ID", "accusations": [{"type": "wrong_tax"}]}', '"documents"'),
        (
            '{"case_id": "ID", "accusations": [{"type": "wrong_tax", "documents": []}]}',
            'accusation 1 needs a list of "documents"',
        ),
        (
            '{"case_id": "ID", "accusations": [{"type": "wrong_tax", "documents": "OP-001"}]}',
            'accusation 1 needs a list of "documents"',
        ),
        (
            '{"case_id": "ID", "accusations": [{"type": "wrong_tax", "documents": [1]}]}',
            "between quotes",
        ),
    ],
)
def test_a_wrong_file_of_accusations(tmp_path, capsys, content, message):
    case_id = store.create(tmp_path, Size.SMALL, "judge")
    Path("accusations.json").write_text(content.replace("ID", case_id), encoding="utf-8")
    assert main(["judge", case_id, "accusations.json"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and message in captured.err


def test_wrong_commands(tmp_path, capsys):
    case_id = store.create(tmp_path, Size.SMALL, "judge")
    for bad in (["judge", case_id, "nothing.json"], ["judge", case_id, "."]):
        assert main(bad) == 1
    assert main(["judge", "small-00000000", write("small-00000000")]) == 1
    assert main(["explain", "../private"]) == 1
    assert capsys.readouterr().out == ""
    with pytest.raises(SystemExit):
        main(["explain", case_id, "--lang", "fr"])
