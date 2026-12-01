# Third-party software

Live Chess Viewer bundles or depends on:

- **Stockfish** — GNU GPL v3. Bundled as a separate program (`stockfish/stockfish.exe`) and talked to over the UCI protocol. Its license (`stockfish/Copying.txt`) ships alongside it. Source code: https://github.com/official-stockfish/Stockfish
- **python-chess** — GNU GPL v3. https://github.com/niklasf/python-chess
- **PySide6 / Qt** — GNU LGPL v3. https://www.qt.io/qt-for-python
- **httpx** — BSD 3-Clause. https://github.com/encode/httpx

Data sources (used over the network, not bundled): the Lichess API and opening explorer (https://lichess.org/api), and chess.com public pages and endpoints.
