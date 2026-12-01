import json
from pathlib import Path

import chess
import httpx
import pytest

from chessviewer.core.explorer import ExplorerClient, ExplorerError, ExplorerMove, ExplorerQuery

FIX = Path(__file__).parent.parent / "fixtures"
E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
MASTERS = json.loads((FIX / "explorer_masters_e4.json").read_text())


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_parses_masters_response():
    ec = ExplorerClient(_client(lambda r: httpx.Response(200, json=MASTERS)))
    r = ec.lookup(E4, ExplorerQuery("masters"))
    assert len(r.moves) == len(MASTERS["moves"])
    assert r.moves[0].san == "c5" and r.moves[0].uci == "c7c5"
    assert r.white == MASTERS["white"]
    assert r.opening == "B00 King's Pawn Game"
    m = r.moves[0]
    assert m.total == m.white + m.draws + m.black
    assert abs(m.white_pct + m.draw_pct + m.black_pct - 100) < 1e-9


def test_masters_request_params():
    seen = []
    def h(req):
        seen.append(req); return httpx.Response(200, json=MASTERS)
    ExplorerClient(_client(h)).lookup(E4, ExplorerQuery("masters"))
    req = seen[0]
    assert req.url.host == "explorer.lichess.ovh" and req.url.path == "/masters"
    assert req.url.params["fen"] == E4 and req.url.params["moves"] == "20"
    assert "authorization" not in req.headers


def test_cache_hits_once():
    calls = []
    ec = ExplorerClient(_client(lambda r: calls.append(1) or httpx.Response(200, json=MASTERS)))
    ec.lookup(E4, ExplorerQuery("masters"))
    ec.lookup(E4, ExplorerQuery("masters"))
    assert len(calls) == 1
    ec.lookup(E4, ExplorerQuery("lichess", ratings=(2000,), speeds=("blitz",)))
    assert len(calls) == 2


def test_lichess_params_and_token_header():
    seen = []
    def h(req):
        seen.append(req); return httpx.Response(200, json=MASTERS)
    ExplorerClient(_client(h), token="lip_abc").lookup(E4, ExplorerQuery("lichess", ratings=(1800, 2000), speeds=("blitz", "rapid")))
    req = seen[0]
    assert req.url.path == "/lichess"
    assert req.url.params["ratings"] == "1800,2000"
    assert req.url.params["speeds"] == "blitz,rapid"
    assert req.url.params["variant"] == "standard"
    assert req.headers["authorization"] == "Bearer lip_abc"


def test_empty_position_result():
    empty = {"white": 0, "draws": 0, "black": 0, "moves": [], "opening": None}
    r = ExplorerClient(_client(lambda r: httpx.Response(200, json=empty))).lookup(E4, ExplorerQuery("masters"))
    assert r.total == 0 and r.moves == [] and r.opening is None


@pytest.mark.parametrize("handler,needle,retry", [
    (lambda r: httpx.Response(401), "token", None),
    (lambda r: httpx.Response(429), "too many", 60),
    (lambda r: (_ for _ in ()).throw(httpx.ConnectError("x")), "connection", None),
    (lambda r: httpx.Response(500), "unavailable", None),
])
def test_explorer_errors_are_reported_not_raised(handler, needle, retry):
    ec = ExplorerClient(_client(handler))
    with pytest.raises(ExplorerError) as e:
        ec.lookup(E4, ExplorerQuery("lichess"))
    assert needle in e.value.message.lower()
    assert e.value.retry_after_s == retry


def test_lichess_without_token_fails_fast_with_message():
    calls = []
    ec = ExplorerClient(_client(lambda r: calls.append(1) or httpx.Response(401)))
    with pytest.raises(ExplorerError):
        ec.lookup(E4, ExplorerQuery("lichess"))
    with pytest.raises(ExplorerError):
        ec.lookup(E4, ExplorerQuery("lichess"))
    assert len(calls) == 1  # doesn't hammer the API after a 401
