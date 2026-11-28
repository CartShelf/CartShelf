"""Steam trailer clips for the Ports shelf (owner, 2026-11-27: "add this clip maker as a usable option in the scrape tool").

From steamgrid/make_videos.py, which made the SP's Ports clips by hand: a port's game is found on the Steam store by
its name (store search; STEAM_NAMES for odd names, the user's own search names first), the highlighted trailer's HLS
stream is read from Steam's public appdetails, and a short silent clip is cut from START s in: videos/ports/<.sh stem>.mp4
at the chosen size (Small: 320 px, 15 fps). Only the game's name and app id go to Steam; no log-in, no key.

Rules as for every clip (clips.py): the user's own clip is never replaced; each clip made is recorded in _helper.json.
A trailer replaces an animated cover the helper made (a trailer is the better preview), never one it didn't.
Credits: videos/_trailers.json {"ports/<stem>.mp4": {"steam_app", "game", "source"}}.

Steam's answers go through pc/steam_trailers.py (Steam hosts only, size and time limits, odd answers = Bad). Offline
or Steam busy: the job stops and says so, nothing is changed. No trailer / not found / an answer it can't read: that
game is skipped (an animated cover may fill it later in the same run).

Steam and Epic shelves: not here. CartShelf PC streams a Steam game's trailer itself, and Epic's games are mostly not
on the Steam store.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
from pathlib import Path

from cartshelf.pc import steam_trailers as st
from cartshelf.scraper import Progress

from . import formatter, problems, store
from .clips import Clips
from .covers import load_record, preview_rel, save_record
from .jobs import NOT_GAMES, _Job, search_name

SEARCH = "https://store.steampowered.com/api/storesearch/?l=english&cc=US&term={}"
RECORD = "_trailers.json"
START = 8                    # seconds in: past the publisher logos (make_videos.py)
GRAB_TIMEOUT = 120           # seconds to read one short piece of a stream
RAW_MB = 1.5                 # a grabbed piece before converting, about (for the plan's estimate)

# Steam store names when a port's file name doesn't find the game (make_videos.py's list).
STEAM_NAMES = {
    "Binding Of Isaac Rebirth": "The Binding of Isaac: Rebirth",
    "DomeRomantik": "Dome Romantik",
    "Dungeons and Degenerate Gamblers": "Dungeons & Degenerate Gamblers",
    "FTL": "FTL: Faster Than Light",
    "Fallout 1": "Fallout: A Post Nuclear Role Playing Game",
    "TMNTShreddersRevenge": "Teenage Mutant Ninja Turtles: Shredder's Revenge",
    "Luck be a landlord": "Luck be a Landlord",
    "Golden Warden Demo": "Golden Warden",
}
NOT_ON_STEAM = {"Ocarina of Time (PC)", "Majoras Mask (PC)"}


class Offline(Exception):
    """Steam can't be reached (or is busy): the run's trailers stop here."""


def fold(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def find_app(name: str, get=st.http_get):
    """The store's {"id", "name"} for this name, or None. Never a near name: the first real run (2026-11-28) took
    "Risk of Rain 2" for "Risk of Rain" and "Shovel Knight Dig" for "Shovel Knight". So: the same letters and digits,
    else the same once the store name loses its subtitle (": Treasure Trove") or a "(2013)"."""
    data = json.loads(get(SEARCH.format(urllib.parse.quote(name))).decode("utf-8", "replace"))
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise st.Bad("not Steam's search answer")
    items = [i for i in items if isinstance(i, dict) and str(i.get("id", "")).isdigit() and isinstance(i.get("name"), str)]
    want = fold(name)
    for it in items:
        if fold(it["name"]) == want:
            return it
    for it in items:
        if want and want in {fold(re.sub(r"\s*\([^)]*\)", "", it["name"])), fold(re.split(r":| - ", it["name"])[0])}:
            return it
    return None


def games_for(card) -> list:
    from .covers import games_for as all_games
    return [g for g in all_games(card, ["ports"]) if not NOT_GAMES.match(g.path.name)]


def grab_command(ffmpeg: str, link: str, raw: Path, start: float, seconds: float) -> list:
    """A short piece of the stream, copied as it is (converted after). Only Steam's https links are read."""
    return [ffmpeg, "-v", "error", "-y", "-protocol_whitelist", "https,tls,tcp,crypto",
            "-ss", f"{start:.0f}", "-i", st.on_steam(link), "-t", f"{seconds + 1:.0f}", "-an", "-sn", "-c:v", "copy", raw]


class TrailersJob(_Job):
    def __init__(self, card, games: list, settings=None, ffmpeg=None, replace: bool = False,
                 queries: dict | None = None, gate=None, get=None):
        super().__init__()
        self.card = card
        self.games = [g for g in games if g.system.id == "ports" and not NOT_GAMES.match(g.path.name)]
        self.settings = settings or formatter.VideoSettings()
        self.ffmpeg = ffmpeg if ffmpeg is not None else formatter.find_ffmpeg()
        self.replace = replace
        self.queries = dict(queries or {})
        self.gate = gate or (lambda: None)
        self.get = get or st.http_get

    def run(self):
        p = self.progress = Progress(total=len(self.games))
        if not self.ffmpeg:
            p.message, p.finished = "Steam trailers need ffmpeg (part of the helper's install)", True
            return
        vdir = self.card.data / "videos"
        own, credits, covers = Clips(vdir), _load(vdir / RECORD), load_record(vdir)
        covers_before = len(covers)
        try:
            for game in self.games:
                if self.cancelled:
                    p.message = "Stopped"
                    break
                self.gate()
                p.current = game.title
                rel = preview_rel(game)
                target = vdir / rel
                made = own.is_made(rel)
                cover = rel in covers and made                       # the helper's animated cover: a trailer beats it
                if own.own(rel) or (target.is_file() and not cover and not (self.replace and made and rel in credits)):
                    p.skipped += 1
                    p.done += 1
                    continue
                try:
                    self._one(game, rel, target, own, credits, covers)
                except Offline:
                    raise
                except (st.Bad, ValueError, OSError) as exc:          # Steam answered something else: this game only
                    p.missing += 1
                    self.say(f"{game.title}: no trailer ({exc})")
                p.done += 1
        except Offline as exc:
            p.message = f"Steam trailers stopped: Steam can't be reached ({exc}). Nothing else was changed."
            self.stopped(exc)
        finally:
            own.save()
            if credits:
                _save(vdir / RECORD, credits)
            if len(covers) != covers_before:
                save_record(vdir, covers)
        if not p.message:
            p.message = f"Steam trailers: {p.found} new, {p.missing} ports have none"
        p.current = ""
        p.finished = True

    def _ask(self, fn, *args):
        try:
            return fn(*args)
        except urllib.error.HTTPError as exc:
            if exc.code in (408, 429) or exc.code >= 500:
                raise Offline(f"HTTP {exc.code}") from None
            raise st.Bad(f"HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            raise Offline(str(getattr(exc, "reason", exc))[:80]) from None

    def _one(self, game, rel, target, own, credits, covers):
        p = self.progress
        key = game.path.stem
        if key in NOT_ON_STEAM:
            p.missing += 1
            return
        query = self.queries.get(key) or STEAM_NAMES.get(key) or search_name(key, game.title)
        app = self._ask(find_app, query, self.get)
        masters = self._ask(st.trailer_masters, str(app["id"]), self.get) if app else []
        if not masters:
            p.missing += 1
            return
        link = self._ask(st.variant, masters[0], self.get, max(240, self.settings.profile.box[1]))
        if not link:
            raise st.Bad("no stream in the playlist")
        raw = store.cache_dir() / "trim" / f"trailer-{app['id']}.mp4"
        raw.parent.mkdir(parents=True, exist_ok=True)
        try:
            for start in (START, 0):                                  # a trailer shorter than START + the loop
                done = formatter._run(grab_command(self.ffmpeg, link, raw, start, self.settings.seconds),
                                      timeout=GRAB_TIMEOUT)
                if done.returncode == 0 and raw.is_file() and raw.stat().st_size > 20_000:
                    break
            else:
                p.errors += 1
                self.say(f"{game.title}: the trailer couldn't be read")
                self.failed(game.title, "the trailer couldn't be read")
                return
            kept = own.keep_copy(target, game.system.id) if own.unclear(rel) else None
            why = formatter.trim(self.ffmpeg, raw, target, self.settings, cover=True)     # from its start, silent
        finally:
            raw.unlink(missing_ok=True)
        if why:
            if kept:
                kept.unlink(missing_ok=True)
            p.errors += 1
            self.say(f"{game.title}: trailer not converted ({why})")
            self.failed(game.title, problems.convert_reason(why))
            return
        covers.pop(rel, None)
        credits[rel] = {"steam_app": int(app["id"]), "game": app["name"],
                        "source": f"https://store.steampowered.com/app/{app['id']}"}
        own.add(rel)
        p.found += 1
        self.say(f"{game.title}: Steam trailer of {app['name']}")


def _load(f: Path) -> dict:
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(f: Path, data: dict) -> None:
    from cartshelf import safe_fs
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    safe_fs.replace(tmp, f)
