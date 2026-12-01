import json
import threading
from pathlib import Path

import httpx

from chessviewer.core.events import GameEnded, GameInfo, MovesUpdate, SourceError, Waiting
from chessviewer.core.sources.lichess import LichessGameSource, LichessStreamParser, LichessUserSource

FIX = Path(__file__).parent.parent / "fixtures"


def _parse(name):
    p = LichessStreamParser("B22IEjmJ")
    events = []
    for line in (FIX / name).read_text().splitlines():
        events.extend(p.feed(line))
    return events


def test_partial_stream():
    ev = _parse("lichess_stream_partial.ndjson")
    info = ev[0]
    assert isinstance(info, GameInfo)
    assert info.white == "BigbadUlf" and info.white_rating == 2468
    assert info.black == "SmirArtSpb" and info.black_rating == 2560
    assert info.url == "https://lichess.org/B22IEjmJ"
    assert info.time_control == "blitz"
    moves = [e for e in ev if isinstance(e, MovesUpdate)]
    assert len(moves[-1].ucis) == 22
    assert moves[0].ucis == ["g1f3"]
    assert moves[-1].white_clock_s is not None
    assert not any(isinstance(e, GameEnded) for e in ev)


def test_finished_stream():
    ev = _parse("lichess_stream_done.ndjson")
    moves = [e for e in ev if isinstance(e, MovesUpdate)]
    assert len(moves[-1].ucis) == 79
    end = ev[-1]
    assert isinstance(end, GameEnded)
    assert end.result == "1-0" and end.reason == "outoftime"


def test_draw_and_no_winner():
    p = LichessStreamParser("x")
    p.feed(json.dumps({"id": "x", "players": {"white": {"user": {"name": "a"}}, "black": {"user": {"name": "b"}}}}))
    ev = p.feed(json.dumps({"id": "x", "status": {"id": 34, "name": "draw"}, "players": {}}))
    assert ev == [GameEnded("x", "1/2-1/2", "draw")]


def test_aborted_game_result_star():
    p = LichessStreamParser("x")
    ev = p.feed(json.dumps({"id": "x", "status": {"id": 25, "name": "aborted"}}))
    assert ev[-1] == GameEnded("x", "*", "aborted")


def test_blank_and_garbage_lines_ignored():
    p = LichessStreamParser("x")
    assert p.feed("") == []
    assert p.feed("not json") == []


def test_anonymous_player_and_ai():
    p = LichessStreamParser("x")
    ev = p.feed(json.dumps({"id": "x", "players": {"white": {"aiLevel": 3}, "black": {}}}))
    assert ev[0].white == "Stockfish level 3" and ev[0].black == "Anonymous"


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_game_source_streams_from_http():
    body = (FIX / "lichess_stream_done.ndjson").read_bytes()
    seen = []
    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, content=body)
    events = []
    LichessGameSource("B22IEjmJ", _client(handler)).run(events.append, threading.Event())
    assert seen == ["https://lichess.org/api/stream/game/B22IEjmJ"]
    assert isinstance(events[-1], GameEnded)


def test_game_source_404_is_fatal_error():
    events = []
    LichessGameSource("nope1234", _client(lambda r: httpx.Response(404))).run(events.append, threading.Event())
    assert isinstance(events[-1], SourceError) and events[-1].fatal
    assert "not found" in events[-1].message.lower()


def test_game_source_network_error_is_reported():
    def handler(req):
        raise httpx.ConnectError("boom")
    events = []
    LichessGameSource("abcdEFGH", _client(handler), retry_base_s=0).run(events.append, threading.Event())
    assert isinstance(events[-1], SourceError)


def test_user_source_waits_then_streams_new_game():
    stop = threading.Event()
    calls = {"n": 0}
    done = (FIX / "lichess_stream_done.ndjson").read_bytes()
    def handler(req):
        if req.url.path.endswith("/current-game"):
            calls["n"] += 1
            if calls["n"] == 1:
                return httpx.Response(200, json={"id": "oldgame1", "status": "mate"})
            if calls["n"] == 2:
                return httpx.Response(200, json={"id": "B22IEjmJ", "status": "started"})
            stop.set()
            return httpx.Response(200, json={"id": "B22IEjmJ", "status": "outoftime"})
        return httpx.Response(200, content=done)
    events = []
    LichessUserSource("BigbadUlf", _client(handler), poll_s=0.01).run(events.append, stop)
    assert isinstance(events[0], Waiting)
    assert any(isinstance(e, GameEnded) for e in events)
    assert any(isinstance(e, GameInfo) for e in events)


def test_user_source_unknown_user():
    events = []
    LichessUserSource("nobody", _client(lambda r: httpx.Response(404)), poll_s=0.01).run(events.append, threading.Event())
    assert isinstance(events[-1], SourceError) and events[-1].fatal


def test_takeback_truncates_move_list():
    import chess
    p = LichessStreamParser("x")
    b = chess.Board()
    lines = []
    for u in ["e2e4", "e7e5", "g1f3"]:
        b.push_uci(u)
        lines.append(json.dumps({"fen": b.fen(), "lm": u}))
    for l in lines:
        p.feed(l)
    b.pop()  # takeback of Nf3: position after e5, last move e7e5
    ev = p.feed(json.dumps({"fen": b.fen(), "lm": "e7e5"}))
    assert ev[-1].ucis == ["e2e4", "e7e5"]
