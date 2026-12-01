"""Entry point: ``python -m chessviewer`` or the packaged LiveChessViewer.exe."""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    import httpx
    from PySide6.QtWidgets import QApplication

    from chessviewer.core.settings import load_settings
    from chessviewer.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Live Chess Viewer")
    if "--selftest" in argv:
        return _selftest()
    http = httpx.Client(headers={"User-Agent": "live-chess-viewer"}, follow_redirects=True)
    window = MainWindow(load_settings(), http)
    window.show()
    if argv and not argv[0].startswith("-"):
        window.source_input.setText(argv[0])
        window.watch_clicked()
    return app.exec()


def _selftest(timeout_s: float = 30.0) -> int:
    """Build the main window (not shown, no network), wait for one engine result. 0 = OK."""
    import tempfile
    from pathlib import Path

    import httpx
    from PySide6.QtCore import QEventLoop, QTimer

    from chessviewer.core.settings import Settings
    from chessviewer.ui.main_window import MainWindow

    tmp = Path(tempfile.mkdtemp(prefix="lcv-selftest-"))
    offline = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    window = MainWindow(Settings(save_pgn=False, engine_threads=1, engine_hash_mb=16), offline,
                        settings_file=tmp / "settings.json")
    outcome = {"code": 1}
    loop = QEventLoop()

    def ok(_snap):
        outcome["code"] = 0
        loop.quit()

    def failed(msg):
        print(f"selftest: {msg}", file=sys.stderr)
        loop.quit()

    window.engineUpdate.connect(ok)
    window.engineError.connect(failed)
    if window.engine is None:
        print("selftest: no engine found", file=sys.stderr)
    else:
        QTimer.singleShot(int(timeout_s * 1000), loop.quit)
        loop.exec()
    window.close()
    print("selftest:", "OK" if outcome["code"] == 0 else "FAILED")
    return outcome["code"]


if __name__ == "__main__":
    sys.exit(main())
