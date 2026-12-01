import json
import threading
from pathlib import Path

import httpx

from chessviewer.core.events import GameEnded, GameInfo, MovesUpdate, SourceError, Waiting
from chessviewer.core.sources.chesscom import (
    ChesscomGameSource, ChesscomLiveUserSource, DailyGameSummary, list_daily_games,
    parse_callback, parse_play_meta, parse_play_state,
)

FIX = Path(__file__).parent.parent / "fixtures"
load = lambda n: json.loads((FIX / n).read_text())


def test_parse_finished_live_callback():
    info, moves, end = parse_callback(load("chesscom_callback_finished.json"), "live")
    assert info.white == "theloyalwolf" and info.black == "Hikaru"
    assert info.white_rating == 3113 and info.black_rating == 3440
    assert info.url == "https://www.chess.com/game/live/188409266312"
    assert info.site == "chesscom" and info.time_control == "180"
    assert len(moves.ucis) == 112
    assert end == GameEnded("188409266312", "0-1", "Hikaru won by resignation")


def test_parse_ongoing_daily_callback():
    info, moves, end = parse_callback(load("chesscom_callback_daily_ongoing.json"), "daily")
    assert info.url == "https://www.chess.com/game/daily/1019270182"
    assert info.black == "erik"
    assert len(moves.ucis) == 50 and end is None
    assert info.start_fen is None  # standard start position


def test_parse_play_meta_colors_by_player_id():
    meta = load("chesscom_play_meta.json")
    info = parse_play_meta(meta)
    assert info.white == "Alexander_Khlebovich" and info.black == "Arash_Tahbaz"
    assert info.game_id == str(meta["legacyId"])
    assert info.time_control == "180"


def test_parse_play_state_moves_and_clocks():
    st = load("chesscom_play_state_ongoing.json")
    mu = parse_play_state(st, "123")
    assert len(mu.ucis) == len(st["moves"])
    assert mu.white_clock_s == st["clocks"][0] / 1000


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_list_daily_games():
    payload = {"games": [
        {"url": "https://www.chess.com/game/daily/111", "white": "https://api.chess.com/pub/player/a",
         "black": "https://api.chess.com/pub/player/erik", "turn": "white", "last_activity": 5},
        {"url": "https://www.chess.com/game/daily/222", "white": "https://api.chess.com/pub/player/erik",
         "black": "https://api.chess.com/pub/player/b", "turn": "black", "last_activity": 9},
    ]}
    seen = []
    def h(req):
        seen.append(str(req.url)); return httpx.Response(200, json=payload)
    games = list_daily_games("erik", _client(h))
    assert seen == ["https://api.chess.com/pub/player/erik/games"]
    assert games[0] == DailyGameSummary("222", "erik", "b", "https://www.chess.com/game/daily/222", "black", 9)
    assert [g.game_id for g in games] == ["222", "111"]  # most recent activity first


def test_daily_source_polls_until_finished():
    ongoing = load("chesscom_callback_daily_ongoing.json")
    finished = json.loads(json.dumps(ongoing)); finished["game"]["isFinished"] = True
    finished["game"]["pgnHeaders"]["Result"] = "1-0"; finished["game"]["resultMessage"] = "McPhiej won"
    responses = [ongoing, ongoing, finished]
    def h(req):
        assert req.url.path == "/callback/daily/game/1019270182"
        return httpx.Response(200, json=responses.pop(0))
    events = []
    ChesscomGameSource("1019270182", "daily", _client(h), poll_s=0.001).run(events.append, threading.Event())
    kinds = [type(e).__name__ for e in events]
    assert kinds == ["GameInfo", "MovesUpdate", "GameEnded"]
    assert events[-1].result == "1-0"


def test_live_source_finished_game_via_callback():
    def h(req):
        if req.url.path == "/callback/live/game/188409266312":
            return httpx.Response(200, json=load("chesscom_callback_finished.json"))
        return httpx.Response(404)
    events = []
    ChesscomGameSource("188409266312", "live", _client(h), poll_s=0.001).run(events.append, threading.Event())
    assert isinstance(events[0], GameInfo)
    assert len(events[1].ucis) == 112
    assert isinstance(events[-1], GameEnded)


def test_live_source_ongoing_then_finished():
    meta = load("chesscom_play_meta.json")
    gid = str(meta["legacyId"])
    state = load("chesscom_play_state_ongoing.json")
    st1 = dict(state, moves=state["moves"][:10])
    st2 = dict(state, moves=state["moves"][:11])
    finished = load("chesscom_callback_finished.json")
    plays = [st1, st1, st2]
    def h(req):
        p = req.url.path
        if p == f"/callback/live/game/{gid}":
            if plays:
                return httpx.Response(404, json={"message": "Game is not found."})
            return httpx.Response(200, json=finished)
        if p == f"/service/play/games/{gid}":
            return httpx.Response(200, json=meta)
        if p == meta["transports"]["http"]["url"]:
            if plays:
                return httpx.Response(200, json=plays.pop(0))
            return httpx.Response(404)
        return httpx.Response(500)
    events = []
    ChesscomGameSource(gid, "live", _client(h), poll_s=0.001).run(events.append, threading.Event())
    moves = [e for e in events if isinstance(e, MovesUpdate)]
    assert [len(m.ucis) for m in moves] == [10, 11, 112]
    assert isinstance(events[0], GameInfo) and events[0].white == "Alexander_Khlebovich"
    assert isinstance(events[-1], GameEnded)


def test_live_source_unknown_game():
    events = []
    ChesscomGameSource("1", "live", _client(lambda r: httpx.Response(404)), poll_s=0.001).run(events.append, threading.Event())
    assert isinstance(events[-1], SourceError) and events[-1].fatal


def test_live_user_source_finds_player_in_top_games():
    top = load("chesscom_gamelist_top.json")
    target = top[1]["players"][1]["username"]
    stop = threading.Event()
    def h(req):
        if req.url.path == "/service/gamelist/top":
            return httpx.Response(200, json=top)
        stop.set()
        return httpx.Response(404)
    events = []
    ChesscomLiveUserSource(target.upper(), _client(h), poll_s=0.001).run(events.append, stop)
    assert not any(isinstance(e, Waiting) for e in events)


def test_live_user_source_waits_with_explanation():
    stop = threading.Event()
    calls = {"n": 0}
    def h(req):
        calls["n"] += 1
        if calls["n"] >= 2:
            stop.set()
        return httpx.Response(200, json=[])
    events = []
    ChesscomLiveUserSource("someone", _client(h), poll_s=0.001).run(events.append, stop)
    assert isinstance(events[0], Waiting)
    assert "paste" in events[0].message.lower()
    assert len([e for e in events if isinstance(e, Waiting)]) == 1


def test_play_state_finished_result():
    from chessviewer.core.sources.chesscom import play_state_result
    fin = load("chesscom_play_state_finished.json")
    assert play_state_result(fin, "9") == GameEnded("9", "1-0", "resigned")
    assert play_state_result(load("chesscom_play_state_ongoing.json"), "9") is None
    assert play_state_result({"finishedAt": "x", "results": ["agreed", "agreed"]}, "9").result == "1/2-1/2"
    assert play_state_result({"finishedAt": "x", "results": ["timeout", "win"]}, "9") == GameEnded("9", "0-1", "timeout")


def test_live_source_ends_from_play_state_when_archive_lags():
    meta = load("chesscom_play_meta.json")
    gid = str(meta["legacyId"])
    fin = load("chesscom_play_state_finished.json")
    def h(req):
        p = req.url.path
        if p == f"/callback/live/game/{gid}":
            return httpx.Response(404, json={"message": "Game is not found."})
        if p == f"/service/play/games/{gid}":
            return httpx.Response(200, json=meta)
        if p == meta["transports"]["http"]["url"]:
            return httpx.Response(200, json=fin)
        return httpx.Response(500)
    events = []
    ChesscomGameSource(gid, "live", _client(h), poll_s=0.001).run(events.append, threading.Event())
    assert events[-1] == GameEnded(gid, "1-0", "resigned")
    assert len([e for e in events if isinstance(e, MovesUpdate)][-1].ucis) == 141


def test_html_challenge_page_is_retried_not_fatal():
    responses = [httpx.Response(200, text="<html>checking your browser</html>"),
                 httpx.Response(200, json=load("chesscom_callback_daily_ongoing.json") | {
                     "game": load("chesscom_callback_daily_ongoing.json")["game"] | {"isFinished": True}})]
    def h(req):
        return responses.pop(0)
    events = []
    ChesscomGameSource("1019270182", "daily", _client(h), poll_s=0.001).run(events.append, threading.Event())
    assert not any(isinstance(e, SourceError) and e.fatal for e in events)
    assert isinstance(events[-1], GameEnded)
