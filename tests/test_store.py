import hashlib
import json
import shutil

import pytest

from bring_the_receipts import store
from bring_the_receipts.cli import main
from bring_the_receipts.generator import GENERATOR_VERSION
from bring_the_receipts.models import Size

# If this test fails, the same seed gives other files. If you wanted that, add 1 to
# GENERATOR_VERSION and add the new hashes here. Never change the ones of an old version.
KNOWN = {
    1: {
        (Size.SMALL, False): "b1159e86868a547dc80242487b5a812a7a1b0b47c3f022f25b6183a275bfc8d2",
        (Size.SMALL, True): "371b9be9802646268ba907d0e90ba8a87870f6163d4fe95afb153a3123088141",
        (Size.LARGE, False): "57f741b4b49d573a92ce8779fbbe2d61888afa5a06db59df0e92997172cab6f0",
        (Size.LARGE, True): "1589c0effb23689a1202dea6390a3cddc756e627d3095fb0c4d0fa2a0fa586de",
    },
    2: {
        (Size.TINY, False): "123e9dab550bb5615e8c1aa02311f1f67dbaf47fe66fe9bda53d0293ff3e2c55",
        (Size.TINY, True): "a176a93be17fa2825fae8ec4ad6c21cc4bb01cff4abf815254e2992ed6dbf211",
        (Size.SMALL, False): "0ce37d294f8ad049349a5c1dd4ab510d9d85cb3a5545ccab0cbc13954ae14b06",
        (Size.SMALL, True): "7014dba8afffb9e50ae3087e851808f295857f2d2e0987e494cd86fb143c79fd",
        (Size.LARGE, False): "ec028ef0f9ae37c4f2c66bb4c82de197c3112ba3f7c9e7c728f38f9818fffc97",
        (Size.LARGE, True): "164b325c475d6a37ee3ef913612e2e4988a713f6749d8e85f3ae64517a0f0faf",
    },
}


def files(folder):
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def hash_of(folder):
    whole = hashlib.sha256()
    for name, content in files(folder).items():
        whole.update(f"{name} {store.sha256(content)}\n".encode())
    return whole.hexdigest()


@pytest.mark.parametrize("clean", [False, True])
@pytest.mark.parametrize("size", Size)
def test_the_same_seed_gives_the_same_files(tmp_path, size, clean):
    first = store.create(tmp_path / "a", size, "42", clean=clean)
    second = store.create(tmp_path / "b", size, "42", clean=clean)
    assert first == second
    assert files(tmp_path / "a") == files(tmp_path / "b")
    # Also on other systems and other versions of Python.
    assert hash_of(tmp_path / "a") == KNOWN[GENERATOR_VERSION][size, clean]


def test_other_seeds_and_options_give_other_cases(tmp_path):
    options = [("1", False), ("2", False), ("1", True)]
    names = {store.create(tmp_path, Size.SMALL, seed, clean=clean) for seed, clean in options}
    assert len(names) == 3


@pytest.fixture
def sealed(tmp_path):
    return store.create(tmp_path, Size.SMALL, None)


def private(tmp_path, case_id):
    folder = tmp_path / "private" / case_id
    return (folder / "answers.json").read_bytes(), (folder / "salt.txt").read_bytes()


@pytest.mark.parametrize("clean", [False, True])
def test_a_sealed_case_does_not_tell_its_secrets(tmp_path, capsys, clean):
    assert main(["new", "--sealed", *(["--clean"] if clean else [])]) == 0
    printed = capsys.readouterr().out.encode()
    (folder,) = (tmp_path / "cases").iterdir()
    answers, salt = private(tmp_path, folder.name)
    data = json.loads(answers)
    assert len(data["seed"]) == 64 and len(salt.strip()) == 64
    assert data["options"] == {"size": "small", "clean": clean, "sealed": True}
    case = files(folder)
    assert set(case) == {*data["documents_sha256"], "seal.txt"}
    everything = printed + b"".join(case.values()) + folder.name.encode()
    for secret in (data["seed"].encode(), salt.strip(), store.sha256(answers).encode()):
        assert secret not in everything
    about = json.loads(case["case.json"])
    assert about["sealed"] is True and "seed" not in about
    for word in (b'"clean"', b"trap", b"money_at_stake", b"point_at", b"proof"):
        assert word not in everything
    assert case["seal.txt"].decode().strip() == hashlib.sha256(salt + answers).hexdigest()


def test_two_sealed_cases_are_different(tmp_path):
    a, b = (store.create(tmp_path, Size.SMALL, None) for _ in range(2))
    assert a != b
    assert private(tmp_path, a)[1] != private(tmp_path, b)[1]


def test_the_answers_have_what_the_game_needs(tmp_path, sealed):
    data = json.loads(private(tmp_path, sealed)[0])
    assert data["generator_version"] == GENERATOR_VERSION
    assert "seal.txt" not in data["documents_sha256"]
    for name, expected in data["documents_sha256"].items():
        assert store.sha256((tmp_path / "cases" / sealed / name).read_bytes()) == expected
    for error in data["errors"]:
        assert set(error) == {
            "type",
            "also_accepted",
            "proof",
            "point_at_any_of",
            "money_at_stake",
        }
        assert error["proof"] and error["point_at_any_of"]


def test_the_answers_cite_numbers_that_are_in_the_files(tmp_path):
    files_of = {
        "supplier": "suppliers.csv",
        "invoice": "invoices.csv",
        "credit_note": "credit_notes.csv",
        "bank": "bank.csv",
    }
    case_id = store.create(tmp_path, Size.LARGE, "42")
    numbers = {}
    for kind, name in files_of.items():
        rows = (tmp_path / "cases" / case_id / name).read_text(encoding="utf-8").splitlines()[1:]
        numbers[kind] = {row.split(",")[0] for row in rows}
        assert len(numbers[kind]) == len(rows)
    data = json.loads(private(tmp_path, case_id)[0])
    for finding in data["errors"] + data["traps"]:
        for ref in finding["proof"] + finding.get("point_at_any_of", []):
            assert ref["id"] in numbers[ref["document"]]


def test_a_case_says_what_is_never_an_error(tmp_path, sealed):
    about = json.loads((tmp_path / "cases" / sealed / "case.json").read_bytes())
    rules = " ".join(about["rules"])
    assert "each order is invoiced only once" in rules
    assert ".csv" not in rules  # The documents can have other formats
    (never,) = (rule for rule in about["rules"] if "never an error" in rule)
    assert all(word in never for word in ("sales", "wages", "bank fees", "day of any movement"))
    assert len(about["error_types"]) == 9


@pytest.mark.parametrize(
    "origin",
    [
        ["--sealed"],
        ["--seed", "7"],
        ["--seed", "7", "--clean"],
        ["--sealed", "--size", "tiny"],
        ["--seed", "7", "--size", "large"],
    ],
)
def test_reveal_and_verify(tmp_path, capsys, origin):
    assert main(["new", *origin]) == 0
    (folder,) = (tmp_path / "cases").iterdir()
    assert main(["verify", folder.name]) == 1  # It is not revealed yet
    before = files(folder)
    assert main(["reveal", folder.name]) == 0
    assert files(folder) == before
    assert files(tmp_path / "revealed") == files(tmp_path / "private")
    shutil.rmtree(tmp_path / "private")
    capsys.readouterr()
    assert main(["verify", folder.name]) == 0
    assert "exactly the same" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["answers.json", "salt.txt"])
def test_reveal_publishes_nothing_if_the_answers_changed(tmp_path, sealed, name):
    path = tmp_path / "private" / sealed / name
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(store.Problem, match="not the ones"):
        store.reveal(tmp_path, sealed)
    assert not (tmp_path / "revealed").exists()


def test_a_changed_case_is_noticed(tmp_path, sealed):
    path = tmp_path / "cases" / sealed / "bank.csv"
    original = path.read_bytes()
    path.write_bytes(original + b"\n")
    with pytest.raises(store.Problem, match="bank.csv changed"):
        store.reveal(tmp_path, sealed)
    path.write_bytes(original)
    extra = path.with_name("notes.txt")
    extra.write_text("hello", encoding="utf-8")
    with pytest.raises(store.Problem, match="notes.txt"):
        store.reveal(tmp_path, sealed)
    extra.unlink()
    store.reveal(tmp_path, sealed)
    path.write_bytes(original + b"\n")
    with pytest.raises(store.Problem, match="bank.csv changed"):
        store.verify(tmp_path, sealed)


def reseal(tmp_path, case_id, change):
    """Change the revealed answers and seal them again, as a cheating author would do."""
    folder = tmp_path / "revealed" / case_id
    data = json.loads((folder / "answers.json").read_bytes())
    change(data)
    answers = store.to_json(data)
    (folder / "answers.json").write_bytes(answers)
    seal = store.sha256((folder / "salt.txt").read_bytes() + answers)
    (tmp_path / "cases" / case_id / "seal.txt").write_text(seal, encoding="utf-8")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data["errors"].pop(), "other answers"),
        (lambda data: data.update(seed="other"), "creates another"),
        (lambda data: data.update(generator_version=0), "version 0"),
    ],
)
def test_verify_creates_the_case_again(tmp_path, sealed, change, message):
    store.reveal(tmp_path, sealed)
    reseal(tmp_path, sealed, change)
    with pytest.raises(store.Problem, match=message):
        store.verify(tmp_path, sealed)


def test_nothing_is_overwritten(tmp_path, capsys):
    assert main(["new", "--seed", "1"]) == 0
    before = files(tmp_path)
    assert main(["new", "--seed", "1"]) == 1
    assert "already exists" in capsys.readouterr().err
    assert files(tmp_path) == before
    (folder,) = (tmp_path / "cases").iterdir()
    assert main(["reveal", folder.name]) == 0
    assert main(["reveal", folder.name]) == 1


def test_wrong_commands(capsys):
    assert main(["reveal", "../private"]) == 1
    assert main(["verify", "small-00000000"]) == 1
    for bad in (["new"], ["new", "--seed", "1", "--sealed"], ["new", "--sealed", "--size", "big"]):
        with pytest.raises(SystemExit):
            main(bad)
