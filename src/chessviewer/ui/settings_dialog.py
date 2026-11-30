"""Settings dialog."""
from __future__ import annotations

import dataclasses

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSpinBox, QWidget,
)

from ..core.settings import Settings


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self._base = settings
        form = QFormLayout(self)

        self.token = QLineEdit(settings.lichess_token)
        self.token.setEchoMode(QLineEdit.Password)
        form.addRow("Lichess API token", self.token)
        hint = QLabel('Needed for Lichess opening stats. Create one (no permissions needed) at '
                      '<a href="https://lichess.org/account/oauth/token">lichess.org/account/oauth/token</a>.')
        hint.setOpenExternalLinks(True)
        hint.setWordWrap(True)
        form.addRow("", hint)

        self.my_lichess = QLineEdit(settings.my_lichess_username)
        self.my_chesscom = QLineEdit(settings.my_chesscom_username)
        form.addRow("My Lichess username", self.my_lichess)
        form.addRow("My chess.com username", self.my_chesscom)
        form.addRow("", QLabel("Engine and stats are hidden while one of your own games is in progress."))

        self.engine_path = QLineEdit(settings.engine_path)
        self.engine_path.setPlaceholderText("Bundled Stockfish")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_engine)
        row = QHBoxLayout(); row.addWidget(self.engine_path, 1); row.addWidget(browse)
        form.addRow("Engine (UCI)", row)
        self.threads = QSpinBox(); self.threads.setRange(0, 256); self.threads.setValue(settings.engine_threads)
        self.threads.setSpecialValueText("Auto")
        form.addRow("Engine threads", self.threads)
        self.hash = QSpinBox(); self.hash.setRange(16, 65536); self.hash.setSingleStep(64)
        self.hash.setValue(settings.engine_hash_mb); self.hash.setSuffix(" MB")
        form.addRow("Engine hash", self.hash)

        self.save_pgn = QCheckBox("Save every watched game as PGN")
        self.save_pgn.setChecked(settings.save_pgn)
        form.addRow("", self.save_pgn)
        self.pgn_dir = QLineEdit(settings.pgn_dir)
        self.pgn_dir.setPlaceholderText(str(settings.effective_pgn_dir()))
        form.addRow("PGN folder", self.pgn_dir)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse_engine(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a UCI engine")
        if path:
            self.engine_path.setText(path)

    def result_settings(self) -> Settings:
        return dataclasses.replace(
            self._base,
            lichess_token=self.token.text().strip(),
            my_lichess_username=self.my_lichess.text().strip(),
            my_chesscom_username=self.my_chesscom.text().strip(),
            engine_path=self.engine_path.text().strip(),
            engine_threads=self.threads.value(),
            engine_hash_mb=self.hash.value(),
            save_pgn=self.save_pgn.isChecked(),
            pgn_dir=self.pgn_dir.text().strip(),
        )
