# Live Chess Viewer — Design

Date: 2026-11-30
Status: draft, awaiting approval

## Intent and the why

A Windows desktop app (.exe) for **watching live chess games from Lichess and
chess.com and studying them as they happen**. It is for one person: the owner,
for personal study, and later as a companion to a chess engine they plan to
build and train themselves (not built yet).

The feel is a **spectator seat that is also an analysis board**: the live game
plays out in front of you, but you can step back, try your own lines, and
explore while the game continues. Statistics and engine lines support the
watching; they don't dominate it.

## Goals

1. Follow a live game from **Lichess** or **chess.com**, move by move.
2. Pick a game two ways: **paste a game link**, or **type a username** and the
   app finds that player's current game and moves on to their next game when
   it ends.
3. On chess.com, support both **live** games (bullet/blitz/rapid) and **daily**
   (correspondence) games.
4. Work as an **analysis board**: click through earlier moves, play your own
   moves to try variations. Exploring never gets pulled away by incoming live
   moves (see "Live vs. exploring").
5. **Below the board:** a White win / Draw / Black win percentage bar for the
   position on the board, and under it a table of the **top 20 most-played
   next moves** from that position, each with game count and W/D/B split.
6. **Right side, top:** a **Stockfish** panel showing the **top 10 lines** for
   the position on the board, with evaluation and current depth.
7. **Right side, below the engine:** the move list (notation) of the game.
8. Ships as a Windows .exe with Stockfish bundled; works right after install.

## Non-goals (for now)

- Anything for the owner's own future engine. Keep it in mind (see
  "Leaving room for the future engine"), build nothing for it now.
- Playing games, logging into chess.com/Lichess accounts to play, or any bot
  behavior.
- Mac/Linux builds (Python + Qt makes them possible later; not a goal).
- Cloud sync, accounts, multiple users.

## Anti-goals (failure even if it "works")

- **The board jumps away while you're studying.** Incoming live moves must
  never yank the user out of a position they're exploring.
- **It feels like an engine-first tool.** Engine lines are a side panel; the
  game is the main event.
- **It can be used to cheat in the owner's own live games.** Both sites ban
  engine assistance during your own games. The app is for spectating others'
  games live and reviewing your own games after they end. (Builder: a simple
  guard is fine — see "Left to the builder".)
- **Silent failure on chess.com.** If the unofficial chess.com live method
  breaks, the app must say so clearly, not hang or show a frozen board.

## Layout

```
┌─────────────────────────────┬──────────────────────────┐
│ [Source: link or username]  │ Engine — Stockfish d22   │
│                             │ 1. +0.42 Nf3 d5 d4 Nf6 … │
│                             │ 2. +0.35 c4 e6 Nc3 d5 …  │
│           BOARD             │ … (up to 10 lines)       │
│                             ├──────────────────────────┤
│                             │ Moves                    │
│                             │ 1. e4    e5              │
│                             │ 2. Nf3   Nc6             │
│                             │ …                        │
│                             │ [▶ Live: move 31]        │
├─────────────────────────────┴──────────────────────────┤
│ White 38% ████████ │ Draw 31% ██████ │ Black 31% ██████ │
│ [Masters | Lichess ▾ rating 1800–2200]                 │
│ Move   Games    White  Draw  Black                     │
│ c5     1.2M      36%    28%   36%                      │
│ e5     980k      38%    32%   30%                      │
│ … up to 20 rows                                        │
└────────────────────────────────────────────────────────┘
```

Player names, ratings and clocks belong above/below the board as usual
(builder's call on exact placement).

## Behavior

### Live vs. exploring (decided: "stay where you are")

- When the user is viewing the latest live position, new moves advance the
  board automatically.
- When the user has stepped back or is playing their own variation, new live
  moves are appended to the move list, and a **"▶ Live"** button lights up
  (showing the live move number). The board stays put until the user clicks it
  (or presses a key).
- User-made variations are shown in the move list as side lines, like a
  normal analysis board.

### Stats panel (below the board)

- Always reflects **the position currently shown on the board** — live
  position, an earlier move, or a user variation. (Proposed by me and accepted
  implicitly; flag if wrong.)
- Two data sources with a **toggle**:
  - **Masters**: strong over-the-board games.
  - **Lichess**: online games, with a **rating band filter** (and likely a
    time-control filter, which the API supports).
- Source: the **Lichess opening explorer API** (`explorer.lichess.ovh`, the
  `masters` and `lichess` endpoints). It works for any position, regardless
  of which site the game is from.
- Show **up to 20** moves. If the API returns fewer (it may cap the count per
  position), show what it has. When a position has no data, say so.
- The explorer may require a free Lichess API token; if so, the app has a
  settings field for it and explains how to get one.
- Cache results per position + filter; don't re-query on every redraw.
  Respect Lichess rate limits.

### Engine panel

- **Stockfish**, bundled with the app (GPL — ship its license; a setting lets
  the user point at a different Stockfish binary).
- **10 lines (MultiPV 10)** by default, with a setting for fewer (e.g. 1/3/5)
  to get more depth per line.
- Shows evaluation (centipawns or mate) and **current depth**, updating as it
  deepens. Restarts analysis whenever the shown position changes.
- Uses most CPU cores by default (setting for threads and hash).
- The engine is accessed behind a generic UCI interface, not Stockfish-specific
  code, so another UCI engine can be plugged in later.

### Game sources

| Source | Paste link | By username | Method |
|---|---|---|---|
| Lichess | ✓ | ✓ (current game, then follow to next) | Official API: game stream (`/api/stream/game/{id}`), user's current game / user game streams |
| chess.com daily | ✓ | ✓ | Official Published-Data API (polling; daily moves are slow) |
| chess.com live | ✓ | ✓ | **Unofficial** — no supported API exists. Method left to builder (see risks). |

- **chess.com live — decided by owner:** first try methods that need **no
  login**. Only if none works, ask the owner before using a chess.com login
  inside the app (watch-only; accepted small account risk if they agree).
  **v1 may ship without chess.com live** (Lichess + chess.com daily) if no
  reliable method is found; chess.com live follows later. The rest of the
  build does not wait on the chess.com spike.
- **chess.com daily by username — decided by owner:** show a **list of the
  player's ongoing daily games** and let the user pick one. No automatic
  hopping between games.
- Each source is a separate adapter behind one common interface ("give me the
  moves of this game as they happen, and tell me when it ends"), so a broken
  chess.com method can be fixed or replaced without touching the rest.
- Username mode: when the followed player's game ends, wait for their next game
  and switch to it automatically. Show "waiting for next game" in between.
  **"Stay where you are" applies here too** (my call): if the user is on the
  live position, switch automatically; if they're exploring, show a
  "▶ Next game started" button instead. The app holds one game at a time; a
  finished game stays open until the user moves on, and remains available as
  its saved PGN (the app can open saved PGNs).

### Saving games (my call — low cost, helps the future engine)

Every watched game is saved automatically as a **PGN file** in a local folder
(source site, players, ratings, time control, result, date in the headers).
Easy to turn off in settings. Saving engine evaluations or stats alongside is
**not** in scope now.

## Constraints

- **Windows .exe** is the deliverable. Development happens in a Linux cloud
  environment, so the .exe is built by **GitHub Actions on a Windows runner**
  and downloaded from GitHub. Logic is tested on Linux; the owner does the
  final click-through on their PC.
- The chess.com live method is unofficial and may break whenever chess.com
  changes its site. This is accepted; mitigation is isolation + clear errors.
- Lichess API terms and rate limits apply.

## Approaches considered

| Approach | Trade-offs | Verdict |
|---|---|---|
| **A. Python + Qt (PySide6) + python-chess, packaged with PyInstaller** | python-chess handles rules, PGN and UCI. Python is where the owner will train their engine, so code and data carry over. Large .exe (~100 MB+); board looks plain unless styled. | **Chosen** by the owner. |
| B. Electron + TypeScript with Lichess's open-source board | Best-looking board; built-in browser helps with chess.com. Shares nothing with future Python engine work; heavy. | Not chosen. |
| C. C# / .NET (WPF) | Fast, small, native. Weak chess libraries; much rebuilt by hand. | Not recommended. |

## Leaving room for the future engine

- Engine access via generic UCI (any engine pluggable later, e.g. a second
  engine panel to compare against Stockfish).
- Watched games saved as standard PGN.
- Core chess/data logic kept separate from the Qt UI, so future training
  scripts can import it.

## Risks

1. **chess.com live games** — highest risk. No official API. Possible methods:
   an unofficial JSON endpoint the chess.com site uses, or reading the game
   page in an embedded browser. Finding a user's *current live* game by
   username is also unofficial. Must degrade gracefully.
2. **Opening explorer limits** — authentication requirement, rate limits, and
   max moves per position need to be verified early.
3. **Packaging** — PyInstaller + Qt + bundled Stockfish on Windows; first CI
   build should happen early, not at the end.

### Findings during the build (2026-11-30)

- chess.com **live games in progress** are not served by `/callback/live/game/{id}`
  (404 until finished). They are readable without login via
  `/service/play/games/{id}` → `transports.http.url` (moves as TCN pairs, clocks
  in ms; `finishedAt` + `results` appear when the game ends). Finished games and
  daily games come from `/callback/{live|daily}/game/{id}`.
- chess.com **live by username**: no login-free lookup exists. The app polls the
  featured list `/service/gamelist/top` and explains that other players must be
  followed by pasting their game link.
- Lichess opening explorer: `/masters` works without a token; `/lichess`
  returns 401 without one (token field in Settings). Masters returns at most
  ~19–20 moves per position.

## Left to the builder

- Exact visual styling, piece set, board colors, fonts.
- Placement of player names, ratings, clocks.
- Which unofficial chess.com live method to use (prove it with a spike first; no-login methods first, see Game sources).
- Polling intervals, caching strategy, rate-limit handling.
- Settings storage and location of the saved-PGN folder.
- Keyboard shortcuts (arrows to step through moves, a key for "▶ Live").
- How to handle the anti-cheat concern (e.g. a warning when the followed
  username matches the configured "my account" and the game is in progress,
  or hiding engine/stats for that case).
- Test strategy (logic tested on Linux; UI smoke-tested where possible).
