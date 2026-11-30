import io
import json
from pathlib import Path

import chess
import chess.pgn

from chessviewer.core.tcn import ALPHABET, decode_tcn

FIX = Path(__file__).parent.parent / "fixtures"


def test_decodes_live_game_matches_pgn():
    data = json.loads((FIX / "chesscom_callback_finished.json").read_text())
    ucis = decode_tcn(data["game"]["moveList"])
    assert len(ucis) == 112
    pgn = chess.pgn.read_game(io.StringIO((FIX / "chesscom_188409266312.pgn").read_text()))
    assert ucis == [m.uci() for m in pgn.mainline_moves()]


def test_decodes_daily_game_all_legal():
    data = json.loads((FIX / "chesscom_callback_daily_ongoing.json").read_text())
    ucis = decode_tcn(data["game"]["moveList"])
    assert len(ucis) == 50
    board = chess.Board()
    for u in ucis:
        board.push_uci(u)  # raises if illegal


def _enc(sq: int) -> str:
    return ALPHABET[sq]


def test_promotion_to_queen_and_knight():
    # e7 (52) -> e8: straight promotion; promo index encodes piece + direction
    # b = 64 + piece_idx*3 + (dir+1) where dir: -1 left capture, 0 straight, +1 right capture
    straight_queen = _enc(chess.E7) + ALPHABET[64 + 0 * 3 + 1]
    capture_right_knight = _enc(chess.E7) + ALPHABET[64 + 1 * 3 + 2]
    assert decode_tcn(straight_queen) == ["e7e8q"]
    assert decode_tcn(capture_right_knight) == ["e7f8n"]


def test_black_promotion():
    assert decode_tcn(_enc(chess.D2) + ALPHABET[64 + 2 * 3 + 0]) == ["d2c1r"]


def test_empty_move_list():
    assert decode_tcn("") == []
