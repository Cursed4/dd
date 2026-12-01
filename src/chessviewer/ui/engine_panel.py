"""Engine lines panel (top right)."""
from __future__ import annotations

import chess
from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QListWidget, QVBoxLayout, QWidget

from ..core.engine import EngineSnapshot, format_score

MULTIPV_CHOICES = (1, 3, 5, 10)


def numbered_line(fen: str, sans: list[str]) -> str:
    board = chess.Board(fen)
    num, white = board.fullmove_number, board.turn == chess.WHITE
    out = []
    for i, san in enumerate(sans):
        if white:
            out.append(f"{num}. {san}")
        elif i == 0:
            out.append(f"{num}... {san}")
        else:
            out.append(san)
        if not white:
            num += 1
        white = not white
    return " ".join(out)


class EnginePanel(QWidget):
    multipvChanged = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.header = QLabel("Engine")
        self.header.setStyleSheet("font-weight:bold;")
        top.addWidget(self.header, 1)
        top.addWidget(QLabel("Lines"))
        self.multipv_box = QComboBox()
        for n in MULTIPV_CHOICES:
            self.multipv_box.addItem(str(n))
        self.multipv_box.setCurrentText("10")
        self.multipv_box.currentTextChanged.connect(lambda t: self.multipvChanged.emit(int(t)))
        top.addWidget(self.multipv_box)
        root.addLayout(top)
        self.lines_view = QListWidget()
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.lines_view.setFont(mono)
        self.lines_view.setWordWrap(False)
        root.addWidget(self.lines_view, 1)

    def set_multipv(self, n: int) -> None:
        self.multipv_box.blockSignals(True)
        self.multipv_box.setCurrentText(str(n))
        self.multipv_box.blockSignals(False)

    def show_message(self, text: str) -> None:
        self.header.setText("Engine")
        self.lines_view.clear()
        self.lines_view.addItem(text)

    def show_snapshot(self, s: EngineSnapshot, engine_name: str) -> None:
        nps = f" · {s.nps / 1e6:.1f}M nodes/s" if s.nps else ""
        self.header.setText(f"{engine_name} · depth {s.depth}{nps}")
        self.lines_view.clear()
        if not s.lines:
            board = chess.Board(s.fen)
            self.lines_view.addItem("Game over" if board.is_game_over() else "Thinking…")
            return
        for line in s.lines:
            self.lines_view.addItem(f"{format_score(line):<7} {numbered_line(s.fen, line.san_moves)}")
