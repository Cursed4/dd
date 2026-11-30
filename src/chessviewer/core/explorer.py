"""Lichess opening explorer client (masters and Lichess games databases)."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Literal

import httpx

BASE = "https://explorer.lichess.ovh"
HEADERS = {"User-Agent": "live-chess-viewer"}


def _pct(part: int, total: int) -> float:
    return 100.0 * part / total if total else 0.0


@dataclass
class _WDB:
    white: int
    draws: int
    black: int

    @property
    def total(self) -> int:
        return self.white + self.draws + self.black

    @property
    def white_pct(self) -> float:
        return _pct(self.white, self.total)

    @property
    def draw_pct(self) -> float:
        return _pct(self.draws, self.total)

    @property
    def black_pct(self) -> float:
        return _pct(self.black, self.total)


@dataclass
class ExplorerMove(_WDB):
    san: str = ""
    uci: str = ""


@dataclass
class ExplorerResult(_WDB):
    moves: list[ExplorerMove] = field(default_factory=list)
    opening: str | None = None


@dataclass(frozen=True)
class ExplorerQuery:
    source: Literal["masters", "lichess"]
    ratings: tuple[int, ...] = ()
    speeds: tuple[str, ...] = ()


class ExplorerError(Exception):
    def __init__(self, message: str, retry_after_s: float | None = None):
        super().__init__(message)
        self.message = message
        self.retry_after_s = retry_after_s


class ExplorerClient:
    RATING_BUCKETS = (0, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500)
    SPEEDS = ("ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence")
    MAX_MOVES = 20
    CACHE_SIZE = 2000
    NEED_TOKEN = ("Lichess games need a free Lichess API token — add it in Settings "
                  "(or switch to Masters).")

    def __init__(self, client: httpx.Client, token: str | None = None):
        self.client = client
        self.token = token or None
        self._cache: OrderedDict[tuple[str, ExplorerQuery], ExplorerResult] = OrderedDict()
        self._auth_failed = False

    def set_token(self, token: str | None) -> None:
        self.token = token or None
        self._auth_failed = False

    def lookup(self, fen: str, q: ExplorerQuery) -> ExplorerResult:
        key = (fen, q)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        if q.source == "lichess" and self._auth_failed:
            raise ExplorerError(self.NEED_TOKEN)
        params = {"fen": fen, "moves": str(self.MAX_MOVES)}
        if q.source == "lichess":
            params["variant"] = "standard"
            if q.ratings:
                params["ratings"] = ",".join(map(str, q.ratings))
            if q.speeds:
                params["speeds"] = ",".join(q.speeds)
        headers = dict(HEADERS)
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            r = self.client.get(f"{BASE}/{q.source}", params=params, headers=headers, timeout=15.0)
        except httpx.HTTPError as exc:
            raise ExplorerError("Opening stats unavailable (no connection).") from exc
        if r.status_code == 401:
            if q.source == "lichess":
                self._auth_failed = True
            raise ExplorerError(self.NEED_TOKEN)
        if r.status_code == 429:
            raise ExplorerError("Too many requests to the opening database; pausing for a minute.", 60)
        if r.status_code != 200:
            raise ExplorerError(f"Opening stats unavailable (HTTP {r.status_code}).")
        result = self._parse(r.json())
        self._cache[key] = result
        if len(self._cache) > self.CACHE_SIZE:
            self._cache.popitem(last=False)
        return result

    @staticmethod
    def _parse(d: dict) -> ExplorerResult:
        op = d.get("opening")
        return ExplorerResult(
            white=d.get("white", 0), draws=d.get("draws", 0), black=d.get("black", 0),
            moves=[ExplorerMove(m.get("white", 0), m.get("draws", 0), m.get("black", 0), m["san"], m["uci"])
                   for m in d.get("moves", [])],
            opening=f"{op['eco']} {op['name']}" if op else None,
        )
