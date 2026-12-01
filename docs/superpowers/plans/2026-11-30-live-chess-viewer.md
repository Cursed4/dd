# Live Chess Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Windows desktop app that follows live Lichess / chess.com games on an analysis board, with opening stats (W/D/B + top 20 next moves) below the board and Stockfish top-10 lines above the move list.

**Architecture:** Pure-Python core (`chessviewer.core`) with no Qt imports — game tree, game-source adapters, opening-explorer client, UCI engine wrapper, PGN store, settings — fully unit-tested on Linux. A thin PySide6 UI (`chessviewer.ui`) wires core objects to widgets; blocking work (network, engine) runs on Python threads that report back through Qt signals. PyInstaller builds the .exe on a GitHub Actions Windows runner and bundles Stockfish.

**Tech Stack:** Python 3.12+, PySide6, python-chess, httpx, pytest, pytest-qt, PyInstaller.

**Spec:** `docs/superpowers/specs/2026-11-30-live-chess-viewer-design.md`

## Global Constraints

- Deliverable: Windows .exe built by GitHub Actions (`windows-latest`), Stockfish bundled, its GPL license file shipped next to it.
- `chessviewer.core` must never import PySide6 (future engine-training scripts import it).
- Engine access only through the generic UCI wrapper (`core/engine.py`), never Stockfish-specific code.
- Default MultiPV 10; setting allows 1/3/5/10. Show depth. Default threads = max(1, cpu_count − 1).
- Explorer: up to 20 moves; Masters and Lichess sources with toggle; Lichess source supports rating band + speeds; needs a Lichess API token (Lichess endpoint returns 401 without one — verified 2026-11-30); Masters works without a token.
- chess.com: no login, ever, without asking the owner. Unofficial endpoints `https://www.chess.com/callback/live/game/{id}` and `/callback/daily/game/{id}` (verified working without login 2026-11-30). If chess.com live-by-username cannot be done without login, show a clear "paste the game link instead" message.
- chess.com daily by username: show a list of the player's ongoing daily games, user picks one; never auto-hop.
- "Stay where you are": incoming live moves / next game never move the board while the user is exploring; a "▶ Live" / "▶ Next game started" button appears instead.
- Every watched game auto-saved as PGN (setting to disable).
- Own-game guard: if a configured "my username" is a player in an in-progress game, engine panel and stats panel are blanked with a message.
- Network User-Agent: `live-chess-viewer` (no personal info).

## Review Focus

1. Connecting mid-game: the source replays all moves so far; the tree must sync to the full list without duplicating moves (test in Task 1 `test_sync_live_is_idempotent`).
2. User has played their own move that equals the next live move: the variation must become the live mainline, not a duplicate (Task 1 `test_live_move_matching_user_variation_promotes`).
3. Network down / 429 / 401 from explorer: panel shows a message, app doesn't crash, retry later (Task 6 `test_explorer_errors_are_reported_not_raised`).
4. Engine binary missing or crashes: engine panel shows an error, rest of app works (Task 7 `test_missing_engine_reports_error`).
5. Malformed or unknown input in the source box (random text, a lichess study URL): clear error, nothing starts (Task 3 `test_rejects_unknown_input`).

---

## File Structure

```
pyproject.toml                       deps, pytest config (pythonpath=src)
src/chessviewer/__init__.py
src/chessviewer/__main__.py          main(): QApplication + MainWindow
src/chessviewer/core/gametree.py     GameTree (live mainline + user variations + cursor)
src/chessviewer/core/tcn.py          chess.com TCN move decoding
src/chessviewer/core/resolve.py      parse user input -> SourceRequest
src/chessviewer/core/events.py       GameInfo, MovesUpdate, GameEnded, SourceError, Waiting
src/chessviewer/core/sources/lichess.py
src/chessviewer/core/sources/chesscom.py
src/chessviewer/core/explorer.py     opening explorer client + cache
src/chessviewer/core/engine.py       UCI analysis wrapper
src/chessviewer/core/pgnstore.py     save GameTree mainline as PGN
src/chessviewer/core/settings.py     Settings dataclass, JSON load/save
src/chessviewer/ui/board_widget.py
src/chessviewer/ui/stats_panel.py
src/chessviewer/ui/engine_panel.py
src/chessviewer/ui/moves_panel.py
src/chessviewer/ui/settings_dialog.py
src/chessviewer/ui/main_window.py
tests/fixtures/                      recorded API responses (already captured)
tests/core/... tests/ui/...
packaging/chessviewer.spec           PyInstaller spec
.github/workflows/ci.yml             pytest on ubuntu + windows build artifact
```

Fixtures (captured 2026-11-30, copy into `tests/fixtures/`):
`lichess_stream_partial.ndjson` (ongoing, 23 moves), `lichess_stream_done.ndjson` (finished, ends with status outoftime, winner white, 79 plies), `chesscom_callback_finished.json` (live game 188409266312, 112 plies, 0-1), `chesscom_188409266312.pgn` (official PGN of the same game), `chesscom_callback_daily_ongoing.json` (daily, 50 plies, not finished).

---

### Task 1: Project skeleton + GameTree

**Files:** Create `pyproject.toml`, `src/chessviewer/__init__.py`, `src/chessviewer/core/__init__.py`, `src/chessviewer/core/gametree.py`, `tests/core/test_gametree.py`, `.gitignore`.

**Interfaces — Produces:**
```python
class GameTree:
    game: chess.pgn.Game                 # mainline == live game
    cursor: chess.pgn.GameNode           # node shown on the board
    def __init__(self, start_fen: str | None = None) -> None
    def sync_live(self, ucis: list[str]) -> int            # returns number of new live moves appended; raises ValueError if prefix conflicts
    def live_node(self) -> chess.pgn.GameNode              # last mainline node
    def at_live(self) -> bool
    def go_live(self) -> None
    def play_user_move(self, move: chess.Move) -> None     # from cursor; existing child reused, else new variation (not main)
    def go(self, node: chess.pgn.GameNode) -> None
    def back(self) -> None; def forward(self) -> None      # forward follows first child (main)
    def board(self) -> chess.Board                         # cursor.board()
```
Rule: `sync_live` — if cursor was at live before, cursor moves to the new live node; otherwise cursor untouched. When a live move matches an existing variation child of the live node, promote it (`promote_to_main`) instead of adding.

- [ ] Step 1: `pyproject.toml` with deps `PySide6>=6.7, chess>=1.10, httpx>=0.27`, dev `pytest, pytest-qt, pyinstaller`; `[tool.pytest.ini_options] pythonpath=["src"]`.
- [ ] Step 2: Write tests: `test_sync_appends_moves` (["e2e4","e7e5"] → 2, live board fen after 1.e4 e5), `test_sync_live_is_idempotent` (same list twice → second returns 0, mainline length 2), `test_sync_conflicting_prefix_raises`, `test_cursor_follows_live_only_when_at_live` (back() then sync 1 more → cursor unchanged, at_live False; go_live → True), `test_user_move_creates_variation_not_mainline`, `test_live_move_matching_user_variation_promotes` (user plays e7e5 after e4 from live node, then sync e4 e5 → mainline len 2, live node has 0 extra variations).
- [ ] Step 3: Run `pytest tests/core/test_gametree.py` → FAIL (import).
- [ ] Step 4: Implement on top of `chess.pgn.Game`.
- [ ] Step 5: Tests pass. Commit `feat: game tree with live mainline and variations`.

### Task 2: chess.com TCN decoder

**Files:** `src/chessviewer/core/tcn.py`, `tests/core/test_tcn.py`, fixtures.

**Produces:** `def decode_tcn(move_list: str, start_fen: str | None = None) -> list[str]` (UCI strings, promotions like `e7e8q`).

Algorithm (not determined by the signature):
```
ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!?{~}(^)[_]@#$,./&-*++="
for each pair (c1,c2): a=index(c1), b=index(c2)
  if b > 63: promo = "qnrbkp"[(b-64)//3]; b = a + (-8 if a < 16 else 8) + ((b-1) % 3) - 1
  square n -> file n%8, rank n//8  (a1=0)
```
- [ ] Step 1: Test `test_decodes_live_game_matches_pgn`: decode fixture callback `moveList` → 112 moves; replaying them equals mainline of `chesscom_188409266312.pgn`. `test_decodes_daily_game` → 50 legal moves. `test_promotion` built from a TCN pair computed in the test.
- [ ] Step 2: FAIL → implement → PASS. Commit.

### Task 3: Input resolver

**Files:** `src/chessviewer/core/resolve.py`, `tests/core/test_resolve.py`.

**Produces:**
```python
@dataclass(frozen=True)
class SourceRequest:
    site: Literal["lichess", "chesscom"]
    kind: Literal["game", "user"]
    game_id: str | None = None
    chesscom_type: Literal["live", "daily"] | None = None
    username: str | None = None
def resolve_input(text: str, default_site: str = "lichess") -> SourceRequest   # raises ValueError("…human message…")
```
- [ ] Tests: lichess `https://lichess.org/abcdEFGH`, `…/abcdEFGH/black`, `…/abcdEFGHijkl` (12-char player URL → first 8), chess.com `https://www.chess.com/game/live/188409266312`, `/live/game/…` (old form), `/game/daily/1019270182`, `/game/188409266312` (→ live), `lichess:DrNykterstein`, `chesscom:hikaru`, bare `hikaru` → default site user. `test_rejects_unknown_input`: `https://lichess.org/study/xyz`, `hello world`, `` → ValueError.
- [ ] FAIL → implement → PASS. Commit.

### Task 4: Events + Lichess source

**Files:** `src/chessviewer/core/events.py`, `src/chessviewer/core/sources/__init__.py`, `src/chessviewer/core/sources/lichess.py`, `tests/core/test_lichess.py`.

**Produces:**
```python
@dataclass class GameInfo: site:str; game_id:str; url:str; white:str; black:str; white_rating:int|None; black_rating:int|None; time_control:str; rated:bool; start_fen:str|None
@dataclass class MovesUpdate: game_id:str; ucis:list[str]; white_clock_s:float|None=None; black_clock_s:float|None=None   # full list so far
@dataclass class GameEnded: game_id:str; result:str; reason:str     # result in {"1-0","0-1","1/2-1/2","*"}
@dataclass class Waiting: message:str
@dataclass class SourceError: message:str; fatal:bool
Emit = Callable[[object], None]
class GameSource(Protocol):
    def run(self, emit: Emit, stop: threading.Event) -> None   # blocking, called on a worker thread
```
Lichess:
```python
class LichessStreamParser:                       # pure, testable
    def __init__(self, game_id: str): ...
    def feed(self, line: str) -> list[object]    # events for one ndjson line
class LichessGameSource(GameSource):  __init__(self, game_id: str, client: httpx.Client)
class LichessUserSource(GameSource):  __init__(self, username: str, client: httpx.Client, poll_s: float = 10.0)
```
Stream facts (verified): first line = game object without `status` (players, speed); then `{"fen","lm","wc","bc"}` per move (first has no `lm`), replaying from move 1; when finished, a final game object with `status.name` and optional `winner`, then stream closes. Emit `MovesUpdate` with the accumulated list after each `lm`.
User source: GET `/api/user/{u}/current-game` (Accept json); if `status=="started"` and id differs from last finished → run a LichessGameSource; else emit `Waiting("Waiting for {u}'s next game…")` and poll. Loops until `stop`.
- [ ] Tests (parser on fixtures): partial → GameInfo with white `BigbadUlf` rating 2468, final MovesUpdate of 23 ucis, no GameEnded; done → last MovesUpdate 79 ucis, GameEnded("1-0","outoftime"). `test_draw_and_no_winner` with synthetic final line `{"status":{"name":"draw"}}` → "1/2-1/2". HTTP 404 on stream → SourceError fatal (use `httpx.MockTransport`).
- [ ] FAIL → implement → PASS. Commit.

### Task 5: chess.com sources

**Files:** `src/chessviewer/core/sources/chesscom.py`, `tests/core/test_chesscom.py`.

**Produces:**
```python
def parse_callback(data: dict, kind: str) -> tuple[GameInfo, MovesUpdate, GameEnded | None]
class ChesscomGameSource(GameSource): __init__(self, game_id: str, kind: Literal["live","daily"], client, poll_s: float | None = None)  # default 2s live, 60s daily
def list_daily_games(username: str, client) -> list[DailyGameSummary]   # GET api.chess.com/pub/player/{u}/games
@dataclass class DailyGameSummary: game_id:str; white:str; black:str; url:str; turn:str; last_activity:int
class ChesscomLiveUserSource(GameSource)
```
`parse_callback`: info from `game.pgnHeaders` (White, Black, WhiteElo, BlackElo, TimeControl, FEN), moves via `decode_tcn(moveList, FEN)`, ended when `isFinished` with result from `pgnHeaders.Result`, reason from `resultMessage`/`gameEndReason`. Only emit MovesUpdate when ply count changed.
`ChesscomLiveUserSource`: time-boxed spike (≤45 min) for a no-login way to find a user's in-progress live game id. If found, implement like LichessUserSource. If not, `run` emits `SourceError("Following chess.com live players by username isn't available yet — paste the game link instead.", fatal=True)` and record the finding in the spec's Risks section.
- [ ] Tests on fixtures: finished → 112 ucis, GameEnded("0-1"), white `theloyalwolf`; daily ongoing → 50 ucis, no end. `list_daily_games` via MockTransport with a 2-game payload. Poll loop with MockTransport returning 2 then 3 moves then finished → events in order, stops after GameEnded.
- [ ] FAIL → implement → PASS. Commit.

### Task 6: Opening explorer client

**Files:** `src/chessviewer/core/explorer.py`, `tests/core/test_explorer.py`.

**Produces:**
```python
@dataclass class ExplorerMove: san:str; uci:str; white:int; draws:int; black:int   # + total property, pct helpers
@dataclass class ExplorerResult: white:int; draws:int; black:int; moves:list[ExplorerMove]; opening:str|None
@dataclass(frozen=True) class ExplorerQuery: source:Literal["masters","lichess"]; ratings:tuple[int,...]=(); speeds:tuple[str,...]=()
class ExplorerError(Exception): message:str; retry_after_s:float|None
class ExplorerClient:
    RATING_BUCKETS = (0,1000,1200,1400,1600,1800,2000,2200,2500)
    SPEEDS = ("ultraBullet","bullet","blitz","rapid","classical","correspondence")
    def __init__(self, client: httpx.Client, token: str | None = None)
    def lookup(self, fen: str, q: ExplorerQuery) -> ExplorerResult   # moves=20; LRU cache 2000 by (fen,q); raises ExplorerError
```
GET `https://explorer.lichess.ovh/{source}` with `fen`, `moves=20`, (`ratings`, `speeds` comma-joined for lichess). Bearer token header when set. 401 → ExplorerError("Lichess games need a free Lichess API token — add it in Settings."); 429 → retry_after 60; network error → message "Opening stats unavailable (no connection)".
- [ ] Tests: `test_parses_masters_response` (fixture built from the verified response shape, 19 moves, c5 first), `test_cache_hits_once`, `test_lichess_params_and_token_header`, `test_explorer_errors_are_reported_not_raised` (401, 429, ConnectError → ExplorerError with message).
- [ ] FAIL → implement → PASS. Commit.

### Task 7: UCI engine wrapper

**Files:** `src/chessviewer/core/engine.py`, `tests/core/test_engine.py`.

**Produces:**
```python
@dataclass class EngineLine: rank:int; score_cp:int|None; mate:int|None; depth:int; san_moves:list[str]   # white-POV score
@dataclass class EngineSnapshot: fen:str; depth:int; lines:list[EngineLine]; nps:int|None
class EngineAnalyzer:
    def __init__(self, path: str, on_update: Callable[[EngineSnapshot], None], on_error: Callable[[str], None], threads: int, hash_mb: int = 256, multipv: int = 10)
    def start(self) -> None
    def analyze(self, board: chess.Board) -> None     # restarts analysis on this position (infinite)
    def set_multipv(self, n: int) -> None
    def stop(self) -> None                             # stops search; close() quits engine
    def close(self) -> None
```
Worker thread owns `chess.engine.SimpleEngine.popen_uci(path)` and `engine.analysis(board, multipv=n)`; a new `analyze` call stops the current one. Throttle `on_update` to ≤5/s, only once all multipv slots for the current depth arrived (or 250 ms). Convert PVs to SAN (max 12 plies). Positions with < n legal moves → fewer lines.
- [ ] Tests (skip if `shutil.which("stockfish")` and `/usr/games/stockfish` missing): `test_reports_ten_lines_from_start` (within 5 s a snapshot with 10 lines, depth ≥ 8), `test_reanalyze_switches_position` (snapshot fen matches the second position), `test_few_legal_moves` (position with 2 legal moves → 2 lines), `test_missing_engine_reports_error` (path `/nonexistent` → on_error called, no exception).
- [ ] FAIL → implement → PASS. Commit.

### Task 8: Settings + PGN store

**Files:** `src/chessviewer/core/settings.py`, `src/chessviewer/core/pgnstore.py`, tests.

**Produces:**
```python
@dataclass class Settings:
    lichess_token: str = ""; engine_path: str = ""  # "" = bundled
    engine_threads: int = 0  # 0 = auto; engine_hash_mb: int = 256; multipv: int = 10
    explorer_source: str = "lichess"; explorer_ratings: list[int] = [1800,2000,2200]; explorer_speeds: list[str] = ["blitz","rapid","classical"]
    save_pgn: bool = True; pgn_dir: str = ""   # "" = ~/Documents/LiveChessViewer/games
    my_lichess_username: str = ""; my_chesscom_username: str = ""
def settings_path() -> Path        # %APPDATA%/LiveChessViewer/settings.json (Windows) else ~/.config/live-chess-viewer/settings.json
def load_settings(path: Path | None = None) -> Settings   # missing/corrupt -> defaults
def save_settings(s: Settings, path: Path | None = None) -> None
def save_game_pgn(tree: GameTree, info: GameInfo, result: str, directory: Path) -> Path   # mainline only; file "{date}_{site}_{white}-vs-{black}_{game_id}.pgn"; overwrite same game id
```
PGN headers: Event, Site (url), Date, White, Black, WhiteElo, BlackElo, TimeControl, Result, FEN/SetUp if non-standard start.
- [ ] Tests: roundtrip, corrupt file → defaults, unknown keys ignored, PGN file parses back with same moves and headers, re-save overwrites.
- [ ] FAIL → implement → PASS. Commit.

### Task 9: Board widget

**Files:** `src/chessviewer/ui/__init__.py`, `src/chessviewer/ui/board_widget.py`, `tests/ui/test_board_widget.py`.

**Produces:**
```python
class BoardWidget(QWidget):
    moveMade = Signal(object)                 # chess.Move
    def set_board(self, board: chess.Board, last_move: chess.Move | None) -> None
    def set_flipped(self, flipped: bool) -> None
```
QPainter: squares (light #f0d9b5, dark #b58863), last-move highlight, selected-square highlight, legal-target dots, pieces from `chess.svg.piece()` rendered once per size with `QSvgRenderer` into cached QPixmaps, coordinates. Click source then target; promotions auto-queen (builder's call, documented). Keeps square aspect.
- [ ] Tests (pytest-qt, `QT_QPA_PLATFORM=offscreen`): clicking e2 then e4 emits `moveMade(e2e4)`; clicking illegal target emits nothing; flipped mapping (click on what's displayed top-left = h1).
- [ ] FAIL → implement → PASS. Commit.

### Task 10: Side panels

**Files:** `src/chessviewer/ui/stats_panel.py`, `engine_panel.py`, `moves_panel.py`, tests under `tests/ui/`.

**Produces:**
```python
class StatsPanel(QWidget):
    queryChanged = Signal(object)            # ExplorerQuery (source toggle, rating min/max combos, speed checkboxes)
    moveClicked = Signal(str)                # uci
    def show_result(self, r: ExplorerResult) -> None   # W/D/B bar + table (Move, Games, White, Draw, Black) up to 20 rows
    def show_message(self, text: str) -> None
class EnginePanel(QWidget):
    multipvChanged = Signal(int)
    def show_snapshot(self, s: EngineSnapshot, board: chess.Board) -> None   # "Stockfish · depth 22" header; rows "+0.42  Nf3 d5 d4 …"; mate "#3"/"#-3"
    def show_message(self, text: str) -> None
class MovesPanel(QWidget):
    nodeClicked = Signal(object)             # chess.pgn.GameNode
    liveClicked = Signal()
    def render_tree(self, tree: GameTree, live_label: str | None) -> None    # paired notation, variations in parentheses, current node highlighted; live button visible iff live_label
```
Games column formatting: 1234 → "1.2k", 1_234_567 → "1.2M". Percentages rounded; bar segments proportional; zero-games → "No games in this position".
- [ ] Tests: StatsPanel shows 19 rows for fixture result and correct header %; formatter cases; EnginePanel formats mate and cp; MovesPanel live button hidden when label None; clicking a move emits its node.
- [ ] FAIL → implement → PASS. Commit.

### Task 11: Main window + wiring

**Files:** `src/chessviewer/ui/main_window.py`, `src/chessviewer/ui/settings_dialog.py`, `src/chessviewer/__main__.py`, `tests/ui/test_main_window.py`.

**Produces:** `class MainWindow(QMainWindow)`: `__init__(self, settings: Settings, http: httpx.Client, engine_factory: Callable[..., EngineAnalyzer] | None = None)`; `open_source(text: str) -> None`; `handle_event(ev: object) -> None` (slot, main thread); `refresh_position() -> None`; `bundled_engine_path() -> str` (PyInstaller `sys._MEIPASS/stockfish/stockfish.exe`, else `/usr/games/stockfish` or PATH).

Layout per spec: top bar (input + Watch button + flip + settings), left column (player/clock labels above & below board, then StatsPanel), right column (EnginePanel top, MovesPanel bottom) via splitters.

Behavior:
- Source runs on a daemon thread; events marshalled to main thread via a `Signal(object)`. Opening a new source stops the old one.
- chess.com daily user request → dialog listing `list_daily_games`; pick → ChesscomGameSource(daily).
- On MovesUpdate: `tree.sync_live`; if cursor at live → refresh; else live button "▶ Live: move N". SourceError with conflicting prefix (ValueError) → reset tree and resync.
- New GameInfo with different game id in user mode: save previous PGN; if at live → switch now; else show "▶ Next game started" and keep old tree until clicked.
- GameEnded → status bar result, save PGN.
- `refresh_position`: board, moves panel, explorer lookup on a thread (debounced 150 ms, latest wins), engine.analyze.
- Own-game guard: if game ongoing and white/black equals configured username for that site (case-insensitive) → engine stopped, both panels show "Engine and stats are off while your own game is in progress." Re-enabled on GameEnded.
- File → Open PGN loads a saved game (no source running; analysis board only).
- Keyboard: Left/Right back/forward, Home/End start/live, F flip.
- Settings dialog edits all Settings fields; saving applies (engine restarted if path/threads changed).
- [ ] Tests (fake source emitting scripted events, fake engine factory, MockTransport explorer): `test_live_moves_follow_when_at_live`, `test_exploring_shows_live_button_and_stays`, `test_own_game_blanks_engine_and_stats`, `test_game_end_saves_pgn` (tmp dir), `test_next_game_waits_while_exploring`, `test_bad_input_shows_error`.
- [ ] FAIL → implement → PASS. Manual smoke: run offscreen with a real Lichess TV game id for 20 s, grab a screenshot of the window, inspect it. Commit.

### Task 12: Packaging + CI

**Files:** `packaging/chessviewer.spec`, `.github/workflows/ci.yml`, `README.md`, `THIRD_PARTY_LICENSES.md`.

- `ci.yml`: job `test` (ubuntu-latest: apt stockfish + libegl1, pip install, `QT_QPA_PLATFORM=offscreen pytest`); job `build-windows` (windows-latest, needs test): download Stockfish via `gh release download sf_17.1 -R official-stockfish/Stockfish -p "stockfish-windows-x86-64-avx2.zip"` (fall back to latest release if the tag is missing), unzip to `packaging/stockfish/stockfish.exe` + `Copying.txt`, `pyinstaller packaging/chessviewer.spec`, smoke-run `LiveChessViewer.exe --selftest` (constructs MainWindow offscreen, starts engine, exits 0), upload `dist/LiveChessViewer` as artifact `LiveChessViewer-windows`.
- Spec: onedir build, windowed, name `LiveChessViewer`, includes `stockfish/` dir and `THIRD_PARTY_LICENSES.md`.
- `--selftest` flag in `__main__.py`.
- README: download artifact from Actions, unzip, run; Lichess token instructions (lichess.org/account/oauth/token, no scopes needed); AVX2 note (older CPUs: set engine path to another Stockfish build in Settings).
- [ ] Push, watch workflow via `gh api repos/Cursed4/dd/actions/runs`, fix until green. Commit.

### Task 13: Final review

- [ ] Whole-branch review by a fresh reviewer subagent; fix confirmed findings; full test run; push.
