"""Move list (bottom right): live mainline with user variations in parentheses."""
from __future__ import annotations

import html

import chess.pgn
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPushButton, QTextBrowser, QVBoxLayout, QWidget

from ..core.gametree import GameTree


class MovesPanel(QWidget):
    nodeClicked = Signal(object)  # chess.pgn.GameNode
    liveClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(lambda url: self.activate_link(url.toString()))
        root.addWidget(self.view, 1)
        self.live_button = QPushButton("▶ Live")
        self.live_button.setStyleSheet("background:#c0392b;color:white;font-weight:bold;padding:6px;")
        self.live_button.clicked.connect(self.liveClicked.emit)
        self.live_button.hide()
        root.addWidget(self.live_button)
        self._nodes: dict[str, chess.pgn.GameNode] = {}

    def link_for(self, node: chess.pgn.GameNode) -> str:
        key = f"n{id(node)}"
        self._nodes[key] = node
        return key

    def activate_link(self, key: str) -> None:
        node = self._nodes.get(key)
        if node is not None:
            self.nodeClicked.emit(node)

    def _move_html(self, node: chess.pgn.GameNode, cursor, live, force_number: bool) -> str:
        board = node.parent.board()
        prefix = ""
        if board.turn == chess.WHITE:
            prefix = f"{board.fullmove_number}. "
        elif force_number:
            prefix = f"{board.fullmove_number}... "
        san = html.escape(node.san())
        style = "text-decoration:none;color:#222;"
        if node is cursor:
            style = "text-decoration:none;color:white;background:#3b6fb6;"
        elif node is live:
            style += "font-weight:bold;"
        return f'{prefix}<a href="{self.link_for(node)}" style="{style}">{san}</a> '

    def _line_html(self, start: chess.pgn.GameNode, cursor, live, force_first: bool) -> str:
        out = []
        node = start
        force = force_first
        while node is not None:
            out.append(self._move_html(node, cursor, live, force))
            force = False
            parent = node.parent
            # side lines branching at this point (siblings of node)
            if node is parent.variations[0]:
                for sib in parent.variations[1:]:
                    out.append('<span style="color:#777;">(' + self._line_html(sib, cursor, live, True).strip() + ")</span> ")
                    force = True
            node = node.variations[0] if node.variations else None
        return "".join(out)

    def render_tree(self, tree: GameTree, live_label: str | None) -> None:
        self._nodes.clear()
        body = ""
        if tree.game.variations:
            body = self._line_html(tree.game.variations[0], tree.cursor, tree.live_node(), False)
        self.view.setHtml(f'<div style="font-size:13pt;line-height:150%;">{body}</div>')
        if live_label:
            self.live_button.setText(live_label)
            self.live_button.show()
        else:
            self.live_button.hide()
        if tree.at_live():
            sb = self.view.verticalScrollBar()
            sb.setValue(sb.maximum())
