"""Lichess game sources (official API)."""
from __future__ import annotations

import json
import threading

import httpx

from ..events import Emit, GameEnded, GameInfo, MovesUpdate, SourceError, Waiting

BASE = "https://lichess.org"
_DRAW_STATUSES = {"draw", "stalemate"}
_MAX_RECONNECTS = 5


def _player_name(p: dict) -> str:
    if not p:
        return "Anonymous"
    if "user" in p:
        return p["user"].get("name", "Anonymous")
    if "aiLevel" in p:
        return f"Stockfish level {p['aiLevel']}"
    return p.get("name", "Anonymous")


class LichessStreamParser:
    """Turns lines of ``/api/stream/game/{id}`` into events. Pure, no I/O."""

    def __init__(self, game_id: str):
        self.game_id = game_id
        self.ucis: list[str] = []
        self.fens: list[str] = []  # position after each move in ucis
        self.ended = False

    def _result(self, obj: dict) -> GameEnded:
        status = obj["status"]["name"] if isinstance(obj["status"], dict) else str(obj["status"])
        winner = obj.get("winner")
        if winner == "white":
            result = "1-0"
        elif winner == "black":
            result = "0-1"
        elif status in _DRAW_STATUSES:
            result = "1/2-1/2"
        else:
            result = "*"
        return GameEnded(self.game_id, result, status)

    def feed(self, line: str) -> list[object]:
        line = line.strip()
        if not line:
            return []
        try:
            obj = json.loads(line)
        except ValueError:
            return []
        events: list[object] = []
        if "id" in obj:  # game object: start of stream, or final summary
            status = obj.get("status")
            status_name = status.get("name") if isinstance(status, dict) else status
            if status_name and status_name not in ("started", "created"):
                self.ended = True
                events.append(self._result(obj))
            elif "players" in obj:
                players = obj.get("players", {})
                w, b = players.get("white", {}), players.get("black", {})
                initial = obj.get("initialFen")
                events.append(GameInfo(
                    site="lichess", game_id=self.game_id, url=f"{BASE}/{self.game_id}",
                    white=_player_name(w), black=_player_name(b),
                    white_rating=w.get("rating"), black_rating=b.get("rating"),
                    time_control=obj.get("speed", ""), rated=bool(obj.get("rated")),
                    start_fen=initial if initial and initial != "startpos" else None,
                ))
            return events
        if "lm" in obj:
            fen = obj.get("fen")
            if fen and fen in self.fens:
                # Takeback: the stream re-sent an earlier position.
                cut = self.fens.index(fen) + 1
                del self.ucis[cut:], self.fens[cut:]
            else:
                self.ucis.append(obj["lm"])
                self.fens.append(fen or "")
            events.append(MovesUpdate(self.game_id, list(self.ucis),
                                      obj.get("wc"), obj.get("bc")))
        return events


class LichessGameSource:
    def __init__(self, game_id: str, client: httpx.Client, retry_base_s: float = 1.0):
        self.game_id = game_id
        self.client = client
        self.retry_base_s = retry_base_s

    def run(self, emit: Emit, stop: threading.Event) -> None:
        failures = 0
        while not stop.is_set():
            parser = LichessStreamParser(self.game_id)
            try:
                with self.client.stream(
                    "GET", f"{BASE}/api/stream/game/{self.game_id}",
                    headers={"Accept": "application/x-ndjson"},
                    timeout=httpx.Timeout(10.0, read=60.0),
                ) as resp:
                    if resp.status_code == 404:
                        emit(SourceError(f"Lichess game {self.game_id} not found.", fatal=True))
                        return
                    if resp.status_code == 429:
                        emit(SourceError("Lichess is rate-limiting us; retrying in a minute.", fatal=False))
                        stop.wait(60)
                        continue
                    if resp.status_code != 200:
                        raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
                    for line in resp.iter_lines():
                        if stop.is_set():
                            return
                        for ev in parser.feed(line):
                            emit(ev)
                            failures = 0
                        if parser.ended:
                            return
            except httpx.HTTPError as exc:
                failures += 1
                if failures >= _MAX_RECONNECTS:
                    emit(SourceError(f"Lost connection to Lichess ({exc}).", fatal=True))
                    return
                emit(SourceError("Connection to Lichess interrupted; reconnecting…", fatal=False))
                stop.wait(min(self.retry_base_s * 2 ** failures, 30))
                continue
            if parser.ended:
                return
            # Stream closed without a result: reconnect (stream replays all moves).
            failures += 1
            if failures >= _MAX_RECONNECTS:
                emit(SourceError("Lichess stream keeps closing; giving up.", fatal=True))
                return
            stop.wait(self.retry_base_s)


class LichessUserSource:
    """Follows a user: streams their current game, then waits for the next one."""

    def __init__(self, username: str, client: httpx.Client, poll_s: float = 10.0):
        self.username = username
        self.client = client
        self.poll_s = poll_s

    def run(self, emit: Emit, stop: threading.Event) -> None:
        done_ids: set[str] = set()
        waiting_shown = False
        failures = 0
        while not stop.is_set():
            try:
                resp = self.client.get(f"{BASE}/api/user/{self.username}/current-game",
                                       headers={"Accept": "application/json"}, timeout=15.0)
            except httpx.HTTPError:
                failures += 1
                if failures >= _MAX_RECONNECTS:
                    emit(SourceError("Can't reach Lichess.", fatal=True))
                    return
                stop.wait(self.poll_s)
                continue
            failures = 0
            if resp.status_code == 404:
                emit(SourceError(f"Lichess user {self.username} not found (or has no games).", fatal=True))
                return
            data = resp.json() if resp.status_code == 200 else {}
            gid = data.get("id")
            if gid and data.get("status") == "started" and gid not in done_ids:
                waiting_shown = False
                LichessGameSource(gid, self.client).run(emit, stop)
                done_ids.add(gid)
                continue
            if gid:
                done_ids.add(gid)
            if not waiting_shown:
                emit(Waiting(f"Waiting for {self.username}'s next game…"))
                waiting_shown = True
            stop.wait(self.poll_s)
