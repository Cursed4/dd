"""Game tree: the live game is the mainline, user explorations are variations."""
from __future__ import annotations

import chess
import chess.pgn


class GameTree:
    def __init__(self, start_fen: str | None = None) -> None:
        self.game = chess.pgn.Game()
        if start_fen and start_fen != chess.STARTING_FEN:
            self.game.setup(chess.Board(start_fen))
        self.cursor: chess.pgn.GameNode = self.game
        self._live_path: list[chess.pgn.GameNode] = []

    # --- live mainline -------------------------------------------------
    # The live game is tracked explicitly (``_live_path``) because a user's
    # exploratory move at the live position can temporarily be the first
    # child of the live node.
    def live_node(self) -> chess.pgn.GameNode:
        return self._live_path[-1] if self._live_path else self.game

    def live_moves(self) -> list[chess.Move]:
        return [n.move for n in self._live_path]

    def at_live(self) -> bool:
        return self.cursor is self.live_node()

    def go_live(self) -> None:
        self.cursor = self.live_node()

    def sync_live(self, ucis: list[str]) -> int:
        """Bring the live mainline up to date with the full live move list.

        Returns the number of moves appended. Raises ValueError if the known
        live moves disagree with ``ucis`` or a move is illegal.
        """
        if len(ucis) < len(self._live_path):
            raise ValueError("live move list got shorter (takeback)")
        was_live = self.at_live()
        added = 0
        for i, uci in enumerate(ucis):
            parent = self._live_path[i - 1] if i > 0 else self.game
            try:
                move = parent.board().parse_uci(uci)
            except ValueError as exc:
                raise ValueError(f"illegal live move {uci} at ply {i + 1}") from exc
            if i < len(self._live_path):
                if self._live_path[i].move != move:
                    raise ValueError(f"live move {uci} at ply {i + 1} conflicts with known game")
                continue
            node = parent.variation(move) if parent.has_variation(move) else parent.add_variation(move)
            parent.promote_to_main(move)
            self._live_path.append(node)
            added += 1
        if was_live:
            self.go_live()
        return added

    # --- navigation ----------------------------------------------------
    def go(self, node: chess.pgn.GameNode) -> None:
        self.cursor = node

    def back(self) -> None:
        if self.cursor.parent is not None:
            self.cursor = self.cursor.parent

    def forward(self) -> None:
        nxt = self.cursor.next()
        if nxt is not None:
            self.cursor = nxt

    def play_user_move(self, move: chess.Move) -> None:
        if self.cursor.has_variation(move):
            self.cursor = self.cursor.variation(move)
        else:
            self.cursor = self.cursor.add_variation(move)

    def board(self) -> chess.Board:
        return self.cursor.board()
