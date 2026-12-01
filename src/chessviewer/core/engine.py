"""Generic UCI engine analysis running on a background thread."""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable

import chess
import chess.engine

MAX_PV_PLIES = 12
EMIT_INTERVAL_S = 0.2


@dataclass
class EngineLine:
    rank: int
    score_cp: int | None  # white's point of view
    mate: int | None      # white's point of view; positive = white mates
    depth: int
    san_moves: list[str]


@dataclass
class EngineSnapshot:
    fen: str
    depth: int
    lines: list[EngineLine]
    nps: int | None = None


def format_score(line: EngineLine) -> str:
    if line.mate is not None:
        return f"#{line.mate}"
    cp = line.score_cp or 0
    return "0.00" if cp == 0 else f"{cp / 100:+.2f}"


class EngineAnalyzer:
    """Owns one UCI engine process; ``analyze`` restarts infinite analysis on a new position.

    Callbacks are invoked on the analyzer's worker thread.
    """

    def __init__(self, path: str, on_update: Callable[[EngineSnapshot], None],
                 on_error: Callable[[str], None], threads: int, hash_mb: int = 256, multipv: int = 10):
        self.path = path
        self.on_update = on_update
        self.on_error = on_error
        self.threads = max(1, threads)
        self.hash_mb = hash_mb
        self.multipv = multipv
        self._q: queue.Queue = queue.Queue()
        self._current: chess.engine.SimpleAnalysisResult | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.name = "Engine"

    # --- public, thread-safe ------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="engine", daemon=True)
        self._thread.start()

    def analyze(self, board: chess.Board) -> None:
        self._q.put(("analyze", board.copy(stack=False)))
        self._interrupt()

    def set_multipv(self, n: int) -> None:
        self._q.put(("multipv", n))
        self._interrupt()

    def stop(self) -> None:
        self._q.put(("stop", None))
        self._interrupt()

    def close(self) -> None:
        self._q.put(("quit", None))
        self._interrupt()
        if self._thread:
            self._thread.join(timeout=5)

    # --- worker -------------------------------------------------------------
    def _interrupt(self) -> None:
        with self._lock:
            if self._current is not None:
                try:
                    self._current.stop()
                except Exception:
                    pass

    def _open(self) -> chess.engine.SimpleEngine | None:
        try:
            eng = chess.engine.SimpleEngine.popen_uci(self.path, timeout=10)
            opts = {"Threads": self.threads, "Hash": self.hash_mb}
            eng.configure({k: v for k, v in opts.items() if k in eng.options})
            self.name = eng.id.get("name", "Engine")
            return eng
        except Exception as exc:  # FileNotFoundError, EngineError, timeouts…
            self.on_error(f"Engine could not start ({self.path}): {exc}")
            return None

    def _run(self) -> None:
        engine: chess.engine.SimpleEngine | None = None
        board: chess.Board | None = None
        while True:
            cmd, arg = self._q.get()
            # Coalesce: only the latest position matters.
            while True:
                if cmd == "quit":
                    break
                if cmd == "analyze":
                    board = arg
                elif cmd == "multipv":
                    self.multipv = arg
                elif cmd == "stop":
                    board = None
                try:
                    cmd, arg = self._q.get_nowait()
                except queue.Empty:
                    break
            if cmd == "quit":
                break
            if board is None:
                continue
            if board.is_game_over():
                self.on_update(EngineSnapshot(board.fen(), 0, []))
                continue
            if engine is None:
                engine = self._open()
                if engine is None:
                    continue
            try:
                self._analyze(engine, board)
            except chess.engine.EngineTerminatedError as exc:
                self.on_error(f"Engine stopped unexpectedly: {exc}")
                engine = None
            except Exception as exc:
                self.on_error(f"Engine error: {exc}")
        if engine is not None:
            try:
                engine.quit()
            except Exception:
                pass

    def _analyze(self, engine: chess.engine.SimpleEngine, board: chess.Board) -> None:
        n = min(self.multipv, board.legal_moves.count())
        lines: dict[int, EngineLine] = {}
        last_emit = 0.0
        nps = None
        with engine.analysis(board, multipv=n) as an:
            with self._lock:
                self._current = an
            if not self._q.empty():
                an.stop()
            try:
                for info in an:
                    nps = info.get("nps", nps)
                    if "pv" not in info or "score" not in info:
                        continue
                    rank = info.get("multipv", 1)
                    score = info["score"].white()
                    b = board.copy(stack=False)
                    sans = []
                    for mv in info["pv"][:MAX_PV_PLIES]:
                        if not b.is_legal(mv):
                            break
                        sans.append(b.san(mv))
                        b.push(mv)
                    lines[rank] = EngineLine(rank, score.score(), score.mate(), info.get("depth", 0), sans)
                    now = time.monotonic()
                    complete = len(lines) >= n and rank == n
                    if (complete or now - last_emit >= EMIT_INTERVAL_S) and now - last_emit >= EMIT_INTERVAL_S / 2:
                        ordered = [lines[k] for k in sorted(lines)]
                        self.on_update(EngineSnapshot(board.fen(), ordered[0].depth, ordered, nps))
                        last_emit = now
            finally:
                with self._lock:
                    self._current = None
