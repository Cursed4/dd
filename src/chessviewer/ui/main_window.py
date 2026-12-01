"""Main window: wires game sources, the game tree, the explorer and the engine to the widgets."""
from __future__ import annotations

import io
import os
import shutil
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import chess
import chess.pgn
import httpx
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from ..core.engine import EngineAnalyzer, EngineSnapshot
from ..core.events import GameEnded, GameInfo, MovesUpdate, SourceError, Waiting
from ..core.explorer import ExplorerClient, ExplorerError, ExplorerQuery
from ..core.gametree import GameTree
from ..core.pgnstore import save_game_pgn
from ..core.resolve import SourceRequest, resolve_input
from ..core.settings import Settings, save_settings
from ..core.sources.chesscom import ChesscomGameSource, ChesscomLiveUserSource, list_daily_games
from ..core.sources.lichess import LichessGameSource, LichessUserSource
from .board_widget import BoardWidget
from .engine_panel import EnginePanel
from .moves_panel import MovesPanel
from .settings_dialog import SettingsDialog
from .stats_panel import StatsPanel

OWN_GAME_MSG = "Engine and stats are off while your own game is in progress."
EXPLORER_DEBOUNCE_MS = 150


def bundled_engine_path() -> str:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        exe = "stockfish.exe" if sys.platform == "win32" else "stockfish"
        p = Path(base) / "stockfish" / exe
        if p.exists():
            return str(p)
    found = shutil.which("stockfish")
    if found:
        return found
    if os.path.exists("/usr/games/stockfish"):
        return "/usr/games/stockfish"
    return ""


def _fmt_clock(s: float | None) -> str:
    if s is None:
        return ""
    s = max(0.0, s)
    if s >= 3600:
        return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{int(s % 60):02d}"
    if s < 20:
        return f"{int(s // 60)}:{s % 60:04.1f}"
    return f"{int(s // 60)}:{int(s % 60):02d}"


class _GameState:
    """A game being shown (or waiting to be shown)."""

    def __init__(self, info: GameInfo):
        self.info = info
        self.tree = GameTree(info.start_fen)
        self.result: str | None = None
        self.reason = ""
        self.clocks: list[float | None] = [None, None]


class MainWindow(QMainWindow):
    sourceEvent = Signal(int, object)  # source generation, event
    explorerDone = Signal(int, object, object)  # request id, result-or-None, error-or-None
    engineUpdate = Signal(object)
    engineError = Signal(str)

    def __init__(self, settings: Settings, http: httpx.Client,
                 engine_factory: Callable[..., EngineAnalyzer] | None = None,
                 source_factory: Callable[[SourceRequest], object] | None = None,
                 settings_file: Path | None = None):
        super().__init__()
        self.settings = settings
        self.http = http
        self.settings_file = settings_file
        self.engine_factory = engine_factory or EngineAnalyzer
        self.source_factory = source_factory or self._default_source
        self.explorer = ExplorerClient(http, settings.lichess_token or None)
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="explorer")
        self._explorer_req = 0
        self._explorer_paused_until = 0.0
        self._source_thread: threading.Thread | None = None
        self._source_stop: threading.Event | None = None
        self._source_gen = 0
        self._current: _GameState | None = None
        self._pending: _GameState | None = None
        self._standalone = GameTree()
        self.engine = None
        self._closed = False

        self.setWindowTitle("Live Chess Viewer")
        self.resize(1280, 860)
        self._build_ui()
        self._build_menu()
        self._build_shortcuts()

        self.sourceEvent.connect(self._on_source_event)
        self.explorerDone.connect(self._on_explorer_done)
        self.engineUpdate.connect(self.on_engine_update)
        self.engineError.connect(self.engine_panel.show_message)

        self._explorer_timer = QTimer(self)
        self._explorer_timer.setSingleShot(True)
        self._explorer_timer.timeout.connect(self._lookup_explorer)
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clocks)
        self._clock_timer.start(100)

        self._start_engine()
        self.refresh_position()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        top = QHBoxLayout()
        self.source_input = QLineEdit()
        self.source_input.setPlaceholderText(
            "Paste a Lichess / chess.com game link, or a username (lichess:name, chesscom:name)")
        self.source_input.returnPressed.connect(self.watch_clicked)
        watch = QPushButton("Watch")
        watch.clicked.connect(self.watch_clicked)
        flip = QPushButton("Flip")
        flip.clicked.connect(self.flip_board)
        settings_btn = QPushButton("Settings")
        settings_btn.clicked.connect(self.open_settings)
        top.addWidget(self.source_input, 1)
        top.addWidget(watch)
        top.addWidget(flip)
        top.addWidget(settings_btn)
        root.addLayout(top)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        split = QSplitter(Qt.Horizontal)
        left = QSplitter(Qt.Vertical)
        board_box = QWidget()
        bl = QVBoxLayout(board_box)
        bl.setContentsMargins(0, 0, 0, 0)
        self.top_player = QLabel("")
        self.bottom_player = QLabel("")
        self.top_clock = QLabel("")
        self.bottom_clock = QLabel("")
        for lab in (self.top_player, self.bottom_player):
            lab.setStyleSheet("font-size:12pt;font-weight:bold;")
        for lab in (self.top_clock, self.bottom_clock):
            lab.setStyleSheet("font-size:14pt;font-family:Consolas,monospace;")
        row = QHBoxLayout(); row.addWidget(self.top_player, 1); row.addWidget(self.top_clock); bl.addLayout(row)
        self.board_widget = BoardWidget()
        self.board_widget.moveMade.connect(self.on_user_move)
        bl.addWidget(self.board_widget, 1)
        row = QHBoxLayout(); row.addWidget(self.bottom_player, 1); row.addWidget(self.bottom_clock); bl.addLayout(row)
        left.addWidget(board_box)
        q = ExplorerQuery(self.settings.explorer_source if self.settings.explorer_source in ("masters", "lichess") else "lichess",
                          tuple(self.settings.explorer_ratings), tuple(self.settings.explorer_speeds))
        self.stats_panel = StatsPanel(q)
        self.stats_panel.queryChanged.connect(self._on_query_changed)
        self.stats_panel.moveClicked.connect(self.on_user_move)
        left.addWidget(self.stats_panel)
        left.setSizes([600, 260])

        right = QSplitter(Qt.Vertical)
        self.engine_panel = EnginePanel()
        self.engine_panel.set_multipv(self.settings.multipv)
        self.engine_panel.multipvChanged.connect(self._on_multipv)
        self.moves_panel = MovesPanel()
        self.moves_panel.nodeClicked.connect(self._on_node_clicked)
        self.moves_panel.liveClicked.connect(self.go_live)
        right.addWidget(self.engine_panel)
        right.addWidget(self.moves_panel)
        right.setSizes([330, 470])

        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([760, 520])
        root.addWidget(split, 1)
        self.setCentralWidget(central)

    def _build_menu(self) -> None:
        m = self.menuBar().addMenu("&File")
        act = QAction("Open PGN…", self)
        act.triggered.connect(self._open_pgn_dialog)
        m.addAction(act)
        act = QAction("Open games folder", self)
        act.triggered.connect(self._open_games_folder)
        m.addAction(act)
        m.addSeparator()
        act = QAction("Settings…", self)
        act.triggered.connect(self.open_settings)
        m.addAction(act)
        act = QAction("Quit", self)
        act.triggered.connect(self.close)
        m.addAction(act)

    def _build_shortcuts(self) -> None:
        for key, fn in ((Qt.Key_Left, self.step_back), (Qt.Key_Right, self.step_forward),
                        (Qt.Key_Home, self.go_start), (Qt.Key_End, self.go_live),
                        (Qt.Key_F, self.flip_board)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)

    # -------------------------------------------------------------- engine
    def _engine_path(self) -> str:
        return self.settings.engine_path or bundled_engine_path()

    def _start_engine(self) -> None:
        path = self._engine_path()
        if not path:
            self.engine_panel.show_message("No engine found. Set the engine path in Settings.")
            return
        self.engine = self.engine_factory(path, self.engineUpdate.emit, self.engineError.emit,
                                          threads=self.settings.effective_threads(),
                                          hash_mb=self.settings.engine_hash_mb, multipv=self.settings.multipv)
        self.engine.start()

    def _restart_engine(self) -> None:
        if self.engine is not None:
            self.engine.close()
            self.engine = None
        self._start_engine()
        self.refresh_position()

    def on_engine_update(self, snap: EngineSnapshot) -> None:
        if self._own_game_active() or snap.fen != self.tree.board().fen():
            return
        self.engine_panel.show_snapshot(snap, getattr(self.engine, "name", "Engine"))

    def _on_multipv(self, n: int) -> None:
        self.settings.multipv = n
        self._persist()
        if self.engine is not None:
            self.engine.set_multipv(n)
            self.refresh_position()

    # ------------------------------------------------------------- explorer
    def _on_query_changed(self, q: ExplorerQuery) -> None:
        self.settings.explorer_source = q.source
        if q.source == "lichess":
            self.settings.explorer_ratings = list(q.ratings)
            self.settings.explorer_speeds = list(q.speeds)
        self._persist()
        self._explorer_timer.start(0)

    def _lookup_explorer(self) -> None:
        import time
        if self._closed or self._own_game_active():
            return
        if time.monotonic() < self._explorer_paused_until:
            self._explorer_timer.start(int((self._explorer_paused_until - time.monotonic()) * 1000) + 50)
            return
        self._explorer_req += 1
        req = self._explorer_req
        board = self.tree.board()
        fen, q = board.fen(), self.stats_panel.current_query()

        def work():
            try:
                self.explorerDone.emit(req, (self.explorer.lookup(fen, q), board), None)
            except ExplorerError as exc:
                self.explorerDone.emit(req, None, exc)
            except Exception as exc:  # never let a worker exception vanish
                self.explorerDone.emit(req, None, ExplorerError(f"Opening stats error: {exc}"))
        self._pool.submit(work)

    def _on_explorer_done(self, req: int, payload, err) -> None:
        import time
        if req != self._explorer_req or self._own_game_active():
            return
        if err is not None:
            if err.retry_after_s:
                self._explorer_paused_until = time.monotonic() + err.retry_after_s
                self._explorer_timer.start(int(err.retry_after_s * 1000) + 50)
            self.stats_panel.show_message(err.message)
            return
        result, board = payload
        self.stats_panel.show_result(result, board)

    # -------------------------------------------------------------- sources
    def _default_source(self, req: SourceRequest):
        if req.site == "lichess":
            if req.kind == "game":
                return LichessGameSource(req.game_id, self.http)
            return LichessUserSource(req.username, self.http)
        if req.kind == "game":
            return ChesscomGameSource(req.game_id, req.chesscom_type or "live", self.http)
        # chess.com username: ask whether to follow live games or pick a daily game
        choice, ok = QInputDialog.getItem(
            self, "chess.com player", f"What do you want to watch for {req.username}?",
            ["Live games (featured players only)", "Pick one of their daily games"], 0, False)
        if not ok:
            return None
        if choice.startswith("Live"):
            return ChesscomLiveUserSource(req.username, self.http)
        try:
            games = list_daily_games(req.username, self.http)
        except (httpx.HTTPError, ValueError) as exc:
            self._set_status(f"Couldn't load daily games: {exc}", error=True)
            return None
        if not games:
            self._set_status(f"{req.username} has no ongoing daily games.", error=True)
            return None
        labels = [f"{g.white} vs {g.black} — {g.turn} to move" for g in games]
        picked, ok = QInputDialog.getItem(self, "Daily games", "Choose a game:", labels, 0, False)
        if not ok:
            return None
        return ChesscomGameSource(games[labels.index(picked)].game_id, "daily", self.http)

    def watch_clicked(self) -> None:
        self.open_source(self.source_input.text())

    def open_source(self, text: str) -> None:
        try:
            req = resolve_input(text)
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return
        source = self.source_factory(req)
        if source is None:
            return
        self._stop_source()
        self._save_current()
        self._current = None
        self._pending = None
        self._standalone = GameTree()
        self._set_status("Connecting…")
        stop = threading.Event()
        gen = self._source_gen

        def emit(ev):
            if not stop.is_set():
                self.sourceEvent.emit(gen, ev)

        def run():
            try:
                source.run(emit, stop)
            except Exception as exc:
                emit(SourceError(f"Source failed: {exc}", fatal=True))
        self._source_stop = stop
        self._source_thread = threading.Thread(target=run, name="source", daemon=True)
        self._source_thread.start()
        self.refresh_position()

    def _stop_source(self) -> None:
        self._source_gen += 1  # events from older sources are dropped
        if self._source_stop is not None:
            self._source_stop.set()
        self._source_stop = None
        self._source_thread = None

    # --------------------------------------------------------------- events
    @property
    def tree(self) -> GameTree:
        return self._current.tree if self._current else self._standalone

    @property
    def info(self) -> GameInfo | None:
        return self._current.info if self._current else None

    def _state_for(self, game_id: str) -> _GameState | None:
        for st in (self._current, self._pending):
            if st is not None and st.info.game_id == game_id:
                return st
        return None

    def _on_source_event(self, gen: int, ev: object) -> None:
        if gen == self._source_gen:
            self.handle_event(ev)

    def handle_event(self, ev: object) -> None:
        if isinstance(ev, GameInfo):
            st = self._state_for(ev.game_id)
            if st is not None:
                st.info = ev
            elif self._current is None:
                self._current = _GameState(ev)
                self._set_status(f"Watching {ev.white} vs {ev.black}")
            elif self.tree.at_live():
                self._save_current()
                self._current = _GameState(ev)
                self._pending = None
                self._set_status(f"Next game: {ev.white} vs {ev.black}")
            else:
                self._pending = _GameState(ev)
            self.refresh_position()
        elif isinstance(ev, MovesUpdate):
            st = self._state_for(ev.game_id)
            if st is None:
                return
            was_live = st.tree.at_live()
            try:
                st.tree.sync_live(ev.ucis)
            except ValueError:
                # Takeback or reconnect with a different history: rebuild, but
                # keep the user where they were if that position still exists.
                if not self._resync(st, ev.ucis):
                    if st is self._current:
                        self._set_status("The live game is out of sync (illegal move received); "
                                         "showing the last good position.", error=True)
                    return
            if was_live:
                st.tree.go_live()
            if ev.white_clock_s is not None or ev.black_clock_s is not None:
                st.clocks = [ev.white_clock_s, ev.black_clock_s]
            if st is self._current:
                if st.tree.at_live():
                    self.refresh_position()
                else:
                    self._update_side_panels_only()
        elif isinstance(ev, GameEnded):
            st = self._state_for(ev.game_id)
            if st is None:
                return
            st.result, st.reason = ev.result, ev.reason
            self._save_state(st)
            if st is self._current:
                self._set_status(f"Game over: {ev.result} ({ev.reason})")
                self.refresh_position()
        elif isinstance(ev, Waiting):
            self._set_status(ev.message)
        elif isinstance(ev, SourceError):
            self._set_status(ev.message, error=True)

    @staticmethod
    def _resync(st: _GameState, ucis: list[str]) -> bool:
        new = GameTree(st.info.start_fen)
        try:
            new.sync_live(ucis)
        except ValueError:
            return False
        path = []
        node = st.tree.cursor
        while node.parent is not None:
            path.append(node.move)
            node = node.parent
        node = new.game
        for mv in reversed(path):
            if mv not in node.board().legal_moves:
                break
            node = node.variation(mv) if node.has_variation(mv) else node.add_variation(mv)
        new.go(node)
        st.tree = new
        return True

    # ------------------------------------------------------------- display
    def _live_label(self) -> str | None:
        if self._pending is not None:
            return "▶ Next game started"
        if self._current and not self.tree.at_live():
            n = len(self.tree.live_moves())
            return f"▶ Live: move {(n + 1) // 2}"
        return None

    def _update_side_panels_only(self) -> None:
        self.moves_panel.render_tree(self.tree, self._live_label())

    def _update_players(self) -> None:
        info = self.info
        if info is None:
            self.top_player.setText("")
            self.bottom_player.setText("")
            self.top_clock.setText("")
            self.bottom_clock.setText("")
            return
        w = f"{info.white} ({info.white_rating})" if info.white_rating else info.white
        b = f"{info.black} ({info.black_rating})" if info.black_rating else info.black
        flipped = self.board_widget.flipped()
        self.top_player.setText(w if flipped else b)
        self.bottom_player.setText(b if flipped else w)
        self._show_clocks()

    def _show_clocks(self) -> None:
        if not self._current:
            return
        wc, bc = (_fmt_clock(c) for c in self._current.clocks)
        flipped = self.board_widget.flipped()
        self.top_clock.setText(wc if flipped else bc)
        self.bottom_clock.setText(bc if flipped else wc)

    def _tick_clocks(self) -> None:
        st = self._current
        if not st or st.result or None in st.clocks or not st.tree.live_moves():
            return
        side = 0 if st.tree.live_node().board().turn == chess.WHITE else 1
        st.clocks[side] = max(0.0, st.clocks[side] - 0.1)
        self._show_clocks()

    def refresh_position(self) -> None:
        tree = self.tree
        board = tree.board()
        self.board_widget.set_board(board, tree.cursor.move if tree.cursor.parent else None)
        self.moves_panel.render_tree(tree, self._live_label())
        self._update_players()
        if self._own_game_active():
            if self.engine is not None:
                self.engine.stop()
            self.engine_panel.show_message(OWN_GAME_MSG)
            self.stats_panel.show_message(OWN_GAME_MSG)
            self._explorer_req += 1  # drop in-flight lookups
            return
        if self.engine is not None:
            self.engine.analyze(board)
        self.stats_panel.show_loading()
        self._explorer_timer.start(EXPLORER_DEBOUNCE_MS)

    def _own_game_active(self) -> bool:
        st = self._current
        if st is None or st.result is not None:
            return False
        mine = self.settings.my_lichess_username if st.info.site == "lichess" else self.settings.my_chesscom_username
        mine = mine.strip().lower()
        return bool(mine) and mine in (st.info.white.lower(), st.info.black.lower())

    def _set_status(self, text: str, error: bool = False) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet("color:#b03030;" if error else "color:#333;")
        self.statusBar().showMessage(text)

    # ----------------------------------------------------------- navigation
    def on_user_move(self, move: chess.Move) -> None:
        if move not in self.tree.board().legal_moves:
            return
        self.tree.play_user_move(move)
        self.refresh_position()

    def _on_node_clicked(self, node) -> None:
        self.tree.go(node)
        self.refresh_position()

    def step_back(self) -> None:
        self.tree.back()
        self.refresh_position()

    def step_forward(self) -> None:
        self.tree.forward()
        self.refresh_position()

    def go_start(self) -> None:
        self.tree.go(self.tree.game)
        self.refresh_position()

    def go_live(self) -> None:
        if self._pending is not None:
            self._save_current()
            self._current, self._pending = self._pending, None
            info = self._current.info
            self._set_status(f"Watching {info.white} vs {info.black}")
        self.tree.go_live()
        self.refresh_position()

    def flip_board(self) -> None:
        self.board_widget.set_flipped(not self.board_widget.flipped())
        self._update_players()

    # ---------------------------------------------------------------- files
    def _save_state(self, st: _GameState) -> None:
        if not self.settings.save_pgn or not st.tree.live_moves():
            return
        try:
            save_game_pgn(st.tree, st.info, st.result or "*", self.settings.effective_pgn_dir())
        except OSError as exc:
            self._set_status(f"Couldn't save PGN: {exc}", error=True)

    def _save_current(self) -> None:
        if self._current is not None:
            self._save_state(self._current)

    def open_pgn_file(self, path: Path) -> None:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        game = chess.pgn.read_game(io.StringIO(text))
        if game is None:
            self._set_status("That file has no PGN game in it.", error=True)
            return
        self._stop_source()
        self._save_current()
        h = game.headers
        fen = h.get("FEN")
        info = GameInfo("file", Path(path).stem, h.get("Site", ""), h.get("White", "?"), h.get("Black", "?"),
                        int(h["WhiteElo"]) if h.get("WhiteElo", "").isdigit() else None,
                        int(h["BlackElo"]) if h.get("BlackElo", "").isdigit() else None,
                        h.get("TimeControl", ""), False, fen)
        st = _GameState(info)
        st.tree.sync_live([m.uci() for m in game.mainline_moves()])
        st.tree.go_live()
        st.result = h.get("Result", "*")
        self._current, self._pending = st, None
        self._set_status(f"Opened {Path(path).name}")
        self.refresh_position()

    def _open_pgn_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open PGN", str(self.settings.effective_pgn_dir()), "PGN (*.pgn)")
        if path:
            self.open_pgn_file(Path(path))

    def _open_games_folder(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        d = self.settings.effective_pgn_dir()
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    # ------------------------------------------------------------- settings
    def _persist(self) -> None:
        try:
            save_settings(self.settings, self.settings_file)
        except OSError:
            pass

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if not dlg.exec():
            return
        old = self.settings
        new = dlg.result_settings()
        self.settings = new
        self._persist()
        self.explorer.set_token(new.lichess_token or None)
        if (old.engine_path, old.engine_threads, old.engine_hash_mb) != (new.engine_path, new.engine_threads, new.engine_hash_mb):
            self._restart_engine()
        else:
            self.refresh_position()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._stop_source()
        self._save_current()
        if self.engine is not None:
            self.engine.close()
            self.engine = None
        self._closed = True
        self._clock_timer.stop()
        self._explorer_timer.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)
