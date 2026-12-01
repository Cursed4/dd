import shutil

import pytest

from chessviewer.__main__ import main


@pytest.mark.skipif(not (shutil.which("stockfish") or __import__("os").path.exists("/usr/games/stockfish")),
                    reason="stockfish not installed")
def test_selftest_exits_zero(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert main(["--selftest"]) == 0


def test_selftest_fails_without_engine(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("chessviewer.ui.main_window.bundled_engine_path", lambda: "/nonexistent/sf")
    assert main(["--selftest"]) == 1
