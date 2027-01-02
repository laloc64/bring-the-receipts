"""A whole case with PDF files: what is public, what is private, and how it is checked."""

import json
import re
import shutil
import sys

import pytest

from bring_the_receipts import store
from bring_the_receipts.cli import main
from bring_the_receipts.documents import REPLACED_BY_PDF, read_case, write_case
from bring_the_receipts.generator import generate
from bring_the_receipts.models import Size
from bring_the_receipts.rng import Rng

pytest.importorskip("reportlab")
pytest.importorskip("PIL")
pypdfium2 = pytest.importorskip("pypdfium2")

from bring_the_receipts import pdf  # noqa: E402
from bring_the_receipts.pdf_check import Unreadable  # noqa: E402


def texts_of(content):
    with pypdfium2.PdfDocument(content) as document:
        return [page.get_textpage().get_text_range() for page in document]


@pytest.fixture(scope="module")
def practice(tmp_path_factory):
    root = tmp_path_factory.mktemp("practice")
    case_id = store.create(root, Size.SMALL, "pdf", pdf=True)
    return root, case_id


@pytest.fixture
def copied(practice, tmp_path):
    """A copy that a test can change."""
    root, case_id = practice
    shutil.copytree(root, tmp_path, dirs_exist_ok=True)
    return tmp_path, case_id


def data_of(root, case_id):
    """The case, from its public files and its private CSV files."""
    public, private = root / "cases" / case_id, root / "private" / case_id
    files = {name: (public / name).read_bytes() for name in ("case.json", "suppliers.csv")}
    return read_case(files | {name: (private / name).read_bytes() for name in REPLACED_BY_PDF})


def test_the_folder_of_the_case(practice):
    root, case_id = practice
    case = data_of(root, case_id)
    names = {path.name for path in (root / "cases" / case_id).iterdir()}
    invoices = {f"invoice-{i:03}.pdf" for i in range(1, len(case.invoices) + 1)}
    notes = {f"credit-note-{i:03}.pdf" for i in range(1, len(case.credit_notes) + 1)}
    others = {"bank-statement.pdf", "suppliers.csv", "case.json", "seal.txt"}
    assert names == invoices | notes | others
    private = {path.name for path in (root / "private" / case_id).iterdir()}
    assert private == {"answers.json", "salt.txt", *REPLACED_BY_PDF}


def test_the_files_are_in_the_order_of_their_dates(practice):
    root, case_id = practice
    case = data_of(root, case_id)
    assert [i.issue_date for i in case.invoices] == sorted(i.issue_date for i in case.invoices)
    scanned = []
    for i, made in enumerate(case.invoices, 1):
        content = (root / "cases" / case_id / f"invoice-{i:03}.pdf").read_bytes()
        (text,) = texts_of(content)
        if not text:
            scanned.append(len(content))
            continue
        assert made.number in text and made.supplier_name in text
        assert "Fictional document" in text
    assert len(scanned) == (len(case.invoices) + 2) // 4
    assert all(100_000 < size < 400_000 for size in scanned)


def test_the_bank_statement(practice):
    root, case_id = practice
    case = data_of(root, case_id)
    pages = texts_of((root / "cases" / case_id / "bank-statement.pdf").read_bytes())
    assert len(pages) >= 2
    rows = []
    for i, page in enumerate(pages, 1):
        assert "Wrenhollow Bank" in page and f"Page {i} of {len(pages)}" in page
        assert "Fictional document" in page
        rows += re.findall(r"OP-\d{3}", page)
    assert rows == [m.operation_number for m in case.bank]
    for before, after in zip(pages, pages[1:], strict=False):
        carried = re.search(r"Balance carried forward\s+([\d,.]+)", before)
        brought = re.search(r"Balance brought forward\s+([\d,.]+)", after)
        assert carried[1] == brought[1]
    assert f"{case.bank[-1].balance:,.2f}" in pages[-1]


def test_a_tiny_case(tmp_path):
    """Six invoices, and a bank statement of only one page."""
    case_id = store.create(tmp_path, Size.TINY, "pdf", pdf=True)
    names = {path.name for path in (tmp_path / "cases" / case_id).glob("*.pdf")}
    assert names == {"bank-statement.pdf", *(f"invoice-{i:03}.pdf" for i in range(1, 7))}
    for seed in range(40):
        case = generate(str(seed), Size.TINY, "tiny-0").case
        for language, title in (("en", "Page 1 of 1"), ("es", "Página 1 de 1")):
            (page,) = texts_of(pdf.draw_statement(case, language))
            assert title in page
            assert re.findall(r"OP-\d{3}", page) == [m.operation_number for m in case.bank]


def test_the_same_case_in_spanish(practice):
    """The page shows the sealed documents, or others with the same data and the same look."""
    root, case_id = practice
    case = data_of(root, case_id)
    english, other = (pdf.draw_case(case, Rng("pdf", "pdf"), name) for name in ("en", "es"))
    sealed = (root / "cases" / case_id).glob("*.pdf")
    assert english == {path.name: path.read_bytes() for path in sealed}
    assert other.keys() == english.keys()
    values = re.compile(r"FAKE[-\w]+|[A-Z]{2,3}-\d+|[\d,]+\.\d\d")
    for name, content in english.items():
        one, two = ("\n".join(texts_of(content)) for content in (content, other[name]))
        assert bool(one) == bool(two)  # The same ones are scanned
        assert sorted(values.findall(one)) == sorted(values.findall(two))
        assert not two or ("Documento ficticio" in two and "Fictional document" not in two)


def test_every_document_has_the_same_metadata(practice):
    root, case_id = practice
    seen = []
    for path in (root / "cases" / case_id).glob("*.pdf"):
        with pypdfium2.PdfDocument(path.read_bytes()) as document:
            seen.append(document.get_metadata_dict())
    assert len(seen) > 14
    assert all(metadata == seen[0] for metadata in seen)
    assert str(seen[0]["CreationDate"]).startswith("D:20000101")


def test_the_look_does_not_depend_on_what_is_hidden():
    """The same choices for another month, with other errors: the same invoices are scanned."""
    cases = [generate(str(seed), Size.SMALL, "small-0").case for seed in range(30)]
    first = cases[0]
    other = next(c for c in cases[1:] if len(c.invoices) == len(first.invoices))

    def scanned(case):
        files = pdf.draw_case(case, Rng("same"))
        return [name for name, content in files.items() if not any(texts_of(content))]

    assert scanned(first) == scanned(other) != []


def test_the_same_data_with_and_without_pdf(practice):
    root, case_id = practice
    with_pdf = data_of(root, case_id)
    without = generate("pdf", Size.SMALL, case_id).case
    assert with_pdf == without
    assert write_case(with_pdf) == write_case(without)


def test_reveal_and_verify_a_case_with_pdf(copied, capsys, monkeypatch):
    root, case_id = copied
    folder = ["--folder", str(root)]
    assert main([*folder, "reveal", case_id]) == 0
    assert {path.name for path in (root / "revealed" / case_id).iterdir()} == {
        "answers.json",
        "salt.txt",
        *REPLACED_BY_PDF,
    }
    shutil.rmtree(root / "private")
    # Checking a case does not need the libraries.
    for name in ("reportlab", "PIL", "pypdfium2", "bring_the_receipts.pdf"):
        monkeypatch.setitem(sys.modules, name, None)
    capsys.readouterr()
    assert main([*folder, "verify", case_id]) == 0
    assert "PDF" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["invoice-001.pdf", "bank-statement.pdf"])
def test_a_changed_pdf_is_noticed(copied, name):
    root, case_id = copied
    path = root / "cases" / case_id / name
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(store.Problem, match=f"{name} changed"):
        store.reveal(root, case_id)


def test_changed_data_is_noticed(copied):
    root, case_id = copied
    path = root / "private" / case_id / "bank.csv"
    original = path.read_bytes()
    path.write_bytes(original + b"\n")
    with pytest.raises(store.Problem, match="bank.csv changed"):
        store.reveal(root, case_id)
    assert not (root / "revealed").exists()
    path.write_bytes(original)
    store.reveal(root, case_id)
    (root / "revealed" / case_id / "bank.csv").unlink()
    with pytest.raises(store.Problem, match="does not exist"):
        store.verify(root, case_id)


def test_verify_notices_a_missing_invoice(copied):
    """Even if the author seals the case again without it."""
    root, case_id = copied
    store.reveal(root, case_id)
    folder = root / "revealed" / case_id
    data = json.loads((folder / "answers.json").read_bytes())
    del data["documents_sha256"]["invoice-002.pdf"]
    (root / "cases" / case_id / "invoice-002.pdf").unlink()
    answers = store.to_json(data)
    (folder / "answers.json").write_bytes(answers)
    seal = store.sha256((folder / "salt.txt").read_bytes() + answers)
    (root / "cases" / case_id / "seal.txt").write_text(seal, encoding="utf-8")
    with pytest.raises(store.Problem, match="other PDF files"):
        store.verify(root, case_id)


def test_a_sealed_case_with_pdf_does_not_tell_its_secrets(tmp_path, capsys):
    assert main(["new", "--sealed", "--pdf"]) == 0
    printed = capsys.readouterr().out.encode()
    (folder,) = (tmp_path / "cases").iterdir()
    private = tmp_path / "private" / folder.name
    data = json.loads((private / "answers.json").read_bytes())
    assert data["options"] == {"size": "small", "clean": False, "sealed": True, "pdf": True}
    everything = printed + b"".join(path.read_bytes() for path in folder.iterdir())
    for secret in (data["seed"], (private / "salt.txt").read_text(encoding="utf-8").strip()):
        assert secret.encode() not in everything
    assert set(data["private_sha256"]) == set(REPLACED_BY_PDF)


def test_nothing_is_saved_if_a_document_cannot_be_read(tmp_path, capsys, monkeypatch):
    def refuse(*args):
        raise Unreadable("'$1.00' touches '$2.00'")

    monkeypatch.setattr(pdf, "check_pdf", refuse)
    assert main(["new", "--seed", "1", "--pdf"]) == 1
    assert "could not be read" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
