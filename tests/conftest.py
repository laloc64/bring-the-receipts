"""No test uses the network, and cases go to temporary folders.

Only the tests of the page read the project, because it has three cases that are revealed.
"""

import socket
import sys
from pathlib import Path

import pytest

PRIVATE = str(Path(__file__).parent.parent / "private")


def keep_secrets(event, args):
    """private/ has the answers of cases that someone is playing: no test opens it or lists it."""
    if event in ("open", "os.listdir", "os.scandir") and str(args[0]).startswith(PRIVATE):
        raise AssertionError("a test tried to read private/")


sys.addaudithook(keep_secrets)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(autouse=True)
def temporary_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
