"""The helper's two background jobs. Both only write files on the card and update
`progress` / `results` / `log`, so the window (or the command line) just polls them.

PortsJob    roms/ports/*.sh -> system/cartshelf/cartphotos/ports/<stem>.png (SteamGridDB cover
            in our own Deck-style shell). Credits go to cartphotos/ports/_credits.json.
RetroJob    cartshelf.scraper.ScrapeJob (ScreenScraper > TheGamesDB > libretro) for the retro
            systems, plus video snaps from ScreenScraper (the only source here that has them)
            into system/cartshelf/videos/<system>/<stem>.mp4 (a card's data folder: cards.Card.data).

No Steam trailers: they belong to their publishers, and the store endpoint isn't part of
Valve's documented Web API.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from cartshelf import scraper
from cartshelf.library import rom_stem, scan_system
from cartshelf.scraper import Progress
from cartshelf.systems import BY_ID, SYSTEMS

from . import carts, misses, problems, sgdb
from .cards import Card

log = logging.getLogger(__name__)

# SteamGridDB search names when a port's name doesn't find the right game: yours, {"file name": "search name"} in
# port_names.json beside the helper's settings (%APPDATA%/RetroShelfHelper)
def _port_names() -> dict:
    import json
    import os
    try:
        data = json.loads((Path(os.environ.get("APPDATA", "")) / "RetroShelfHelper" / "port_names.json").read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


QUERY = _port_names()
# launchers in roms/ports that aren't games
NOT_GAMES = re.compile(r"^(cartshelf|retroshelf|portmaster|install|harbourmaster)", re.I)  # OLD-NAME: retroshelf = before the rename
CREDITS = "_credits.json"
VIDEO_TYPES = ("video-normalized", "video")


def search_name(stem: str, title: str = "") -> str:
    """What to type into SteamGridDB for a port with no fix: the gamelist title if it's a real
    one, else the file name with (tags) dropped and CamelCase split."""
    base = title if title and title != stem else stem
    base = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", base).replace("_", " ").strip() or stem
    base = re.sub(r"\s+v\d+(?:\.\d+)+$", "", base, flags=re.I) or base      # "... Echoes of Wisdom v1.0.2" (a dump's version)
    if " " not in base:
        base = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", base)
    return base


def port_games(card: Card) -> list:
    """(stem, title) for every port launcher, CartShelf's own launchers left out."""
    from . import names
    games = names.apply(card, scan_system(BY_ID["ports"], card.roms, card.data / "labels"))   # the user's own names
    out = [(rom_stem(g.path), g.title) for g in games if not NOT_GAMES.match(g.path.name)]
    return sorted(out, key=lambda t: t[0].casefold())


class _Job(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.progress = Progress()
        self.results = []          # one dict per game, in order
        self.lines = []
        self.problems = []         # problems.Problem, for the Done page
        self._cancel = threading.Event()
        self._lock = threading.Lock()

    def cancel(self):
        self._cancel.set()

    @property
    def cancelled(self):
        return self._cancel.is_set()

    def say(self, text: str):
        with self._lock:
            self.lines.append(text)
        log.info("%s", text)

    def failed(self, title, why):
        """One game's failure for the Done page: an exception, or a plain reason."""
        self.problems.append(problems.Problem(title, why if isinstance(why, str) else problems.reason(why)))

    def stopped(self, why):
        """This whole step ended early (a refused key, the card gone...)."""
        self.failed("", why)


class PortsJob(_Job):
    def __init__(self, card: Card, client: sgdb.Client, queries: dict | None = None,
                 replace: bool = False, only: set | None = None, gate=None):
        super().__init__()
        self.card = card
        self.client = client
        if gate is not None:          # every request waits while the user is busy
            _get = client.get
            client.get = lambda url, headers: (gate(), _get(url, headers))[1]
        self.queries = dict(queries or {})
        self.replace = replace
        self.only = only
        self.out_dir = card.data / "cartphotos" / "ports"

    def _credits(self) -> dict:
        try:
            return json.loads((self.out_dir / CREDITS).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def run(self):
        p = self.progress
        try:
            games = [g for g in port_games(self.card) if self.only is None or g[0] in self.only]
            p.total = len(games)
            self.out_dir.mkdir(parents=True, exist_ok=True)
            credits = self._credits()
            carts.init()
            for stem, title in games:
                if self.cancelled:
                    p.message = "Stopped"
                    break
                p.current = title
                row = {"stem": stem, "title": title, "status": "", "game": "", "author": ""}
                self.results.append(row)
                target = self.out_dir / (stem + ".png")
                if target.is_file() and not self.replace:
                    row["status"] = "already has a cart"
                    p.skipped += 1
                    p.done += 1
                    continue
                try:
                    self._one(stem, title, row, target, credits)
                except sgdb.BadKey:
                    raise
                except sgdb.SGDBError as exc:
                    row["status"] = str(exc)
                    p.errors += 1
                    self.failed(title, exc)
                except OSError as exc:
                    row["status"] = f"could not write: {exc.strerror or exc}"
                    p.errors += 1
                    self.failed(title, exc)
                p.done += 1
            if credits:
                tmp = self.out_dir / (CREDITS + ".part")
                tmp.write_text(json.dumps(credits, indent=1, ensure_ascii=False), encoding="utf-8")
                from cartshelf import safe_fs
                safe_fs.replace(tmp, self.out_dir / CREDITS)   # retried: Windows may hold the file a moment
        except sgdb.SGDBError as exc:          # BadKey too
            p.message = str(exc)
            self.stopped(exc)
        except OSError as exc:
            p.message = f"Card problem: {exc}"
            self.stopped(exc)
        if not p.message:
            p.message = (f"Ports: {p.found} new carts, {p.missing} not found"
                         + (f", {p.skipped} kept" if p.skipped else "")
                         + (f", {p.errors} failed" if p.errors else ""))
        p.current = ""
        p.finished = True

    def _one(self, stem, title, row, target, credits):
        p = self.progress
        forced = self.queries.get(stem) or QUERY.get(stem)
        query = forced or search_name(stem, title)
        row["search"] = query
        found = self.client.search(query)
        if not found:
            row["status"] = "not on SteamGridDB"
            p.missing += 1
            return
        best, sim = sgdb.pick(found, query)
        if not forced and not sgdb.good_match(best, sim, query):
            row["status"] = f"no sure match (closest: {best.get('name', '?')})"
            row["game"] = best.get("name", "")
            p.missing += 1
            return
        covers = self.client.covers(best["id"])
        row["game"] = best.get("name", "")
        if not covers:
            row["status"] = "no cover on SteamGridDB"
            p.missing += 1
            return
        grid = covers[0]
        pic = carts.cart(self.client.image(grid))
        carts.save_png(pic, target)
        author = (grid.get("author") or {}).get("name", "")
        row.update(status="cart made", author=author, grid=grid["id"])
        credits[stem] = {"game": best.get("name", ""), "grid": grid["id"], "author": author,
                         "source": f"https://www.steamgriddb.com/grid/{grid['id']}"}
        p.found += 1
        self.say(f"{title}: {best.get('name', '')} (cover by {author or 'unknown'})")


class RetroJob(_Job):
    """Retro systems' art through CartShelf's own scraper, then ScreenScraper video snaps."""

    def __init__(self, card: Card, accounts: scraper.Accounts, systems: list | None = None,
                 art: bool = True, videos: bool = False, replace: bool = False,
                 get=scraper.http_get, pause: float = 1.0, settings=None, ffmpeg=None, gate=None):
        super().__init__()
        from . import formatter
        self.card = card
        self.accounts = accounts
        self.systems = systems
        self.art = art
        self.videos = videos and accounts.ss_ready
        self.replace = replace
        self.gate = gate or (lambda: None)
        # every request waits while the user is busy (gate), then goes out
        self.get = lambda url, _get=get: (self.gate(), _get(url))[1]
        self.pause = pause
        self.settings = settings or formatter.VideoSettings()
        self.ffmpeg = ffmpeg if ffmpeg is not None else (formatter.find_ffmpeg() if self.videos else None)
        self.inner = None
        self.earlier = []          # the art step's progress, once the video step has its own

    def games(self) -> list:
        from .cards import systems_for
        out = []
        for s in systems_for(self.card):
            if s.id == "ports" or (self.systems and s.id not in self.systems):
                continue
            out += scan_system(s, self.card.roms, self.card.data / "labels")
        from . import names
        return names.apply(self.card, out)          # searches by title use the user's own names

    def run(self):
        p = self.progress
        try:
            games = self.games()
        except OSError as exc:
            p.message = f"Card problem: {exc}"
            p.finished = True
            self.stopped(exc)
            return
        memo = {}
        if self.art:
            asked = misses.Asked(self.get)
            from .picks import Picks
            kept = Picks(self.card).picked_keys()      # a cover the user chose (or "nothing") stays, also with Replace
            self.inner = scraper.ScrapeJob([g for g in games if g.key not in kept], self.card.data / "labels", self.accounts,
                                           force=self.replace, get=asked, pause=self.pause)
            if self.inner.ss:          # ask ScreenScraper once per game, art and video alike
                self.inner.ss.medias = _remember(self.inner.ss.medias, memo)
            known = misses.Misses(f"ss{int(self.inner.ss is not None)}tgdb{int(self.inner.tgdb is not None)}")
            self.inner._art_for = self._noting(self._asked(self.inner._art_for, known, asked))
            self.progress = self.inner.progress
            try:
                self.inner.run()           # same thread: it only writes files + progress
            finally:
                known.save()
            art_msg = self.inner.progress.message
            noted = sum(x.title != "" for x in self.problems)
            for _ in range(self.inner.progress.errors - noted):    # found but not saved: the scraper keeps no name
                self.failed(None, problems.NOT_SAVED)
        else:
            art_msg = ""
        if self.videos and not self.cancelled:
            if self.inner:
                self.earlier = [self.inner.progress]
            self._videos(games, memo)
            vmsg = self.progress.message
            self.progress.message = "; ".join(m for m in (art_msg, vmsg) if m)
        self.progress.finished = True

    def cancel(self):
        super().cancel()
        if self.inner:
            self.inner.cancel()

    def _asked(self, art_for, known, asked):
        """The art lookup, without asking again for what no source had lately (misses.py)."""
        def lookup(game):
            if not self.replace and known.has(game):
                return None, None
            asked.start()
            data, kind = art_for(game)
            if not data and asked.sure:
                known.add(game)
            return data, kind
        return lookup

    def _noting(self, art_for):
        """The scraper's art lookup, with each failure's reason kept for the Done page."""
        def lookup(game):
            try:
                return art_for(game)
            except scraper.StopScraping as exc:
                self.stopped(exc)
                raise
            except (scraper.ScrapeError, OSError) as exc:
                self.failed(game.title, exc)
                raise
        return lookup

    def _videos(self, games, memo):
        from .clips import Clips
        own = Clips(self.card.data / "videos")
        try:
            self._video_games(games, memo, own)
        finally:
            own.save()

    def _video_games(self, games, memo, own):
        from . import covers
        ss = scraper.ScreenScraper(self.accounts, self.get)
        ss.medias = _remember(ss.medias, memo)
        p = self.progress = Progress(total=len(games))
        vdir = self.card.data / "videos"
        record = covers.load_record(vdir)      # animated covers this helper made: a real video wins
        replaced = False
        for game in games:
            if self.cancelled:
                p.message = "Stopped"
                break
            p.current = game.title
            rel = f"{game.system.id}/{rom_stem(game.path)}.mp4"
            target = vdir / rel
            just_a_cover = rel in record
            if game.system.id not in scraper.SS_SYSTEMS or own.own(rel) or (
                    not self.replace and not just_a_cover and (target.is_file() or game.video)):
                p.skipped += 1
                p.done += 1
                continue
            try:
                medias = ss.medias(game.system.id, scraper.rom_info(game.path, game.system.id))
                media = scraper.pick_media(medias, VIDEO_TYPES)
                if not media:
                    p.missing += 1
                else:
                    status, data = self.get(media["url"])
                    if status == 200 and len(data) > 1024 and data[4:8] in (b"ftyp", b"moov"):
                        kept = own.keep_copy(target, game.system.id) if own.unclear(rel) else None
                        if self._save_video(data, target, game):
                            own.add(rel)
                            p.found += 1
                            if record.pop(rel, None) is not None:
                                replaced = True
                        else:
                            if kept:
                                kept.unlink(missing_ok=True)
                            p.errors += 1
                    else:
                        p.errors += 1
                        self.failed(game.title, "ScreenScraper didn't send the video")
            except scraper.StopScraping as exc:
                p.message = str(exc)
                self.stopped(exc)
                break
            except (scraper.ScrapeError, OSError) as exc:
                p.errors += 1
                self.failed(game.title, exc)
                log.warning("video for %s failed: %s", game.key, exc)
            p.done += 1
            if self.pause:
                time.sleep(self.pause)
        if replaced:
            covers.save_record(vdir, record)
        if not p.message:
            p.message = f"Videos: {p.found} new, {p.missing} not found"
        p.current = ""


    def _save_video(self, data: bytes, target, game) -> bool:
        """The download is trimmed into a short loop (formatter.trim) from a temporary file in
        the helper's cache, which is then deleted: no original is kept. Without ffmpeg the clip
        is saved as it came."""
        from cartshelf import safe_fs
        from . import formatter, store
        target.parent.mkdir(parents=True, exist_ok=True)
        if not self.ffmpeg:
            tmp = target.with_suffix(".mp4.part")
            tmp.write_bytes(data)
            safe_fs.replace(tmp, target)   # retried: Windows may hold the file a moment
            return True
        raw = store.cache_dir() / "trim" / f"{game.system.id}-{rom_stem(game.path)}.download.mp4"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(data)
        try:
            why = formatter.trim(self.ffmpeg, raw, target, self.settings)
        finally:
            raw.unlink(missing_ok=True)
        if why:
            self.say(f"{game.title}: video not trimmed ({why})")
            self.failed(game.title, problems.convert_reason(why))
            return False
        return True


def _remember(fn, memo: dict):
    def medias(system_id, rom):
        k = (system_id, rom.name, rom.size, rom.crc)
        if k not in memo:
            memo[k] = fn(system_id, rom)
        return memo[k]
    return medias
