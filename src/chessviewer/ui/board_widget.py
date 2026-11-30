"""Chessboard widget: draws a position and lets the user click moves."""
from __future__ import annotations

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QSizePolicy, QWidget

LIGHT = QColor("#f0d9b5")
DARK = QColor("#b58863")
LAST_MOVE = QColor(205, 210, 106, 170)
SELECTED = QColor(20, 85, 30, 120)
DOT = QColor(20, 85, 30, 110)
CHECK = QColor(220, 40, 40, 150)


class BoardWidget(QWidget):
    moveMade = Signal(object)  # chess.Move

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._board = chess.Board()
        self._last: chess.Move | None = None
        self._flipped = False
        self._selected: int | None = None
        self._pix_cache: dict[tuple[str, int], QPixmap] = {}
        self.setMinimumSize(240, 240)
        sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    # --- public -------------------------------------------------------------
    def set_board(self, board: chess.Board, last_move: chess.Move | None) -> None:
        self._board = board.copy(stack=False)
        self._last = last_move
        self._selected = None
        self.update()

    def set_flipped(self, flipped: bool) -> None:
        self._flipped = flipped
        self.update()

    def flipped(self) -> bool:
        return self._flipped

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt API)
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return w

    # --- geometry -----------------------------------------------------------
    def _geom(self) -> tuple[float, float, float]:
        side = min(self.width(), self.height())
        sq = side / 8.0
        return (self.width() - side) / 2.0, (self.height() - side) / 2.0, sq

    def square_rect(self, square: int) -> QRectF:
        x0, y0, sq = self._geom()
        f, r = chess.square_file(square), chess.square_rank(square)
        col, row = (7 - f, r) if self._flipped else (f, 7 - r)
        return QRectF(x0 + col * sq, y0 + row * sq, sq, sq)

    def square_at(self, pos) -> int | None:
        x0, y0, sq = self._geom()
        col = int((pos.x() - x0) // sq)
        row = int((pos.y() - y0) // sq)
        if not (0 <= col < 8 and 0 <= row < 8):
            return None
        f, r = (7 - col, row) if self._flipped else (col, 7 - row)
        return chess.square(f, r)

    # --- painting -----------------------------------------------------------
    def _piece_pixmap(self, piece: chess.Piece, size: int) -> QPixmap:
        key = (piece.symbol(), size)
        pm = self._pix_cache.get(key)
        if pm is None:
            svg = chess.svg.piece(piece).encode()
            renderer = QSvgRenderer(QByteArray(svg))
            pm = QPixmap(size, size)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            renderer.render(p)
            p.end()
            self._pix_cache[key] = pm
        return pm

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        _, _, sq = self._geom()
        legal_targets = set()
        if self._selected is not None:
            legal_targets = {m.to_square for m in self._board.legal_moves if m.from_square == self._selected}
        king_in_check = self._board.king(self._board.turn) if self._board.is_check() else None
        font = QFont()
        font.setPixelSize(max(8, int(sq * 0.16)))
        font.setBold(True)
        p.setFont(font)
        for s in chess.SQUARES:
            rect = self.square_rect(s)
            light = (chess.square_file(s) + chess.square_rank(s)) % 2 == 1
            p.fillRect(rect, LIGHT if light else DARK)
            if self._last and s in (self._last.from_square, self._last.to_square):
                p.fillRect(rect, LAST_MOVE)
            if s == self._selected:
                p.fillRect(rect, SELECTED)
            if s == king_in_check:
                p.fillRect(rect, CHECK)
            piece = self._board.piece_at(s)
            if piece:
                pm = self._piece_pixmap(piece, int(sq))
                p.drawPixmap(rect.toRect(), pm)
            if s in legal_targets:
                p.setPen(Qt.NoPen)
                p.setBrush(DOT)
                r = sq * (0.42 if piece else 0.16)
                if piece:
                    p.setBrush(Qt.NoBrush)
                    pen = p.pen(); pen.setColor(DOT); pen.setWidthF(sq * 0.08); pen.setStyle(Qt.SolidLine)
                    p.setPen(pen)
                p.drawEllipse(rect.center(), r, r)
            # coordinates on the edge squares
            p.setPen(DARK if light else LIGHT)
            col_edge = (chess.square_rank(s) == (7 if self._flipped else 0))
            row_edge = (chess.square_file(s) == (7 if self._flipped else 0))
            if col_edge:
                p.drawText(rect.adjusted(0, 0, -3, -1), Qt.AlignRight | Qt.AlignBottom, chess.FILE_NAMES[chess.square_file(s)])
            if row_edge:
                p.drawText(rect.adjusted(3, 1, 0, 0), Qt.AlignLeft | Qt.AlignTop, chess.RANK_NAMES[chess.square_rank(s)])
        p.end()

    # --- input --------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            self._selected = None
            self.update()
            return
        s = self.square_at(event.position() if hasattr(event, "position") else QPointF(event.pos()))
        if s is None:
            return
        piece = self._board.piece_at(s)
        if self._selected is not None and s != self._selected:
            move = chess.Move(self._selected, s)
            moving = self._board.piece_at(self._selected)
            if moving and moving.piece_type == chess.PAWN and chess.square_rank(s) in (0, 7):
                move.promotion = chess.QUEEN
            if move in self._board.legal_moves:
                self._selected = None
                self.update()
                self.moveMade.emit(move)
                return
        if piece and piece.color == self._board.turn and s != self._selected:
            self._selected = s
        else:
            self._selected = None
        self.update()
