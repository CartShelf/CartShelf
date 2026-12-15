"""Achievement rarity: Steam's public share of players who have each achievement (2026-12-01, owner).

One call per game to Steam's public web service (no key, no account, nothing about the user is sent: the URL
holds only the game's number):
  https://api.steampowered.com/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/?gameid=<appid>
The answer is a SNAPSHOT: a "5% super hard" achievement can be 50% a year later, so it is always stored with the
date it was taken, and the SP never goes online for it (owner: re-import with the Helper to refresh).
`get(url, headers, timeout) -> (status, body)` is injectable (tests use a fake; the default is sgdb.http_get).
"""
from __future__ import annotations

import datetime
import json
import logging

from . import sgdb

log = logging.getLogger(__name__)

URL = "https://api.steampowered.com/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/?gameid={}"
TIMEOUT = 20
REFRESH_DAYS = 90         # the Helper row offers "Refresh rarity" when the snapshot is older than this


class RarityError(Exception):
    pass


def fetch(appid, get=None, timeout: float = TIMEOUT) -> dict:
    """{api name: percent} for the game. RarityError when Steam can't be reached or answers something else
    (the caller then keeps the old snapshot)."""
    aid = str(appid).strip()
    if not aid.isdigit():
        raise ValueError("a Steam app id is a number")
    get = get or sgdb.http_get
    try:
        status, body = get(URL.format(aid), {"User-Agent": sgdb.USER_AGENT}, timeout=timeout)
    except Exception as exc:                       # network errors of any kind: the old snapshot stays
        raise RarityError(f"Steam not reached ({type(exc).__name__})") from None
    if status != 200:
        raise RarityError(f"Steam answered {status}")
    try:
        items = json.loads(body.decode("utf-8", "replace"))["achievementpercentages"]["achievements"]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RarityError("not Steam's answer") from None
    out = {}
    for it in items if isinstance(items, list) else ():
        if not isinstance(it, dict) or not isinstance(it.get("name"), str):
            continue
        try:
            p = float(it.get("percent"))
        except (TypeError, ValueError):
            continue
        if 0.0 <= p <= 100.0:
            out[it["name"]] = round(p, 1)
    log.info("rarity for app %s: %d achievements", aid, len(out))
    return out


def today() -> str:
    return datetime.date.today().isoformat()


def is_old(date: str, now: datetime.date | None = None, days: int = REFRESH_DAYS) -> bool:
    """True when the snapshot is older than `days` (or has no readable date)."""
    try:
        taken = datetime.date.fromisoformat(date)
    except (TypeError, ValueError):
        return True
    return ((now or datetime.date.today()) - taken).days > days
