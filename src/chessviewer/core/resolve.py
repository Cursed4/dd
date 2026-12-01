"""Turn what the user typed (a game link or a username) into a SourceRequest."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlparse

USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,29}$")
_LICHESS_RESERVED = {"training", "practice", "analysis", "streamer", "tutorial", "insights",
                     "learning", "editor", "variant", "contact", "features", "simul", "swiss"}
_BAD = ("Couldn't understand that. Paste a Lichess or chess.com game link, "
        "or a username like lichess:name or chesscom:name.")


@dataclass(frozen=True)
class SourceRequest:
    site: Literal["lichess", "chesscom"]
    kind: Literal["game", "user"]
    game_id: str | None = None
    chesscom_type: Literal["live", "daily"] | None = None
    username: str | None = None


def _user(site: str, name: str) -> SourceRequest:
    if not USERNAME_RE.match(name):
        raise ValueError(_BAD)
    return SourceRequest(site, "user", username=name)  # type: ignore[arg-type]


def resolve_input(text: str, default_site: str = "lichess") -> SourceRequest:
    text = (text or "").strip()
    if not text:
        raise ValueError("Enter a game link or a username.")

    prefix = re.match(r"^(lichess|chesscom|chess\.com)\s*:\s*(.*)$", text, re.I)
    if prefix and "//" not in text:
        site = "lichess" if prefix.group(1).lower() == "lichess" else "chesscom"
        return _user(site, prefix.group(2).strip())

    if "/" not in text and "." not in text:
        return _user(default_site, text)

    url = text if "://" in text else "https://" + text
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    parts = [p for p in parsed.path.split("/") if p]

    if host == "lichess.org":
        if len(parts) >= 2 and parts[0] == "@":
            return _user("lichess", parts[1])
        if parts and re.fullmatch(r"[A-Za-z0-9]{8}([A-Za-z0-9]{4})?", parts[0]) \
                and parts[0].lower() not in _LICHESS_RESERVED:
            return SourceRequest("lichess", "game", game_id=parts[0][:8])
        raise ValueError("That Lichess link isn't a game. Paste the link of a game page.")

    if host == "chess.com":
        if len(parts) >= 2 and parts[0] == "member":
            return _user("chesscom", parts[1])
        kind = "daily" if "daily" in parts else "live"
        if parts and parts[-1].isdigit() and parts[0] in ("game", "live", "daily"):
            return SourceRequest("chesscom", "game", game_id=parts[-1], chesscom_type=kind)
        raise ValueError("That chess.com link isn't a game. Paste the link of a game page.")

    raise ValueError(_BAD)
