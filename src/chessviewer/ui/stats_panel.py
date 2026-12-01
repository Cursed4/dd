"""Opening stats below the board: W/D/B bar and the most-played next moves."""
from __future__ import annotations

import chess
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QRadioButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..core.explorer import ExplorerClient, ExplorerQuery, ExplorerResult

MAX_ROWS = 20
WHITE_BG, DRAW_BG, BLACK_BG = "#f4f4f4", "#a0a0a0", "#333333"


def format_count(n: int) -> str:
    if n >= 1_000_000:
        v = n / 1_000_000
        return f"{v:.1f}M" if v < 10 else f"{v:.0f}M"
    if n >= 1_000:
        v = n / 1_000
        return f"{v:.1f}k" if v < 10 else f"{v:.0f}k"
    return str(n)


class _Bar(QWidget):
    """Three proportional segments."""

    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.labels = []
        for bg, fg in ((WHITE_BG, "#000"), (DRAW_BG, "#000"), (BLACK_BG, "#fff")):
            lab = QLabel()
            lab.setAlignment(Qt.AlignCenter)
            lab.setMinimumHeight(26)
            lab.setStyleSheet(f"background:{bg};color:{fg};font-weight:bold;padding:2px;")
            lay.addWidget(lab)
            self.labels.append(lab)

    def set_values(self, w: float, d: float, b: float) -> None:
        lay = self.layout()
        for i, v in enumerate((w, d, b)):
            lay.setStretch(i, max(1, int(round(v * 10))))
            self.labels[i].setVisible(v > 0 or (w + d + b) == 0)


class StatsPanel(QWidget):
    queryChanged = Signal(object)  # ExplorerQuery
    moveClicked = Signal(object)   # chess.Move

    def __init__(self, query: ExplorerQuery, parent: QWidget | None = None):
        super().__init__(parent)
        self._board = chess.Board()
        self._suppress = False
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 4, 0, 0)

        self.bar = _Bar()
        self.white_label, self.draw_label, self.black_label = self.bar.labels
        root.addWidget(self.bar)

        controls = QHBoxLayout()
        self.source_masters = QRadioButton("Masters")
        self.source_lichess = QRadioButton("Lichess")
        controls.addWidget(self.source_masters)
        controls.addWidget(self.source_lichess)
        controls.addSpacing(10)
        controls.addWidget(QLabel("Rating"))
        self.rating_min = QComboBox()
        self.rating_max = QComboBox()
        for v in ExplorerClient.RATING_BUCKETS:
            self.rating_min.addItem(str(v))
            self.rating_max.addItem(str(v))
        controls.addWidget(self.rating_min)
        controls.addWidget(QLabel("–"))
        controls.addWidget(self.rating_max)
        self.speed_boxes: dict[str, QCheckBox] = {}
        for sp in ("bullet", "blitz", "rapid", "classical"):
            cb = QCheckBox(sp)
            self.speed_boxes[sp] = cb
            controls.addWidget(cb)
        controls.addStretch(1)
        root.addLayout(controls)

        self.opening_label = QLabel("")
        self.opening_label.setStyleSheet("color:#666;")
        root.addWidget(self.opening_label)
        self.message_label = QLabel("")
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet("color:#a33;")
        root.addWidget(self.message_label)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Move", "Games", "White", "Draw", "Black"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setToolTip("Double-click a move to play it on the board")
        self.table.cellDoubleClicked.connect(self._on_double_click)
        root.addWidget(self.table, 1)

        self._apply_query(query)
        for w in (self.source_masters, self.source_lichess):
            w.toggled.connect(self._emit_query)
        self.rating_min.currentIndexChanged.connect(self._emit_query)
        self.rating_max.currentIndexChanged.connect(self._emit_query)
        for cb in self.speed_boxes.values():
            cb.toggled.connect(self._emit_query)

    # --- query --------------------------------------------------------------
    def _apply_query(self, q: ExplorerQuery) -> None:
        self._suppress = True
        (self.source_lichess if q.source == "lichess" else self.source_masters).setChecked(True)
        ratings = q.ratings or (1800, 2000, 2200)
        self.rating_min.setCurrentText(str(min(ratings)))
        self.rating_max.setCurrentText(str(max(ratings)))
        speeds = q.speeds or ("blitz", "rapid", "classical")
        for sp, cb in self.speed_boxes.items():
            cb.setChecked(sp in speeds)
        self._suppress = False
        self._update_enabled()

    def _update_enabled(self) -> None:
        lichess = self.source_lichess.isChecked()
        for w in (self.rating_min, self.rating_max, *self.speed_boxes.values()):
            w.setEnabled(lichess)

    def current_query(self) -> ExplorerQuery:
        if not self.source_lichess.isChecked():
            return ExplorerQuery("masters")
        lo, hi = int(self.rating_min.currentText()), int(self.rating_max.currentText())
        if lo > hi:
            lo, hi = hi, lo
        ratings = tuple(b for b in ExplorerClient.RATING_BUCKETS if lo <= b <= hi)
        speeds = tuple(sp for sp, cb in self.speed_boxes.items() if cb.isChecked()) or ("blitz",)
        return ExplorerQuery("lichess", ratings=ratings, speeds=speeds)

    def _emit_query(self, *_):
        if self._suppress:
            return
        self._update_enabled()
        self.queryChanged.emit(self.current_query())

    # --- display ------------------------------------------------------------
    def show_message(self, text: str) -> None:
        self.message_label.setText(text)
        self.message_label.setVisible(bool(text))
        if text:
            self.table.setRowCount(0)
            self.bar.set_values(0, 0, 0)
            for lab, name in zip(self.bar.labels, ("White", "Draw", "Black")):
                lab.setText(f"{name} –")
            self.opening_label.setText("")

    def show_loading(self) -> None:
        self.opening_label.setText(self.opening_label.text() or "Loading opening stats…")

    def show_result(self, r: ExplorerResult, board: chess.Board) -> None:
        self._board = board.copy(stack=False)
        self.message_label.setText("")
        self.message_label.setVisible(False)
        self.white_label.setText(f"White {r.white_pct:.0f}%")
        self.draw_label.setText(f"Draw {r.draw_pct:.0f}%")
        self.black_label.setText(f"Black {r.black_pct:.0f}%")
        self.bar.set_values(r.white_pct, r.draw_pct, r.black_pct)
        self.opening_label.setText(r.opening or "")
        moves = r.moves[:MAX_ROWS]
        self.table.setRowCount(len(moves))
        for i, m in enumerate(moves):
            cells = [m.san, format_count(m.total), f"{m.white_pct:.0f}%", f"{m.draw_pct:.0f}%", f"{m.black_pct:.0f}%"]
            for j, text in enumerate(cells):
                it = QTableWidgetItem(text)
                it.setTextAlignment(Qt.AlignCenter)
                if j == 1:
                    it.setToolTip(f"{m.total:,} games")
                self.table.setItem(i, j, it)
            self.table.item(i, 0).setForeground(QBrush(QColor("#1a4f8b")))
        if r.total == 0:
            self.show_message("No games in this position.")
            self.message_label.setStyleSheet("color:#666;")
        else:
            self.message_label.setStyleSheet("color:#a33;")

    def _on_double_click(self, row: int, _col: int) -> None:
        item = self.table.item(row, 0)
        if item is None:
            return
        try:
            move = self._board.parse_san(item.text())
        except ValueError:
            return
        self.moveClicked.emit(move)
