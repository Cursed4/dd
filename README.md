# Live Chess Viewer

A Windows desktop app for watching live chess games from **Lichess** and **chess.com** on an analysis board, with:

- **Opening stats** under the board: White / Draw / Black percentages for the position on the board, and the 20 most-played next moves with their own results (Masters games, or Lichess games filtered by rating and speed).
- **Stockfish** top lines (10 by default) above the move list, with evaluation and depth.
- **Move list** with your own explored lines shown as side lines.
- New live moves never yank the board away while you explore — a **▶ Live** button takes you back.
- Every watched game is saved as a PGN file (Documents\LiveChessViewer\games by default).

## Install (Windows)

1. Open the repository's **Actions** tab on GitHub, pick the latest green **CI** run, and download the **LiveChessViewer-windows** artifact.
2. Unzip it anywhere and run `LiveChessViewer.exe`. Stockfish is included.

Windows may warn that the app is from an unknown publisher (it isn't code-signed): choose *More info → Run anyway*.

## Watching a game

Paste into the box at the top and press **Watch**:

| What | Example |
|---|---|
| Lichess game link | `https://lichess.org/abcdEFGH` |
| chess.com live or daily game link | `https://www.chess.com/game/live/188409266312` |
| Follow a Lichess player (switches to their next game automatically) | `lichess:DrNykterstein` |
| chess.com player | `chesscom:hikaru` — then choose live games or one of their daily games |

Following chess.com *live* players by username only works for players in chess.com's featured live games (usually titled/strong players). For anyone else, paste the game link.

Keys: **← / →** step through moves, **Home** start, **End** back to live, **F** flip the board. Click a piece then a square to try your own moves; double-click a row in the stats table to play that move.

## Lichess opening stats need a token

The *Lichess* games database requires a free Lichess API token (the *Masters* database doesn't). Create one at <https://lichess.org/account/oauth/token> (no permissions needed) and paste it in **Settings**.

## Fair play

Both sites forbid engine help in your own games. Enter your usernames in **Settings**: while one of your own games is in progress, the engine and stats panels are turned off. Use the app to watch others, or review your own games after they end.

## Engine

The bundled Stockfish is the AVX2 build (most PCs from 2015 on). If it fails to start on an older CPU, download another Stockfish build from <https://stockfishchess.org/download/> and choose it under **Settings → Engine**. Any UCI engine works there.

## Development

```bash
pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest -q
python -m chessviewer
```

`src/chessviewer/core` has no Qt dependency, so scripts (e.g. for training your own engine) can import the game sources, explorer client and PGN tools directly.
