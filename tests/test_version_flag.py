"""`arsnt-studio --version`, which `arsnt doctor` reads (#87): the installed version, without opening a window."""
import sys
from importlib.metadata import version

import pytest

from arsnt_studio import app


def test_version_prints_the_installed_version_and_exits(monkeypatch, capsys):
    monkeypatch.setattr(sys, 'argv', ['arsnt-studio', '--version'])
    with pytest.raises(SystemExit) as e:
        app.main()
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == f"arsnt-studio {version('arsnt-studio')}"
