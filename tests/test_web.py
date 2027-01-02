"""The files of the page, and the program that puts them together."""

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from bring_the_receipts import store
from bring_the_receipts.models import Size

PROJECT = Path(__file__).parent.parent
WEB = PROJECT / "web"
SOURCES = {
    path.relative_to(WEB).as_posix(): path.read_text(encoding="utf-8")
    for path in [*WEB.glob("*.*"), *WEB.glob("js/*.js")]
    if path.name != "build.py"
}
SCRIPTS = "\n".join(text for name, text in SOURCES.items() if name.endswith(".js"))
TEXTS = json.loads(SOURCES["texts.json"])
SITE = json.loads(SOURCES["site.json"])


# The texts


def every_text(texts, place=""):
    if isinstance(texts, str):
        yield place, texts
    else:
        for key, value in texts.items() if isinstance(texts, dict) else enumerate(texts):
            yield from every_text(value, f"{place} {key}")


def test_the_two_languages_have_the_same_texts():
    spanish, english = (dict(every_text(TEXTS[language])) for language in ("es", "en"))
    assert TEXTS.keys() == {"es", "en"} and list(spanish) == list(english)
    for place, text in spanish.items():
        values = [set(re.findall(r"\{\w+\}", one)) for one in (text, english[place])]
        assert values[0] == values[1], place
        assert text.strip() and english[place].strip(), place


def test_every_text_is_used_and_exists():
    used = set(re.findall(r"\bt\.(\w+)", SCRIPTS)) | {"challenge", "copied"}
    # "See my receipt" and "keep playing" are chosen by the name of what happened to the game.
    assert {"continue", "played"} <= set(re.findall(r"'(\w+)'", SCRIPTS))
    assert used | {"continue", "played"} == set(TEXTS["es"])


# What the page never does


def test_nothing_comes_from_other_pages():
    svg = "http://www.w3.org/2000/svg"
    for name, text in SOURCES.items():
        others = [one for one in re.findall(r"https?://[^\s\"'`)]+", text) if one != svg]
        assert name == "site.json" or not others, name
    assert "default-src 'none'" in SOURCES["index.html"]
    assert "unsafe" not in SOURCES["index.html"]
    assert SITE["address"] == "https://laloc64.github.io/bring-the-receipts/"
    everything = "".join(SOURCES.values())
    assert not re.search(r"mailto:|tel:|whatsapp|wa\.me|[\w.]+@[\w-]+\.\w", everything, re.I)


def test_texts_are_never_html():
    forbidden = r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function"
    assert not re.search(forbidden, SCRIPTS)


def test_nothing_is_old_or_unfinished():
    """Safari of a phone that is not new does not know these, and the rest is for another day."""
    assert not re.search(r"\.at\(|findLast|toSorted|structuredClone|Object\.groupBy", SCRIPTS)
    assert not re.search(r"Pronto|Coming soon|recibo de la IA", "".join(SOURCES.values()))


# The levels


def test_the_levels_are_cases_that_are_revealed():
    sizes = {name: level["case"].split("-")[0] for name, level in SITE["levels"].items()}
    assert sizes == {"easy": "tiny", "normal": "small", "hard": "small"}
    for level in SITE["levels"].values():
        assert (PROJECT / "revealed" / level["case"] / "answers.json").is_file()


def git(*command):
    return subprocess.run(["git", *command], cwd=PROJECT, capture_output=True).stdout


def test_the_seal_was_published_in_the_commit_of_the_link():
    if not shutil.which("git") or git("rev-parse", "--is-shallow-repository") != b"false\n":
        pytest.skip("the history of the project is not here")
    for level in SITE["levels"].values():
        seal = f"cases/{level['case']}/seal.txt"
        found = git("show", f"{level['seal_commit']}:{seal}")
        assert found == (PROJECT / seal).read_bytes(), seal


# The program


def build(root, case_id, out="dist", **changes):
    numbers = re.findall(r"^[A-Z]+-\d+", (root / "revealed.csv").read_text("utf-8"), re.M)
    site = SITE | {
        "levels": {"easy": {"case": case_id, "seal_commit": "0" * 40}},
        "cover": {"case": case_id, "invoices": numbers[:2]},
    }
    (root / "site.json").write_text(json.dumps(site | changes), encoding="utf-8")
    command = [sys.executable, WEB / "build.py", "--folder", root, "--settings", root / "site.json"]
    command += ["--out", root / out]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120)


@pytest.fixture
def new_case(tmp_path):
    """A practice case, with a copy of its invoices for these tests."""
    case_id = store.create(tmp_path, Size.TINY, "web")
    shutil.copyfile(tmp_path / "cases" / case_id / "invoices.csv", tmp_path / "revealed.csv")
    return tmp_path, case_id


def test_a_case_that_is_not_revealed_is_refused(new_case):
    root, case_id = new_case
    (root / "private" / case_id / "answers.json").write_bytes(b"nobody reads this")
    done = build(root, case_id)
    assert done.returncode == 1 and "not revealed" in done.stderr
    assert not (root / "dist").exists()


@pytest.mark.parametrize("is_sealed_again", [False, True])
def test_a_case_with_other_answers_is_refused(new_case, is_sealed_again):
    """Also if its seal is right: the judge of the page must find the answers of the envelope."""
    root, case_id = new_case
    store.reveal(root, case_id)
    revealed = root / "revealed" / case_id
    content = json.loads((revealed / "answers.json").read_bytes())
    content["errors"] = content["errors"][1:]
    (revealed / "answers.json").write_bytes(json.dumps(content).encode())
    if is_sealed_again:
        files = [(revealed / name).read_bytes() for name in ("salt.txt", "answers.json")]
        seal = hashlib.sha256(b"".join(files)).hexdigest()
        (root / "cases" / case_id / "seal.txt").write_text(f"{seal}\n")
    done = build(root, case_id)
    assert done.returncode == 1
    assert ("other answers" if is_sealed_again else "sealed") in done.stderr
    assert not (root / "dist").exists()


def test_a_folder_that_is_not_a_page_is_not_deleted(new_case):
    root, case_id = new_case
    store.reveal(root, case_id)
    done = build(root, case_id, out="cases")
    assert done.returncode == 1 and "Nothing was changed" in done.stderr
    assert (root / "cases" / case_id / "seal.txt").exists()


def test_the_whole_page(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    pytest.importorskip("reportlab")
    pytest.importorskip("pypdfium2")
    case_id = store.create(tmp_path, Size.TINY, "web", pdf=True)
    store.reveal(tmp_path, case_id)
    shutil.rmtree(tmp_path / "private")  # The page never needs it
    shutil.copyfile(tmp_path / "revealed" / case_id / "invoices.csv", tmp_path / "revealed.csv")
    done = build(tmp_path, case_id)
    assert done.returncode == 0, done.stderr
    out = tmp_path / "dist"
    files = {path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file()}
    sources = SOURCES.keys() - {"site.json"}
    fonts = {f"fonts/{path.name}" for path in (WEB / "fonts").iterdir()}
    site, level = (json.loads((out / f"{n}.json").read_bytes()) for n in ("site", "levels/easy"))
    photos = {
        f"cases/{case_id}/{language}/{name}.jpg"
        for language in ("es", "en")
        for name in (*level["invoices"], "bank-statement")
    }
    envelope = {f"cases/{case_id}/{n}" for n in ("envelope.json", "answers.json", "salt.txt")}
    data = {"site.json", "levels/easy.json"}
    assert files == sources | fonts | photos | envelope | data
    for name in photos:
        assert Image.open(out / name).size == (1092, 1544)
        assert 40_000 < (out / name).stat().st_size < 200_000
    for name in (name for name in photos if "/es/" in name):  # Each language has its own
        assert (out / name).read_bytes() != (out / name.replace("/es/", "/en/")).read_bytes()
    assert all(name in photos for names in site["cover"].values() for name in names)
    # The page checks the seal in the same way.
    folder = out / "cases" / case_id
    content = (folder / "salt.txt").read_bytes() + (folder / "answers.json").read_bytes()
    seal = (tmp_path / "cases" / case_id / "seal.txt").read_text("utf-8").strip()
    assert hashlib.sha256(content).hexdigest() == seal == level["seal"]
    assert site["levels"]["easy"] == {
        "invoices": 6,
        "seal": seal,
        "seal_link": f"{SITE['repository']}/commit/{'0' * 40}",
    }
    # Another time, the page that was there stays if something is wrong.
    assert build(tmp_path, "tiny-00000000").returncode == 1
    assert (out / "site.json").exists()
