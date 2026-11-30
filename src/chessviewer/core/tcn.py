"""Decode chess.com's TCN move encoding (the ``moveList`` field of its game data)."""
from __future__ import annotations

import chess

ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!?{~}(^)[_]@#$,./&-*++="
_PROMO = "qnrbkp"


def decode_tcn(move_list: str, start_fen: str | None = None) -> list[str]:
    """Return UCI moves for a TCN string. Two characters encode one move.

    ``start_fen`` is accepted for API symmetry; TCN squares are absolute so the
    start position isn't needed to decode.
    """
    ucis: list[str] = []
    for i in range(0, len(move_list) - 1, 2):
        a = ALPHABET.index(move_list[i])
        b = ALPHABET.index(move_list[i + 1])
        promo = ""
        if b > 63:
            promo = _PROMO[(b - 64) // 3]
            b = a + (-8 if a < 16 else 8) + (b - 1) % 3 - 1
        ucis.append(chess.square_name(a) + chess.square_name(b) + promo)
    return ucis
