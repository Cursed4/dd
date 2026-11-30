"""Save watched games as PGN files."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import chess
import chess.pgn

from .events import GameInfo
from .gametree import GameTree


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "unknown"


def save_game_pgn(tree: GameTree, info: GameInfo, result: str, directory: Path) -> Path:
    """Write the live mainline (no user variations). Re-saving the same game overwrites it."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    existing = sorted(directory.glob(f"*_{_safe(info.site)}_*_{_safe(info.game_id)}.pgn"))
    if existing:
        path = existing[0]
    else:
        date = dt.date.today().isoformat()
        path = directory / f"{date}_{_safe(info.site)}_{_safe(info.white)}-vs-{_safe(info.black)}_{_safe(info.game_id)}.pgn"

    game = chess.pgn.Game()
    if info.start_fen and info.start_fen != chess.STARTING_FEN:
        game.setup(chess.Board(info.start_fen))
    game.headers["Event"] = f"{'Rated' if info.rated else 'Casual'} {info.time_control} game".strip()
    game.headers["Site"] = info.url
    game.headers["Date"] = dt.date.today().strftime("%Y.%m.%d")
    game.headers["White"] = info.white
    game.headers["Black"] = info.black
    if info.white_rating:
        game.headers["WhiteElo"] = str(info.white_rating)
    if info.black_rating:
        game.headers["BlackElo"] = str(info.black_rating)
    if info.time_control:
        game.headers["TimeControl"] = info.time_control
    game.headers["Result"] = result
    node = game
    for mv in tree.live_moves():
        node = node.add_main_variation(mv)
    path.write_text(str(game) + "\n", encoding="utf-8")
    return path
