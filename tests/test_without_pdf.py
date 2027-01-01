"""The libraries of the PDF files are optional."""

import sys

import pytest

from bring_the_receipts.cli import main


def test_the_command_says_how_to_install_them(tmp_path, capsys, monkeypatch):
    for name in ("reportlab", "PIL", "pypdfium2"):
        monkeypatch.setitem(sys.modules, name, None)
    for name in ("brands", "pdf", "pdf_check", "scan"):
        monkeypatch.delitem(sys.modules, f"bring_the_receipts.{name}", raising=False)
    assert main(["new", "--seed", "1", "--pdf"]) == 1
    assert "bring-the-receipts[pdf]" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
    assert main(["new", "--seed", "1"]) == 0


@pytest.mark.parametrize("pdf", [[], ["--pdf"]])
def test_the_help_has_the_option(capsys, pdf):
    with pytest.raises(SystemExit):
        main(["new", *pdf, "--help"])
    assert "--pdf" in capsys.readouterr().out
