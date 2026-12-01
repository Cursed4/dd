import chess
import pytest

from chessviewer.core.gametree import GameTree


def test_sync_appends_moves():
    t = GameTree()
    assert t.sync_live(["e2e4", "e7e5"]) == 2
    assert t.live_node().board().fen() == chess.Board(
        "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2").fen()
    assert t.at_live()


def test_sync_live_is_idempotent():
    t = GameTree()
    t.sync_live(["e2e4", "e7e5"])
    assert t.sync_live(["e2e4", "e7e5"]) == 0
    assert len(list(t.game.mainline_moves())) == 2


def test_sync_conflicting_prefix_raises():
    t = GameTree()
    t.sync_live(["e2e4", "e7e5"])
    with pytest.raises(ValueError):
        t.sync_live(["d2d4", "d7d5", "c2c4"])


def test_cursor_follows_live_only_when_at_live():
    t = GameTree()
    t.sync_live(["e2e4", "e7e5"])
    t.back()
    t.sync_live(["e2e4", "e7e5", "g1f3"])
    assert not t.at_live()
    assert t.cursor.move == chess.Move.from_uci("e2e4")
    t.go_live()
    assert t.at_live()
    assert t.cursor.move == chess.Move.from_uci("g1f3")


def test_user_move_creates_variation_not_mainline():
    t = GameTree()
    t.sync_live(["e2e4", "e7e5"])
    t.back()
    t.play_user_move(chess.Move.from_uci("c7c5"))
    assert t.cursor.move == chess.Move.from_uci("c7c5")
    assert not t.cursor.is_mainline()
    assert [m.uci() for m in t.game.mainline_moves()] == ["e2e4", "e7e5"]
    assert not t.at_live()


def test_user_move_reuses_existing_child():
    t = GameTree()
    t.sync_live(["e2e4", "e7e5"])
    t.back()
    t.play_user_move(chess.Move.from_uci("e7e5"))
    assert t.at_live()
    assert len(t.game.next().variations) == 1


def test_live_move_matching_user_variation_promotes():
    t = GameTree()
    t.sync_live(["e2e4"])
    t.play_user_move(chess.Move.from_uci("e7e5"))
    t.sync_live(["e2e4", "e7e5"])
    assert [m.uci() for m in t.game.mainline_moves()] == ["e2e4", "e7e5"]
    assert len(t.game.next().variations) == 1
    assert t.live_node().move == chess.Move.from_uci("e7e5")


def test_back_forward_and_board():
    t = GameTree()
    t.sync_live(["e2e4", "e7e5"])
    t.back(); t.back(); t.back()
    assert t.cursor is t.game
    t.forward()
    assert t.board().fen() == "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    assert t.cursor.move == chess.Move.from_uci("e2e4")


def test_custom_start_fen():
    t = GameTree(start_fen="7k/8/8/8/8/8/8/K6R w - - 0 1")
    t.sync_live(["h1h7"])
    assert t.board().piece_at(chess.H7) == chess.Piece(chess.ROOK, chess.WHITE)


def test_user_move_at_live_position_stays_a_side_line():
    t = GameTree()
    t.sync_live(["e2e4"])
    t.play_user_move(chess.Move.from_uci("c7c5"))
    assert t.live_node().move == chess.Move.from_uci("e2e4")
    assert not t.at_live()
    assert t.sync_live(["e2e4", "e7e5"]) == 1
    assert [m.uci() for m in t.game.mainline_moves()] == ["e2e4", "e7e5"]
    assert t.cursor.move == chess.Move.from_uci("c7c5")
    assert len(t.game.next().variations) == 2


def test_shorter_live_list_is_a_conflict():
    t = GameTree()
    t.sync_live(["e2e4", "e7e5", "g1f3"])
    with pytest.raises(ValueError):
        t.sync_live(["e2e4", "e7e5"])
