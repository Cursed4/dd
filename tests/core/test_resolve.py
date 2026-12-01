import pytest

from chessviewer.core.resolve import SourceRequest, resolve_input


@pytest.mark.parametrize("text,expected", [
    ("https://lichess.org/abcdEFGH", SourceRequest("lichess", "game", game_id="abcdEFGH")),
    ("lichess.org/abcdEFGH/black", SourceRequest("lichess", "game", game_id="abcdEFGH")),
    ("https://lichess.org/abcdEFGHijkl", SourceRequest("lichess", "game", game_id="abcdEFGH")),
    ("  https://lichess.org/abcdEFGH#12 ", SourceRequest("lichess", "game", game_id="abcdEFGH")),
    ("https://www.chess.com/game/live/188409266312",
     SourceRequest("chesscom", "game", game_id="188409266312", chesscom_type="live")),
    ("https://www.chess.com/live/game/188409266312",
     SourceRequest("chesscom", "game", game_id="188409266312", chesscom_type="live")),
    ("https://www.chess.com/game/daily/1019270182",
     SourceRequest("chesscom", "game", game_id="1019270182", chesscom_type="daily")),
    ("https://www.chess.com/daily/game/1019270182",
     SourceRequest("chesscom", "game", game_id="1019270182", chesscom_type="daily")),
    ("https://www.chess.com/game/188409266312?move=3",
     SourceRequest("chesscom", "game", game_id="188409266312", chesscom_type="live")),
    ("lichess:DrNykterstein", SourceRequest("lichess", "user", username="DrNykterstein")),
    ("chesscom:hikaru", SourceRequest("chesscom", "user", username="hikaru")),
    ("chess.com:hikaru", SourceRequest("chesscom", "user", username="hikaru")),
    ("https://lichess.org/@/DrNykterstein", SourceRequest("lichess", "user", username="DrNykterstein")),
    ("https://www.chess.com/member/hikaru", SourceRequest("chesscom", "user", username="hikaru")),
])
def test_resolves(text, expected):
    assert resolve_input(text) == expected


def test_bare_username_uses_default_site():
    assert resolve_input("hikaru", default_site="chesscom") == SourceRequest("chesscom", "user", username="hikaru")
    assert resolve_input("Some_User-1") == SourceRequest("lichess", "user", username="Some_User-1")


@pytest.mark.parametrize("text", [
    "", "   ", "hello world", "https://lichess.org/study/xyz12345",
    "https://example.com/abcdEFGH", "https://lichess.org/tv", "lichess:", "https://www.chess.com/game/live/abc",
])
def test_rejects_unknown_input(text):
    with pytest.raises(ValueError) as e:
        resolve_input(text)
    assert str(e.value)
