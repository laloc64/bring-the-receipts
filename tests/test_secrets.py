"""No secret and no answer of a case can be in a file that git would commit."""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
API_KEY = re.compile(rb"sk-ant-[a-z0-9]+-[A-Za-z0-9_-]{20,}")
SECRET_FILES = [".env", ".env.local", "secrets.toml", "private/small-0123abcd/answers.json"]


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)


pytestmark = pytest.mark.skipif(not (ROOT / ".git").exists(), reason="not a git repository")


@pytest.mark.parametrize("name", SECRET_FILES)
def test_files_with_secrets_are_ignored(name):
    assert git("check-ignore", "--no-index", "-q", name).returncode == 0


def test_no_file_that_can_be_committed_has_a_secret():
    listed = git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    assert listed.returncode == 0
    names = [name for name in listed.stdout.split("\0") if name]
    assert "pyproject.toml" in names
    names = [Path(name) for name in names if (ROOT / name).is_file()]
    # Added by force, although they are ignored.
    assert not [name for name in names if re.fullmatch(r"secrets\.toml|\.env(\..*)?", name.name)]
    assert not [name for name in names if "private" in name.parts]
    # Only the names are shown, never the key.
    assert not [str(name) for name in names if API_KEY.search((ROOT / name).read_bytes())]


# The hook


@pytest.fixture
def commit(tmp_path):
    """Return a function that adds files to a new repository with the hook, and commits them."""
    settings = {"core.hooksPath": (ROOT / ".githooks").as_posix(), "commit.gpgsign": "false"}
    settings |= {"user.name": "Test", "user.email": "test@example.com"}
    options = [part for name, value in settings.items() for part in ("-c", f"{name}={value}")]
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}

    def run(*args):
        command = ["git", *options, *args]
        return subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True)

    def commit_files(files, on_disk=None):
        for name, text in files.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(text, encoding="utf-8")
        assert run("add", "--force", *files).returncode == 0
        for name, text in (on_disk or {}).items():
            (tmp_path / name).write_text(text, encoding="utf-8")
        return run("commit", "-m", "Test")

    run("init")
    return commit_files


KEY = "sk-ant-api03-" + "Ab1_" * 12


def test_the_hook_allows_a_commit_without_secrets(commit):
    done = commit({"app.py": "KEY_NAME = 'API_KEY'\n", "revealed/small-1/answers.json": "{}\n"})
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(
    ("files", "on_disk"),
    [
        pytest.param({"app.py": f"key = '{KEY}'\n"}, None, id="key"),
        pytest.param({"app.py": f"key = '{KEY}'\n"}, {"app.py": "key = ''\n"}, id="only staged"),
        pytest.param({"a b.bin": f"\0{KEY}"}, None, id="binary"),
        pytest.param({"secrets.toml": "a = 1\n"}, None, id="secrets.toml"),
        pytest.param({".env.local": "A=1\n"}, None, id=".env.local"),
        pytest.param({"private/small-1/answers.json": "{}\n"}, None, id="answers"),
        pytest.param({"copy/private/salt.txt": "1\n"}, None, id="copied answers"),
    ],
)
def test_the_hook_stops_a_commit_with_a_secret(commit, files, on_disk):
    done = commit(files, on_disk)
    assert done.returncode != 0
    assert all(name in done.stderr for name in files)
    assert KEY not in done.stdout + done.stderr


def test_git_never_changes_the_line_endings_of_a_case():
    """Git for Windows would change them, and the hashes of the seal would not match."""
    for name in ("cases/small-1/bank.csv", "revealed/small-1/answers.json"):
        assert git("check-attr", "eol", name).stdout.strip().endswith("eol: lf")
