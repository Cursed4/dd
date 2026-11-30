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
    http = httpx.Client(headers={"User-Agent": "live-chess-viewer"}, follow_redirects=True)
    window = MainWindow(load_settings(), http)
    window.show()
    if argv and not argv[0].startswith("-"):
        window.source_input.setText(argv[0])
        window.watch_clicked()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
