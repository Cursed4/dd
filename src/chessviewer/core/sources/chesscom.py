"""chess.com game sources.

Daily games and finished live games: ``/callback/{live|daily}/game/{id}``.
In-progress live games: ``/service/play/games/{id}`` gives a game-state URL
that returns the moves so far. None of these are official APIs and none need
a login (verified 2026-11-30); they may change without notice.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass

import chess
import httpx

from ..events import Emit, GameEnded, GameInfo, MovesUpdate, SourceError, Waiting
from ..tcn import decode_tcn

WWW = "https://www.chess.com"
PUB = "https://api.chess.com/pub"
HEADERS = {"User-Agent": "Mozilla/5.0 (live-chess-viewer)"}
_RESULTS = {"1-0", "0-1", "1/2-1/2"}


class _BadResponse(httpx.HTTPError):
    """chess.com answered 200 with something that isn't the expected JSON."""


def _json(r: httpx.Response):
    try:
        return r.json()
    except ValueError as exc:
        raise _BadResponse("unexpected response from chess.com") from exc


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_callback(data: dict, kind: str) -> tuple[GameInfo, MovesUpdate, GameEnded | None]:
    g = data["game"]
    h = g.get("pgnHeaders", {})
    gid = str(g["id"])
    fen = h.get("FEN")
    start_fen = fen if fen and fen != chess.STARTING_FEN else None
    info = GameInfo(
        site="chesscom", game_id=gid, url=f"{WWW}/game/{kind}/{gid}",
        white=h.get("White", "?"), black=h.get("Black", "?"),
        white_rating=_int(h.get("WhiteElo")), black_rating=_int(h.get("BlackElo")),
        time_control=str(h.get("TimeControl", "")), rated=bool(g.get("isRated")), start_fen=start_fen,
    )
    moves = MovesUpdate(gid, decode_tcn(g.get("moveList", ""), fen))
    end = None
    if g.get("isFinished"):
        result = h.get("Result", "*")
        end = GameEnded(gid, result if result in _RESULTS else "*",
                        g.get("resultMessage") or g.get("gameEndReason") or "finished")
    return info, moves, end


def _iso_seconds(v) -> int:
    if isinstance(v, (int, float)):
        return int(v)
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", str(v or ""))
    if not m:
        return 0
    h, mi, s = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + int(float(s or 0))


def parse_play_meta(meta: dict) -> GameInfo:
    details = {p["id"]: p for p in meta.get("playersDetails", [])}
    ids = meta.get("players", [])
    w = details.get(ids[0], {}) if len(ids) > 0 else {}
    b = details.get(ids[1], {}) if len(ids) > 1 else {}
    tc = meta.get("timeControl", {})
    base, inc = _iso_seconds(tc.get("base")), _iso_seconds(tc.get("increment"))
    gid = str(meta["legacyId"])
    return GameInfo(
        site="chesscom", game_id=gid, url=f"{WWW}/game/live/{gid}",
        white=w.get("username", "?"), black=b.get("username", "?"),
        white_rating=w.get("rating"), black_rating=b.get("rating"),
        time_control=f"{base}+{inc}" if inc else str(base), rated=bool(meta.get("rated")),
    )


def parse_play_state(state: dict, game_id: str) -> MovesUpdate:
    tcn = "".join(m[0] if isinstance(m, list) else m for m in state.get("moves", []))
    clocks = state.get("clocks") or [None, None]
    to_s = lambda ms: ms / 1000 if isinstance(ms, (int, float)) else None
    return MovesUpdate(game_id, decode_tcn(tcn), to_s(clocks[0]), to_s(clocks[1]))


_DRAW_CODES = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient", "draw"}


def play_state_result(state: dict, game_id: str) -> GameEnded | None:
    """Result from a finished play-service state (``finishedAt`` + ``results``), else None."""
    if not state.get("finishedAt"):
        return None
    res = state.get("results") or ["", ""]
    w, b = (res + ["", ""])[:2]
    if w == "win":
        return GameEnded(game_id, "1-0", b or "finished")
    if b == "win":
        return GameEnded(game_id, "0-1", w or "finished")
    if w in _DRAW_CODES or b in _DRAW_CODES:
        return GameEnded(game_id, "1/2-1/2", w or b)
    return GameEnded(game_id, "*", w or b or "finished")


@dataclass
class DailyGameSummary:
    game_id: str
    white: str
    black: str
    url: str
    turn: str
    last_activity: int


def list_daily_games(username: str, client: httpx.Client) -> list[DailyGameSummary]:
    """The player's ongoing daily games, most recently active first. Raises httpx errors."""
    r = client.get(f"{PUB}/player/{username.lower()}/games", headers=HEADERS, timeout=15.0)
    if r.status_code == 404:
        raise ValueError(f"chess.com user {username} not found.")
    r.raise_for_status()
    out = []
    for g in r.json().get("games", []):
        url = g.get("url", "")
        out.append(DailyGameSummary(
            game_id=url.rstrip("/").rsplit("/", 1)[-1],
            white=str(g.get("white", "")).rsplit("/", 1)[-1],
            black=str(g.get("black", "")).rsplit("/", 1)[-1],
            url=url, turn=g.get("turn", ""), last_activity=int(g.get("last_activity", 0)),
        ))
    out.sort(key=lambda s: s.last_activity, reverse=True)
    return out


class ChesscomGameSource:
    MAX_FAILURES = 5

    def __init__(self, game_id: str, kind: str, client: httpx.Client, poll_s: float | None = None):
        self.game_id = game_id
        self.kind = kind
        self.client = client
        self.poll_s = poll_s if poll_s is not None else (60.0 if kind == "daily" else 1.5)

    def _get(self, url: str) -> httpx.Response:
        return self.client.get(url if url.startswith("http") else WWW + url, headers=HEADERS, timeout=15.0)

    def _callback(self) -> dict | None:
        r = self._get(f"/callback/{self.kind}/game/{self.game_id}")
        if r.status_code == 200:
            data = _json(r)
            if not isinstance(data, dict):
                raise _BadResponse("unexpected response from chess.com")
            return data if "game" in data else None
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return None

    def run(self, emit: Emit, stop: threading.Event) -> None:
        try:
            if self.kind == "daily":
                self._run_callback_poll(emit, stop)
            else:
                self._run_live(emit, stop)
        except httpx.HTTPError as exc:
            emit(SourceError(f"Lost connection to chess.com ({exc}).", fatal=True))

    def _emit_callback(self, data: dict, emit: Emit, state: dict) -> bool:
        info, moves, end = parse_callback(data, self.kind)
        if not state.get("info"):
            emit(info)
            state["info"] = True
        if len(moves.ucis) != state.get("plies", -1):
            emit(moves)
            state["plies"] = len(moves.ucis)
        if end:
            emit(end)
            return True
        return False

    def _run_callback_poll(self, emit: Emit, stop: threading.Event) -> None:
        state: dict = {}
        failures = 0
        while not stop.is_set():
            try:
                data = self._callback()
            except httpx.HTTPError:
                failures += 1
                if failures >= self.MAX_FAILURES:
                    raise
                stop.wait(self.poll_s)
                continue
            failures = 0
            if data is None:
                emit(SourceError(f"chess.com {self.kind} game {self.game_id} not found.", fatal=True))
                return
            if self._emit_callback(data, emit, state):
                return
            stop.wait(self.poll_s)

    def _run_live(self, emit: Emit, stop: threading.Event) -> None:
        state: dict = {}
        data = self._callback()
        if data and data["game"].get("isFinished"):
            self._emit_callback(data, emit, state)
            return
        r = self._get(f"/service/play/games/{self.game_id}")
        if r.status_code != 200:
            if data:  # callback knows it but play service doesn't: poll callback
                self._run_callback_poll(emit, stop)
                return
            emit(SourceError(f"chess.com live game {self.game_id} not found.", fatal=True))
            return
        meta = _json(r)
        emit(parse_play_meta(meta))
        state["info"] = True
        state_url = meta.get("transports", {}).get("http", {}).get("url") or meta.get("href")
        polls = 0
        failures = 0
        while not stop.is_set():
            polls += 1
            try:
                sr = self._get(state_url)
            except httpx.HTTPError:
                failures += 1
                if failures >= self.MAX_FAILURES:
                    raise
                stop.wait(self.poll_s)
                continue
            failures = 0
            finished = None
            if sr.status_code == 200:
                st = _json(sr)
                mu = parse_play_state(st, self.game_id)
                if len(mu.ucis) != state.get("plies", -1):
                    emit(mu)
                    state["plies"] = len(mu.ucis)
                finished = play_state_result(st, self.game_id)
            if finished:
                data = self._callback()
                if data and data["game"].get("isFinished"):
                    self._emit_callback(data, emit, state)
                else:
                    emit(finished)
                return
            # The play service doesn't report results: check the archive
            # whenever the live state disappears, and every ~20 polls.
            if sr.status_code != 200 or polls % 20 == 0:
                data = self._callback()
                if data and data["game"].get("isFinished"):
                    self._emit_callback(data, emit, state)
                    return
                if sr.status_code != 200:
                    failures += 1
                    if failures >= self.MAX_FAILURES * 4:
                        emit(SourceError("chess.com stopped reporting this game.", fatal=True))
                        return
            stop.wait(self.poll_s)


class ChesscomLiveUserSource:
    """Follows a chess.com player's live games.

    chess.com has no login-free way to look up a player's current live game;
    the only public list is its featured "top games" (strong players). We poll
    that list for the username.
    """

    def __init__(self, username: str, client: httpx.Client, poll_s: float = 10.0):
        self.username = username
        self.client = client
        self.poll_s = poll_s

    def run(self, emit: Emit, stop: threading.Event) -> None:
        done: set[str] = set()
        waiting = False
        name = self.username.lower()
        while not stop.is_set():
            try:
                r = self.client.get(f"{WWW}/service/gamelist/top", params={"limit": 100},
                                    headers=HEADERS, timeout=15.0)
                games = r.json() if r.status_code == 200 else []
            except (httpx.HTTPError, ValueError):
                games = []
            found = None
            for g in games:
                if any(p.get("username", "").lower() == name for p in g.get("players", [])):
                    gid = str(g.get("legacyId"))
                    if gid not in done:
                        found = gid
                        break
            if found:
                waiting = False
                ChesscomGameSource(found, "live", self.client).run(emit, stop)
                done.add(found)
                continue
            if not waiting:
                emit(Waiting(
                    f"Waiting for {self.username} to appear in chess.com's featured live games. "
                    "chess.com only lets us find live games of featured (strong) players by name — "
                    "for anyone else, paste their game link instead."))
                waiting = True
            stop.wait(self.poll_s)
