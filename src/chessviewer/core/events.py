"""Events that game sources emit (from worker threads) to the UI."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Protocol

USER_AGENT = "live-chess-viewer"


@dataclass
class GameInfo:
    site: str
    game_id: str
    url: str
    white: str
    black: str
    white_rating: int | None
    black_rating: int | None
    time_control: str
    rated: bool
    start_fen: str | None = None


@dataclass
class MovesUpdate:
    game_id: str
    ucis: list[str]
    white_clock_s: float | None = None
    black_clock_s: float | None = None


@dataclass
class GameEnded:
    game_id: str
    result: str  # "1-0", "0-1", "1/2-1/2" or "*"
    reason: str


@dataclass
class Waiting:
    message: str


@dataclass
class SourceError:
    message: str
    fatal: bool


Emit = Callable[[object], None]


class GameSource(Protocol):
    def run(self, emit: Emit, stop: threading.Event) -> None:
        """Blocking; called on a worker thread. Returns when done or ``stop`` is set."""
