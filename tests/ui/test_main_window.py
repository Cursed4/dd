import json
import threading
from pathlib import Path

import chess
import httpx
import pytest

from chessviewer.core.engine import EngineSnapshot
from chessviewer.core.events import GameEnded, GameInfo, MovesUpdate, SourceError, Waiting
from chessviewer.core.settings import Settings
from chessviewer.ui.main_window import MainWindow

FIX = Path(__file__).parent.parent / "fixtures"
MASTERS = json.loads((FIX / "explorer_masters_e4.json").read_text())


class FakeEngine:
    instances = []

    def __init__(self, path, on_update, on_error, threads, hash_mb=256, multipv=10):
        self.analyzed = []
        self.stopped = 0
        self.multipv = multipv
        self.on_update = on_update
        self.name = "FakeFish"
        FakeEngine.instances.append(self)

    def start(self): pass
    def analyze(self, board): self.analyzed.append(board.fen())
    def set_multipv(self, n): self.multipv = n
    def stop(self): self.stopped += 1
    def close(self): pass


class FakeSource:
    def __init__(self): self.stopped = threading.Event()
    def run(self, emit, stop): stop.wait(5)


def info(gid="g1", white="Alice", black="Bob", site="lichess"):
    return GameInfo(site, gid, f"https://lichess.org/{gid}", white, black, 2000, 2100, "blitz", True)


@pytest.fixture
def win(qtbot, tmp_path):
    FakeEngine.instances.clear()
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=MASTERS)))
    s = Settings(pgn_dir=str(tmp_path / "games"), explorer_source="masters", my_lichess_username="Me")
    w = MainWindow(s, http, engine_factory=FakeEngine, source_factory=lambda req: FakeSource(),
                   settings_file=tmp_path / "settings.json")
    qtbot.addWidget(w)
    w.show()
    yield w
    w.close()


def moves(gid, *ucis):
    return MovesUpdate(gid, list(ucis))


def test_live_moves_follow_when_at_live(win):
    win.handle_event(info())
    win.handle_event(moves("g1", "e2e4"))
    win.handle_event(moves("g1", "e2e4", "e7e5"))
    assert win.tree.at_live()
    assert win.board_widget._board.fen() == win.tree.live_node().board().fen()
    assert win.moves_panel.live_button.isHidden()
    assert FakeEngine.instances[0].analyzed[-1] == win.tree.live_node().board().fen()


def test_exploring_shows_live_button_and_stays(win):
    win.handle_event(info())
    win.handle_event(moves("g1", "e2e4", "e7e5"))
    win.step_back()
    shown = win.board_widget._board.fen()
    win.handle_event(moves("g1", "e2e4", "e7e5", "g1f3"))
    assert win.board_widget._board.fen() == shown
    assert not win.moves_panel.live_button.isHidden()
    assert "move 2" in win.moves_panel.live_button.text()
    win.moves_panel.live_button.click()
    assert win.tree.at_live()
    assert win.moves_panel.live_button.isHidden()


def test_user_move_on_board_creates_variation(win):
    win.handle_event(info())
    win.handle_event(moves("g1", "e2e4"))
    win.board_widget.moveMade.emit(chess.Move.from_uci("c7c5"))
    assert win.tree.cursor.move == chess.Move.from_uci("c7c5")
    assert [m.uci() for m in win.tree.live_moves()] == ["e2e4"]


def test_explorer_result_reaches_stats_panel(win, qtbot):
    win.handle_event(info())
    win.handle_event(moves("g1", "e2e4"))
    qtbot.waitUntil(lambda: win.stats_panel.table.rowCount() == len(MASTERS["moves"]), timeout=3000)


def test_own_game_blanks_engine_and_stats(win):
    win.handle_event(info(white="me"))
    win.handle_event(moves("g1", "e2e4"))
    assert "own game" in win.engine_panel.lines_view.item(0).text().lower()
    assert "own game" in win.stats_panel.message_label.text().lower()
    n = len(FakeEngine.instances[0].analyzed)
    win.handle_event(moves("g1", "e2e4", "e7e5"))
    assert len(FakeEngine.instances[0].analyzed) == n
    win.handle_event(GameEnded("g1", "1-0", "mate"))
    assert len(FakeEngine.instances[0].analyzed) == n + 1


def test_game_end_saves_pgn(win, tmp_path):
    win.handle_event(info())
    win.handle_event(moves("g1", "e2e4", "e7e5"))
    win.handle_event(GameEnded("g1", "0-1", "resign"))
    files = list((tmp_path / "games").glob("*.pgn"))
    assert len(files) == 1 and "0-1" in files[0].read_text()
    assert "0-1" in win.statusBar().currentMessage()


def test_next_game_waits_while_exploring(win):
    win.handle_event(info("g1"))
    win.handle_event(moves("g1", "e2e4", "e7e5"))
    win.handle_event(GameEnded("g1", "1-0", "mate"))
    win.step_back()
    win.handle_event(info("g2", white="Carol"))
    win.handle_event(moves("g2", "d2d4"))
    assert win.info.game_id == "g1"
    assert "next game" in win.moves_panel.live_button.text().lower()
    win.moves_panel.live_button.click()
    assert win.info.game_id == "g2"
    assert [m.uci() for m in win.tree.live_moves()] == ["d2d4"]
    assert win.tree.at_live()


def test_next_game_switches_when_at_live(win):
    win.handle_event(info("g1"))
    win.handle_event(moves("g1", "e2e4"))
    win.handle_event(GameEnded("g1", "1-0", "mate"))
    win.handle_event(info("g2"))
    assert win.info.game_id == "g2"


def test_reconnect_resync_with_conflict_resets_tree(win):
    win.handle_event(info("g1"))
    win.handle_event(moves("g1", "e2e4"))
    win.handle_event(moves("g1", "d2d4", "d7d5"))
    assert [m.uci() for m in win.tree.live_moves()] == ["d2d4", "d7d5"]


def test_bad_input_shows_error(win):
    win.source_input.setText("hello world")
    win.watch_clicked()
    assert "couldn't understand" in win.status_label.text().lower()
    assert win._source_thread is None


def test_waiting_and_errors_shown(win):
    win.handle_event(Waiting("Waiting for x"))
    assert "Waiting for x" in win.status_label.text()
    win.handle_event(SourceError("boom", fatal=True))
    assert "boom" in win.status_label.text()


def test_engine_snapshot_for_other_position_ignored(win):
    win.handle_event(info())
    win.handle_event(moves("g1", "e2e4"))
    win.on_engine_update(EngineSnapshot(chess.Board().fen(), 5, []))
    assert "depth 5" not in win.engine_panel.header.text()
    win.on_engine_update(EngineSnapshot(win.tree.board().fen(), 7, []))
    assert "depth 7" in win.engine_panel.header.text()


def test_open_pgn(win, tmp_path):
    p = tmp_path / "g.pgn"
    p.write_text('[White "A"]\n[Black "B"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 1-0\n')
    win.open_pgn_file(p)
    assert [m.uci() for m in win.tree.live_moves()] == ["e2e4", "e7e5", "g1f3"]
    assert win.top_player.text().startswith("B") and win.bottom_player.text().startswith("A")


class CapturingSource:
    def __init__(self, store):
        self.store = store
    def run(self, emit, stop):
        self.store.append(emit)
        stop.wait(5)


def test_stale_source_events_are_ignored(qtbot, tmp_path):
    emits = []
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=MASTERS)))
    w = MainWindow(Settings(pgn_dir=str(tmp_path)), http, engine_factory=FakeEngine,
                   source_factory=lambda req: CapturingSource(emits), settings_file=tmp_path / "s.json")
    qtbot.addWidget(w)
    w.open_source("https://lichess.org/aaaaAAAA")
    qtbot.waitUntil(lambda: len(emits) == 1)
    w.open_source("https://lichess.org/bbbbBBBB")
    qtbot.waitUntil(lambda: len(emits) == 2)
    emits[1](info("bbbbBBBB"))
    qtbot.waitUntil(lambda: w.info is not None)
    emits[0](info("aaaaAAAA", white="Stale"))
    emits[0](SourceError("old boom", fatal=True))
    qtbot.wait(50)
    assert w.info.game_id == "bbbbBBBB"
    assert "old boom" not in w.status_label.text()
    w.close()


def test_conflicting_resync_keeps_explored_position(win):
    win.handle_event(info("g1"))
    win.handle_event(moves("g1", "e2e4", "e7e5", "g1f3"))
    win.step_back()
    shown = win.tree.board().fen()
    win.handle_event(moves("g1", "e2e4", "e7e5", "b1c3"))
    assert win.tree.board().fen() == shown
    assert [m.uci() for m in win.tree.live_moves()] == ["e2e4", "e7e5", "b1c3"]


def test_illegal_live_list_reports_error_and_keeps_game(win):
    win.handle_event(info("g1"))
    win.handle_event(moves("g1", "e2e4", "e7e5"))
    win.handle_event(moves("g1", "e2e4", "e7e5", "e2e4"))  # illegal
    assert [m.uci() for m in win.tree.live_moves()] == ["e2e4", "e7e5"]
    assert "out of sync" in win.status_label.text().lower()


def test_explorer_retries_after_rate_limit_pause(win):
    from chessviewer.core.explorer import ExplorerError
    win._explorer_timer.stop()
    win._on_explorer_done(win._explorer_req, None, ExplorerError("Too many", 0.05))
    assert win._explorer_timer.isActive()


def test_takeback_shortens_live_game(win):
    win.handle_event(info("g1"))
    win.handle_event(moves("g1", "e2e4", "e7e5", "g1f3"))
    win.handle_event(moves("g1", "e2e4", "e7e5"))
    assert [m.uci() for m in win.tree.live_moves()] == ["e2e4", "e7e5"]
    assert win.tree.at_live()
