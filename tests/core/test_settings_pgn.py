import io
import json

import chess
import chess.pgn

from chessviewer.core.events import GameInfo
from chessviewer.core.gametree import GameTree
from chessviewer.core.pgnstore import save_game_pgn
from chessviewer.core.settings import Settings, load_settings, save_settings


def test_settings_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(lichess_token="lip_x", multipv=5, explorer_ratings=[2200, 2500])
    save_settings(s, p)
    assert load_settings(p) == s


def test_missing_and_corrupt_settings_give_defaults(tmp_path):
    assert load_settings(tmp_path / "nope.json") == Settings()
    bad = tmp_path / "bad.json"; bad.write_text("{not json")
    assert load_settings(bad) == Settings()
    wrong = tmp_path / "wrong.json"; wrong.write_text("[1,2]")
    assert load_settings(wrong) == Settings()


def test_unknown_keys_ignored_and_bad_types_reset(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"multipv": 3, "future_option": 1, "engine_threads": "lots"}))
    s = load_settings(p)
    assert s.multipv == 3 and s.engine_threads == Settings().engine_threads


def test_defaults():
    s = Settings()
    assert s.multipv == 10 and s.save_pgn is True and s.explorer_source == "lichess"


def _info(**kw):
    base = dict(site="lichess", game_id="abcdEFGH", url="https://lichess.org/abcdEFGH", white="Alice",
                black="Bob/ The\\Great", white_rating=2100, black_rating=None, time_control="blitz", rated=True)
    base.update(kw)
    return GameInfo(**base)


def test_save_pgn_mainline_only(tmp_path):
    t = GameTree()
    t.sync_live(["e2e4", "e7e5", "g1f3"])
    t.back()
    t.play_user_move(chess.Move.from_uci("f1c4"))  # user variation must not be saved
    path = save_game_pgn(t, _info(), "1-0", tmp_path)
    g = chess.pgn.read_game(io.StringIO(path.read_text()))
    assert [m.uci() for m in g.mainline_moves()] == ["e2e4", "e7e5", "g1f3"]
    assert len(g.next().next().variations) == 1
    assert g.headers["White"] == "Alice" and g.headers["WhiteElo"] == "2100"
    assert "BlackElo" not in g.headers or g.headers["BlackElo"] == "?"
    assert g.headers["Result"] == "1-0"
    assert g.headers["Site"] == "https://lichess.org/abcdEFGH"
    assert "/" not in path.name.replace(path.suffix, "") and "\\" not in path.name
    assert path.name.endswith("_abcdEFGH.pgn")


def test_resave_overwrites_same_game(tmp_path):
    t = GameTree(); t.sync_live(["e2e4"])
    p1 = save_game_pgn(t, _info(), "*", tmp_path)
    t.sync_live(["e2e4", "e7e5"])
    p2 = save_game_pgn(t, _info(), "*", tmp_path)
    assert p1 == p2 and len(list(tmp_path.iterdir())) == 1
    g = chess.pgn.read_game(io.StringIO(p2.read_text()))
    assert len(list(g.mainline_moves())) == 2


def test_custom_start_fen_written(tmp_path):
    fen = "7k/8/8/8/8/8/8/K6R w - - 0 1"
    t = GameTree(start_fen=fen); t.sync_live(["h1h7"])
    p = save_game_pgn(t, _info(start_fen=fen), "*", tmp_path)
    g = chess.pgn.read_game(io.StringIO(p.read_text()))
    assert g.headers["FEN"] == fen and g.headers["SetUp"] == "1"


def test_creates_directory(tmp_path):
    t = GameTree(); t.sync_live(["e2e4"])
    p = save_game_pgn(t, _info(), "*", tmp_path / "a" / "b")
    assert p.exists()
