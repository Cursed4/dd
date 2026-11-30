import os
import shutil
import threading
import time

import chess
import pytest

from chessviewer.core.engine import EngineAnalyzer, EngineLine, EngineSnapshot, format_score

SF = shutil.which("stockfish") or ("/usr/games/stockfish" if os.path.exists("/usr/games/stockfish") else None)
needs_sf = pytest.mark.skipif(SF is None, reason="stockfish not installed")


class Collector:
    def __init__(self):
        self.snaps: list[EngineSnapshot] = []
        self.errors: list[str] = []
        self.cv = threading.Condition()

    def on_update(self, s):
        with self.cv:
            self.snaps.append(s); self.cv.notify_all()

    def on_error(self, e):
        with self.cv:
            self.errors.append(e); self.cv.notify_all()

    def wait_for(self, pred, timeout=10.0):
        end = time.time() + timeout
        with self.cv:
            while not pred():
                left = end - time.time()
                if left <= 0:
                    return False
                self.cv.wait(left)
        return True


@needs_sf
def test_reports_ten_lines_from_start():
    c = Collector()
    eng = EngineAnalyzer(SF, c.on_update, c.on_error, threads=2, hash_mb=32)
    eng.start()
    try:
        eng.analyze(chess.Board())
        assert c.wait_for(lambda: any(len(s.lines) == 10 and s.depth >= 8 for s in c.snaps))
        s = [s for s in c.snaps if len(s.lines) == 10][-1]
        assert [l.rank for l in s.lines] == list(range(1, 11))
        assert all(l.san_moves for l in s.lines)
        assert s.fen == chess.Board().fen()
        assert len({l.san_moves[0] for l in s.lines}) == 10
    finally:
        eng.close()


@needs_sf
def test_reanalyze_switches_position():
    c = Collector()
    eng = EngineAnalyzer(SF, c.on_update, c.on_error, threads=1, hash_mb=16, multipv=3)
    eng.start()
    try:
        eng.analyze(chess.Board())
        c.wait_for(lambda: len(c.snaps) > 0)
        b = chess.Board(); b.push_san("e4")
        eng.analyze(b)
        assert c.wait_for(lambda: any(s.fen == b.fen() and s.depth >= 5 for s in c.snaps))
        late = [s for s in c.snaps if s.fen == b.fen()][-1]
        assert late.lines[0].san_moves[0] in {m for m in (b.san(x) for x in b.legal_moves)}
    finally:
        eng.close()


@needs_sf
def test_few_legal_moves():
    c = Collector()
    eng = EngineAnalyzer(SF, c.on_update, c.on_error, threads=1, hash_mb=16)
    eng.start()
    try:
        b = chess.Board("7k/8/8/8/8/8/6q1/7K w - - 0 1")  # only Kxg2 is legal
        n = b.legal_moves.count()
        eng.analyze(b)
        assert c.wait_for(lambda: any(s.fen == b.fen() and len(s.lines) == n for s in c.snaps))
    finally:
        eng.close()


@needs_sf
def test_game_over_position_reports_no_lines_without_error():
    c = Collector()
    eng = EngineAnalyzer(SF, c.on_update, c.on_error, threads=1, hash_mb=16)
    eng.start()
    try:
        mate = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
        eng.analyze(mate)
        assert c.wait_for(lambda: any(s.fen == mate.fen() for s in c.snaps))
        assert [s for s in c.snaps if s.fen == mate.fen()][-1].lines == []
        assert c.errors == []
    finally:
        eng.close()


def test_missing_engine_reports_error():
    c = Collector()
    eng = EngineAnalyzer("/nonexistent/stockfish", c.on_update, c.on_error, threads=1)
    eng.start()
    eng.analyze(chess.Board())
    assert c.wait_for(lambda: c.errors)
    assert "engine" in c.errors[0].lower()
    eng.close()


def test_format_score():
    assert format_score(EngineLine(1, 42, None, 10, ["e4"])) == "+0.42"
    assert format_score(EngineLine(1, -130, None, 10, ["e4"])) == "-1.30"
    assert format_score(EngineLine(1, 0, None, 10, ["e4"])) == "0.00"
    assert format_score(EngineLine(1, None, 3, 10, ["e4"])) == "#3"
    assert format_score(EngineLine(1, None, -2, 10, ["e4"])) == "#-2"
