import json
from pathlib import Path

import chess
import pytest

from chessviewer.core.engine import EngineLine, EngineSnapshot
from chessviewer.core.explorer import ExplorerClient, ExplorerQuery
from chessviewer.core.gametree import GameTree
from chessviewer.ui.engine_panel import EnginePanel
from chessviewer.ui.moves_panel import MovesPanel
from chessviewer.ui.stats_panel import StatsPanel, format_count

FIX = Path(__file__).parent.parent / "fixtures"
E4 = chess.Board(); E4.push_san("e4")


def _result():
    return ExplorerClient._parse(json.loads((FIX / "explorer_masters_e4.json").read_text()))


@pytest.mark.parametrize("n,s", [(0, "0"), (999, "999"), (1234, "1.2k"), (56_789, "57k"),
                                 (1_234_567, "1.2M"), (25_000_000, "25M")])
def test_format_count(n, s):
    assert format_count(n) == s


def test_stats_panel_rows_and_header(qtbot):
    p = StatsPanel(ExplorerQuery("masters"))
    qtbot.addWidget(p)
    r = _result()
    p.show_result(r, E4)
    assert p.table.rowCount() == len(r.moves)
    assert p.table.item(0, 0).text() == "c5"
    assert p.white_label.text() == f"White {r.white_pct:.0f}%"
    assert p.draw_label.text() == f"Draw {r.draw_pct:.0f}%"
    assert p.black_label.text() == f"Black {r.black_pct:.0f}%"
    assert p.opening_label.text() == "B00 King's Pawn Game"


def test_stats_panel_caps_at_20_rows(qtbot):
    p = StatsPanel(ExplorerQuery("masters"))
    qtbot.addWidget(p)
    r = _result()
    r.moves = r.moves * 3
    p.show_result(r, E4)
    assert p.table.rowCount() == 20


def test_stats_panel_empty_position(qtbot):
    from chessviewer.core.explorer import ExplorerResult
    p = StatsPanel(ExplorerQuery("masters"))
    qtbot.addWidget(p)
    p.show_result(ExplorerResult(0, 0, 0, []), E4)
    assert "no games" in p.message_label.text().lower()
    assert p.table.rowCount() == 0


def test_stats_panel_click_emits_san_move(qtbot):
    p = StatsPanel(ExplorerQuery("masters"))
    qtbot.addWidget(p)
    p.show_result(_result(), E4)
    with qtbot.waitSignal(p.moveClicked) as sig:
        p.table.cellDoubleClicked.emit(1, 0)
    assert sig.args == [E4.parse_san(p.table.item(1, 0).text())]


def test_stats_panel_query_toggle(qtbot):
    p = StatsPanel(ExplorerQuery("masters"))
    qtbot.addWidget(p)
    with qtbot.waitSignal(p.queryChanged) as sig:
        p.source_lichess.click()
    assert sig.args[0].source == "lichess"
    assert sig.args[0].ratings and sig.args[0].speeds


def test_stats_panel_rating_band(qtbot):
    p = StatsPanel(ExplorerQuery("lichess", ratings=(1800, 2000, 2200), speeds=("blitz",)))
    qtbot.addWidget(p)
    assert p.current_query().ratings == (1800, 2000, 2200)
    p.rating_min.setCurrentText("2200")
    assert p.current_query().ratings == (2200,)


def test_engine_panel_formats_lines(qtbot):
    p = EnginePanel()
    qtbot.addWidget(p)
    s = EngineSnapshot(chess.Board().fen(), 22, [
        EngineLine(1, 42, None, 22, ["e4", "e5", "Nf3"]),
        EngineLine(2, None, -3, 22, ["f3", "e5"]),
    ], nps=1_500_000)
    p.show_snapshot(s, "Stockfish 17")
    assert "depth 22" in p.header.text()
    assert p.lines_view.item(0).text().startswith("+0.42")
    assert "1. e4 e5 2. Nf3" in p.lines_view.item(0).text()
    assert p.lines_view.item(1).text().startswith("#-3")


def test_engine_panel_black_to_move_numbering(qtbot):
    p = EnginePanel()
    qtbot.addWidget(p)
    p.show_snapshot(EngineSnapshot(E4.fen(), 10, [EngineLine(1, 30, None, 10, ["c5", "Nf3"])]), "SF")
    assert "1... c5 2. Nf3" in p.lines_view.item(0).text()


def test_engine_panel_multipv_signal(qtbot):
    p = EnginePanel()
    qtbot.addWidget(p)
    with qtbot.waitSignal(p.multipvChanged) as sig:
        p.multipv_box.setCurrentText("3")
    assert sig.args == [3]


def test_moves_panel_live_button_and_clicks(qtbot):
    t = GameTree(); t.sync_live(["e2e4", "e7e5", "g1f3"])
    t.back()
    t.play_user_move(chess.Move.from_uci("f1c4"))
    p = MovesPanel()
    qtbot.addWidget(p)
    p.render_tree(t, None)
    assert p.live_button.isHidden()
    html = p.view.toHtml()
    assert "Nf3" in html and "Bc4" in html
    p.render_tree(t, "▶ Live: move 2")
    assert not p.live_button.isHidden()
    with qtbot.waitSignal(p.nodeClicked) as sig:
        p.activate_link(p.link_for(t.game.next()))
    assert sig.args[0] is t.game.next()
    with qtbot.waitSignal(p.liveClicked):
        p.live_button.click()
