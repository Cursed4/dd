# Handover

Last updated: 2026-12-01. Read this first in a new session.

## Project: Live Chess Viewer

A Windows desktop app (Python 3.12 + PySide6 + python-chess + httpx) for watching live Lichess and chess.com games on an analysis board.

- **Below the board:** White / Draw / Black percentages for the position on the board, plus the 20 most-played next moves (Lichess opening explorer: Masters, or Lichess games filtered by rating and speed).
- **Right side:** Stockfish top-10 lines above the move list.
- **"Stay where you are" rule:** incoming live moves and the next game never move the board while the user is exploring; a "▶ Live" / "▶ Next game started" button takes them back.
- **Own-game guard:** the engine and stats turn off during the owner's own in-progress games (the usernames are set in Settings).
- Every watched game is saved as a PGN file.

The owner wants it for personal study and, later, to train their own chess engine (not built yet). Keep `src/chessviewer/core` free of Qt so training scripts can import it.

- **Design (approved):** `docs/superpowers/specs/2026-11-30-live-chess-viewer-design.md`
- **Plan (fully executed):** `docs/superpowers/plans/2026-11-30-live-chess-viewer.md`
- **User guide:** `README.md`

## Status

- **Built and working.** 131 tests pass. Smoke-tested against a real Lichess TV game and a real chess.com live game.
- **CI** (`.github/workflows/ci.yml`): tests run on Ubuntu, then the Windows `.exe` is built with PyInstaller (Stockfish 17.1 AVX2 bundled). CI self-tests it with `--selftest` and uploads it as the `LiveChessViewer-windows` artifact. All green.
- **PR [Cursed4/dd#1](https://github.com/Cursed4/dd/pull/1)** (`claude/eloquent-pascal-iktvyg` → `main`) holds all of the above. If it isn't merged, the new session starts from `main` and won't have this work or the plugin settings.
- **Not yet checked by the owner:** the `.exe` hasn't been tried on their own Windows PC.

## Layout

```
src/chessviewer/core/         no Qt
  gametree.py                 live mainline (tracked explicitly in _live_path) + user variations + cursor
  tcn.py                      chess.com TCN move decoding
  resolve.py                  links / usernames -> SourceRequest
  events.py                   GameInfo, MovesUpdate, GameEnded, Waiting, SourceError
  sources/lichess.py          official stream API, user following, takeback handling
  sources/chesscom.py         unofficial no-login endpoints (see below)
  explorer.py                 opening explorer client, cache, error messages
  engine.py                   generic UCI multi-PV analyzer on a worker thread
  settings.py, pgnstore.py
src/chessviewer/ui/           board_widget, stats_panel, engine_panel, moves_panel, settings_dialog, main_window
packaging/                    PyInstaller spec + launcher
tests/                        pytest + pytest-qt; recorded API fixtures in tests/fixtures/
```

## Dev commands

```bash
pip install -e ".[dev]"
sudo apt-get install -y stockfish libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3
QT_QPA_PLATFORM=offscreen PATH="$PATH:/usr/games" pytest -q
python -m chessviewer --selftest
```

## Things learned (don't rediscover)

- **This repo uses SHA-256 git objects.** `actions/checkout` fails on it, so CI clones with plain `git clone`. A local clone must also be SHA-256 (cloning from GitHub handles this).
- **chess.com live games in progress:** `/callback/live/game/{id}` returns 404 until the game ends. Instead use `/service/play/games/{id}`, then follow `transports.http.url`. That gives the moves as TCN pairs and the clocks in ms. When the game ends, `finishedAt` and `results` appear.
- **chess.com finished and daily games:** `/callback/{live|daily}/game/{id}`.
- **chess.com live by username:** there is no login-free lookup. The app only finds players in the featured list `/service/gamelist/top`, and tells the user to paste a link for anyone else.
- **Lichess explorer:** `/masters` needs no token. `/lichess` returns 401 without a Lichess API token (set it in Settings). Explorer UCI strings write castling as king-takes-rook, so clicks parse SAN.
- **Never use the owner's chess.com login** without asking them first.

## Deferred minor issues (owner hasn't asked for these yet)

1. After a plain network error, the stats panel retries only when the position changes.
2. Opening a saved PGN and then watching another game re-saves it as a duplicate "file" PGN.
3. An unreadable PGN or a bad FEN header gives no message.
4. The explorer cache is shared between two threads without a lock (rare KeyError).
5. Restarting the engine from Settings can freeze the UI for up to 5 seconds if the engine hangs.

Calls made on the owner's behalf: promotions always make a queen; clocks tick down locally between updates; a chess.com username asks "live (featured) or pick a daily game".

## Plugins for cloud sessions

- **On the account (every cloud session):** Superpowers and the owner's custom skills (Roblox ones, yt-script and others). Figma and Design were offered as account plugins; check with "what plugins do you have?".
- **Repo-level (`.claude/settings.json`, sessions on this repo only, once merged to `main`):**
  - ponytail (`DietrichGebert/ponytail`)
  - lihfolk (`lihfolk-cy/v2-vault`)
  - obsidian-second-brain (`eugeniughelbur/obsidian-second-brain`; it needs the owner's local Obsidian vault, so its use in the cloud is limited)
  - claude-bughunter (`elementalsouls/Claude-BugHunter`)
- **First thing to check in the new session:** did these four load? If not, find out why (marketplace trust, install errors).
- **Owner's PC (ERTAS):** connected through Remote Control, but none of its folders can be used from cloud sessions (probably the desktop app needs an update).

## Owner preferences

- They like brainstorming before building (Superpowers workflow), with plain-language questions.
- They're fine with autonomous work once a design is approved.
- They use Windows (PowerShell 5.1).
