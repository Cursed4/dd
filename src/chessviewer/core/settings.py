"""User settings stored as JSON."""
from __future__ import annotations

import dataclasses
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    lichess_token: str = ""
    engine_path: str = ""          # "" = bundled Stockfish
    engine_threads: int = 0        # 0 = auto (cores - 1)
    engine_hash_mb: int = 256
    multipv: int = 10
    explorer_source: str = "lichess"   # "lichess" or "masters"
    explorer_ratings: list[int] = field(default_factory=lambda: [1800, 2000, 2200])
    explorer_speeds: list[str] = field(default_factory=lambda: ["blitz", "rapid", "classical"])
    save_pgn: bool = True
    pgn_dir: str = ""              # "" = ~/Documents/LiveChessViewer/games
    my_lichess_username: str = ""
    my_chesscom_username: str = ""

    def effective_threads(self) -> int:
        return self.engine_threads if self.engine_threads > 0 else max(1, (os.cpu_count() or 2) - 1)

    def effective_pgn_dir(self) -> Path:
        return Path(self.pgn_dir) if self.pgn_dir else Path.home() / "Documents" / "LiveChessViewer" / "games"


def settings_path() -> Path:
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "LiveChessViewer" / "settings.json"
    return Path.home() / ".config" / "live-chess-viewer" / "settings.json"


def load_settings(path: Path | None = None) -> Settings:
    path = path or settings_path()
    defaults = Settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaults
    if not isinstance(data, dict):
        return defaults
    values = {}
    for f in dataclasses.fields(Settings):
        if f.name not in data:
            continue
        default = getattr(defaults, f.name)
        v = data[f.name]
        if isinstance(default, bool) != isinstance(v, bool) or not isinstance(v, type(default)):
            continue
        values[f.name] = v
    return Settings(**values)


def save_settings(s: Settings, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dataclasses.asdict(s), indent=2), encoding="utf-8")
    tmp.replace(path)
