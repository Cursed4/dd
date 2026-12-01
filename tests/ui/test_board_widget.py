import chess
from PySide6.QtCore import QPoint, Qt

from chessviewer.ui.board_widget import BoardWidget


def _center(w: BoardWidget, square: int) -> QPoint:
    r = w.square_rect(square)
    return r.center().toPoint()


def _make(qtbot, board=None, flipped=False):
    w = BoardWidget()
    qtbot.addWidget(w)
    w.resize(400, 400)
    w.show()
    w.set_board(board or chess.Board(), None)
    w.set_flipped(flipped)
    return w


def test_click_e2_then_e4_emits_move(qtbot):
    w = _make(qtbot)
    with qtbot.waitSignal(w.moveMade, timeout=1000) as sig:
        qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.E2))
        qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.E4))
    assert sig.args == [chess.Move.from_uci("e2e4")]


def test_illegal_target_emits_nothing(qtbot):
    w = _make(qtbot)
    got = []
    w.moveMade.connect(got.append)
    qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.E2))
    qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.E5))
    assert got == []


def test_clicking_other_own_piece_reselects(qtbot):
    w = _make(qtbot)
    got = []
    w.moveMade.connect(got.append)
    qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.E2))
    qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.G1))
    qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.F3))
    assert got == [chess.Move.from_uci("g1f3")]


def test_flipped_mapping(qtbot):
    w = _make(qtbot, flipped=True)
    top_left = w.square_rect(chess.H1)
    assert top_left.left() <= w.square_rect(chess.A8).left()
    assert top_left.top() < w.square_rect(chess.A8).top()
    assert w.square_at(top_left.center().toPoint()) == chess.H1


def test_promotion_defaults_to_queen(qtbot):
    b = chess.Board("8/4P1k1/8/8/8/8/8/4K3 w - - 0 1")
    w = _make(qtbot, b)
    with qtbot.waitSignal(w.moveMade, timeout=1000) as sig:
        qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.E7))
        qtbot.mouseClick(w, Qt.LeftButton, pos=_center(w, chess.E8))
    assert sig.args == [chess.Move.from_uci("e7e8q")]


def test_paints_without_error(qtbot):
    b = chess.Board(); b.push_san("e4")
    w = _make(qtbot, b)
    w.set_board(b, b.peek())
    img = w.grab()
    assert not img.isNull() and img.width() >= 380
