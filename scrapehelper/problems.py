"""What went wrong, in plain words (owner, 2026-11-23): the Done page's "Problems" list and the
"video tools are missing" notice.

Only the fixed sentences below ever reach the window. An error's own text is read to choose one, never
shown: it can hold a server name, a file path or an account.
"""
from __future__ import annotations

import errno
import re
import sys
from collections import namedtuple
from pathlib import Path

Problem = namedtuple("Problem", "title reason")      # title "" = the whole step stopped, not one game
NAMES, LINES = 3, 5               # game names on a line, reasons on the page
NO_FFMPEG = "Video tools are missing (ffmpeg)"
NOT_SAVED = "the picture couldn't be saved"

# a service's "stop" answers (scraper.StopScraping, sgdb.BadKey): first words found win
_STOPS = (
    ("steamgriddb refused", "SteamGridDB refused the API key"),
    ("screenscraper refused", "ScreenScraper refused the sign-in"),
    ("did not recognise", "ScreenScraper didn't recognise the account"),
    ("daily limit", "ScreenScraper's daily limit is reached, try again tomorrow"),
    ("api is closed", "ScreenScraper is closed right now, try later"),
    ("app name", "ScreenScraper doesn't accept this app"),
    ("thegamesdb refused", "TheGamesDB refused the API key"),
    ("monthly limit", "TheGamesDB's monthly limit is reached"),
    ("no internet", "no internet connection"),     # (CartShelf's own art download by itself, scraper.ScrapeJob auto)
)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _service(exc) -> str:
    from . import sgdb
    text = str(exc).lower()
    if isinstance(exc, sgdb.SGDBError):
        return "SteamGridDB"
    for word, name in (("screenscraper", "ScreenScraper"), ("thegamesdb", "TheGamesDB"), ("libretro", "libretro"),
                       ("githubusercontent", "libretro")):
        if word in text:
            return name
    return "The download site"


def _disk_reason(exc: OSError) -> str:
    win = getattr(exc, "winerror", None)
    if exc.errno == errno.ENOSPC or win in (39, 112):
        return "the disk is full"
    if win in (32, 33):
        return "the file couldn't be saved, it's in use"
    if isinstance(exc, PermissionError):
        return "the file couldn't be saved, it's in use or read-only"
    if win in (21, 1167) or isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        return "the card, folder or file isn't there any more"
    if exc.errno is None:
        return "the picture couldn't be read"
    return "a file couldn't be read or saved"


def reason(exc) -> str:
    """The plain sentence for one error."""
    from cartshelf import scraper
    from . import sgdb
    text = str(exc).lower()
    if isinstance(exc, (scraper.ScrapeError, sgdb.SGDBError)):
        for words, plain in _STOPS:
            if words in text:
                return plain
        who = _service(exc)
        if "timed out" in text or "timeout" in text:
            return f"{who} didn't answer in time"
        if "network error" in text:
            return f"{who} couldn't be reached, check the internet connection"
        if "too many requests" in text:
            return f"{who} got too many requests, try again later"
        if "not a png or jpeg" in text:
            return "the download wasn't a picture"
        code = re.search(r"(?:answered |download \()(\d{3})\b", text)
        return f"{who} answered with an error ({code[1]})" if code else f"{who} sent something unexpected"
    if isinstance(exc, OSError):
        return _disk_reason(exc)
    if isinstance(exc, ValueError):
        return "the picture couldn't be read"
    return f"something went wrong ({type(exc).__name__})"


def convert_reason(why: str) -> str:
    return "converting the video took too long" if "timed out" in why else "the video couldn't be converted"


def lines(jobs: list, failed: int = 0) -> list:
    """The Problems list: the same reasons together, most first, up to NAMES game names each. `failed` is
    the page's own count: any the jobs gave no reason for are still listed. A None title = a game whose
    name isn't known (counted, not named)."""
    groups, stops = {}, []
    for j in jobs:
        for p in getattr(j, "problems", ()):
            if p.title == "":
                if p.reason not in stops:
                    stops.append(p.reason)
            else:
                groups.setdefault(p.reason, []).append(p.title)
    out = [f"Stopped early: {r}" for r in stops]
    ranked = sorted(groups.items(), key=lambda g: -len(g[1]))[:LINES]
    for why, titles in ranked:
        names = list(dict.fromkeys(t for t in titles if t))
        more = len(names) - NAMES
        shown = ", ".join(names[:NAMES]) + (f" and {more} more" if more > 0 else "")
        out.append(f"{len(titles)} failed: {why}" + (f" ({shown})" if shown else ""))
    rest = max(failed, sum(map(len, groups.values()))) - sum(len(t) for _, t in ranked)
    if rest > 0:
        out.append(f"{rest} more failed for other reasons" if ranked else f"{rest} failed, reason unknown")
    return out


# -- video tools ------------------------------------------------------------------------------------
def needs_ffmpeg(want) -> bool:
    """Fit only touches videos when Video previews is ticked too (ui.start), so these two decide."""
    return bool(want.videos or want.covers)


def installed_with_cartshelf() -> bool:
    """The installer puts the helper in <CartShelf>/ScrapeHelper."""
    folder = Path(sys.executable).resolve().parent.parent
    return any((folder / exe).is_file() for exe in ("CartShelf.exe", "RetroShelf.exe"))   # OLD-NAME: an install from before the rename


def ffmpeg_help() -> str:
    """Under the Get it line (public downloads don't bundle FFmpeg since 2026-11-28: cartshelf/ffmpeg_get.py)."""
    return ("Pictures work without it. Without it, video previews are saved untrimmed (bigger) and animated covers and "
            "video fitting are skipped.")


def ffmpeg_quiet() -> str:
    """After "Not now": one quiet line, with Get it beside it."""
    return "No FFmpeg: video previews are saved untrimmed; animated covers and video fitting are skipped."


def ffmpeg_line(jobs: list) -> str:
    """The Done page's line when a step that ran needed ffmpeg and had none, else ""."""
    from . import covers, formatter
    from .jobs import RetroJob
    missing = [j for j in jobs if not getattr(j, "ffmpeg", True)]
    parts = [text for text, hit in (
        ("animated covers skipped", any(isinstance(j, covers.CoversJob) for j in missing)),
        ("video previews untrimmed", any(isinstance(j, RetroJob) and j.videos for j in missing)),
        ("video fitting skipped", any(isinstance(j, formatter.FormatJob) and j.want_videos for j in missing))) if hit]
    if not parts:
        return ""
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return f"{_cap(text)}: video tools are missing (ffmpeg)."
