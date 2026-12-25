"""Posters and wide backgrounds from SteamGridDB for ONE game, for the poster picker (owner 2026-12-22) and for a cart without a real scan
(label_fill.py, 2026-12-24): only with the person's own API key. Mostly made by fans: labelled "Fan-made".

Every picture it has for the game can be reached (owner 2026-12-24), best rated first, without taking them all: Search reads the lists a page
at a time and gives small previews in batches, the best ones at once and more when Load more is pressed. The picker judges those (smart_crop.py);
the full picture is downloaded for the one picked only.

Gentle on the site: a whole shelf gets one picture for each game that has none, each game once; at most NAMES searches and GAMES games, a pause between requests, and "too many
requests" ends it. To take SteamGridDB out: delete this file (and its test); scraper.py, label_fill.py, art_menus.py, drop_sort.py and poster_pick.py go
on without it. Without a key nothing is asked. The key goes in a header only, never in an address, a log or a message.

Asked for (their OpenAPI file 2.10.0, read 2026-12-22 and 24: 50 a page, pages from 0; a wrong key gets a 401): static PNG / JPEG pictures,
nothing marked adult, joke or flashing; no logos or icons, and of the grids only full posters (not the blurred, white-logo and material
styles). Their answers don't say which picture is official, so none is called that."""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

from . import __version__

log = logging.getLogger(__name__)

API = "https://www.steamgriddb.com/api/v2/"
USER_AGENT = f"CartShelf/{__version__} (+https://github.com/CartShelf/CartShelf)"
TOO_MANY = "SteamGridDB: too many requests, try again later"
KEY = "sgdb_key"          # accounts.json
API_GAP, IMAGE_GAP = 1.0, 0.1             # seconds between two questions, and before each small preview
NAMES = 3                 # names searched for at most (a port has a few forms of its own)
GAMES = 2                 # games of exactly that name looked at (a remake often has its original's name)
PAGE = 50                 # pictures in one answer (their most)
SKIP_IDS = {776125, 790582}              # ready-made carts with Valve's logo: never picked
COMMON = f"types=static&mimes=image/png,image/jpeg&nsfw=false&humor=false&epilepsy=false&limit={PAGE}"
# type: (address, what to ask for, about its size, how many in the first batch)
KINDS = {"sgdb-grid": ("grids", "dimensions=600x900,342x482,660x930&styles=alternate,no_logo&" + COMMON, (600, 900), 12),
         "sgdb-square": ("grids", "dimensions=512x512,1024x1024&styles=alternate,no_logo&" + COMMON, (1024, 1024), 8),
         "sgdb-wide": ("grids", "dimensions=920x430,460x215&styles=alternate,no_logo&" + COMMON, (920, 430), 4),
         "sgdb-hero": ("heroes", "dimensions=1920x620,1600x650,3840x1240&styles=alternate&" + COMMON, (1920, 620), 6)}
FIRST = 30                # small previews in the first batch for one cart
MORE = 24                 # small previews in each later batch (Load more)


class Error(Exception):
    """Nothing (more) from SteamGridDB; the words are safe to show and log."""


def account_row(app):
    """Accounts > SteamGridDB key (owner 2026-12-22), under ScreenScraper: typed or cleared there. Here, so that a build without this
    file has no row either."""
    from .art_menus import _acc_text
    take_key_file(app)
    return _acc_text(app, "SteamGridDB key", KEY, True, "Free, for more posters and cart art: from your profile on steamgriddb.com. Type it, or copy it "
                     "as steamgriddb-key.txt into Drop games here.")


# -- the key from a text file (owner 2026-12-22: too long to type on a handheld) ------------------------------------------

ADDED = "SteamGridDB key added"
NOT_A_KEY = "The SteamGridDB key file has no key in it"
NOT_SAVED = "The SteamGridDB key couldn't be saved"
FILE_MAX = 4096           # bytes: more is no key file


def key_in(raw: bytes) -> str:
    """The key in a text file's bytes, "" when there is none: 32 hex digits (as SteamGridDB's are; words around them don't matter), or a
    file that is nothing but one long word of letters and digits. Notepad's encodings are all read."""
    code = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    text = raw.decode(code, "replace").strip()
    found = set(re.findall(r"(?<![0-9A-Za-z])[0-9a-fA-F]{32}(?![0-9A-Za-z])", text))
    if len(found) == 1:
        return found.pop()
    return text if re.fullmatch(r"[0-9A-Za-z_-]{24,128}", text) else ""


def _key_files(folder) -> list:
    """(path, size, time) of the .txt files with "grid" and "key" in their names, oldest first."""
    out = []
    try:
        with os.scandir(folder) as items:
            for e in items:
                low = e.name.lower()
                if low.endswith(".txt") and "grid" in low and "key" in low and low[0] != "." and e.is_file(follow_symlinks=False):
                    st = e.stat(follow_symlinks=False)
                    out.append((e.path, st.st_size, st.st_mtime))
    except OSError:
        return []
    return sorted(out, key=lambda f: f[2])


def take_key_file(app) -> None:
    """A key file in "Drop games here" is saved as if its key had been typed on Accounts, then deleted (only once the key is saved). Looked
    for when that folder changes (drop_sort.py: at the start too), and when Accounts or the poster picker opens. The key and
    the file's name go into no message and no log."""
    from . import drop_sort
    acc = getattr(app, "accounts", None)
    files = _key_files(drop_sort.folder_for(app.cfg)) if acc is not None else []
    if not files:
        return
    told, held = app.__dict__.setdefault("_sgdb_told", set()), drop_sort.open_by_samba()
    for path, size, when in files:
        if path in held or (path, size, when) in told:         # still being copied, or its line was shown already
            continue
        try:
            raw = Path(path).read_bytes() if size <= FILE_MAX else b""
        except OSError as exc:
            log.warning("SteamGridDB key file not read (%s)", type(exc).__name__)
            continue
        key = key_in(raw)
        if not key:
            if 0 <= time.time() - when < drop_sort.SETTLE_S:     # just written: perhaps not all of it yet
                continue
            told.add((path, size, when))
            app.notify(NOT_A_KEY, 5, whole=True)
            continue
        was, acc.sgdb_key = acc.sgdb_key, key
        if not acc.save():
            acc.sgdb_key = was
            told.add((path, size, when))
            app.notify(NOT_SAVED, 5, whole=True)
            continue
        try:
            os.unlink(path)
            app.notify(ADDED, 5, whole=True)
        except OSError:
            told.add((path, size, when))
            app.notify(ADDED + ". Please delete its file", 5, whole=True)


def http_get(url: str, headers: dict, timeout: float = 25) -> tuple:
    import urllib.error                      # (here: Accounts loads this file for its row, no network code with it)
    import urllib.request
    try:
        from . import net_open
        with net_open.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
            from .scraper import read_all
            return resp.status, read_all(resp)
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except Exception as exc:                 # (its words may hold a header: only its type is told)
        raise Error(f"no answer from SteamGridDB ({type(exc).__name__})") from None


def _picture_address(url) -> str:
    """The address when it is SteamGridDB's own, else ""."""
    import urllib.parse
    parts = urllib.parse.urlsplit(str(url or ""))
    host = (parts.hostname or "").lower()
    return url if parts.scheme == "https" and (host == "steamgriddb.com" or host.endswith(".steamgriddb.com")) else ""


def _marked(p: dict) -> bool:
    """Adult, a joke or flashing: as a field of its own or among the picture's tags."""
    tags = p.get("tags") if isinstance(p.get("tags"), list) else ()
    return any(p.get(mark) or mark in tags for mark in ("nsfw", "humor", "epilepsy"))


class Client:
    def __init__(self, key: str, get=None, sleep=time.sleep, stopped=lambda: False, clock=time.monotonic):
        self._key, self._get, self._sleep, self._clock = key.strip(), get or http_get, sleep, clock
        self.stopped = stopped
        self._asked = None                 # when the last question was asked

    def ask(self, path: str) -> dict:
        """The answer; {} when they have nothing there."""
        if self._asked is not None:
            left = self._asked + API_GAP - self._clock()
            if left > 0:
                self._sleep(left)
        self._asked = self._clock()
        status, body = self._get(API + path, {"Authorization": "Bearer " + self._key, "User-Agent": USER_AGENT})
        if status == 401:
            raise Error("SteamGridDB refused the key")
        if status == 429:
            raise Error(TOO_MANY)
        if status == 404:
            return {}
        if status != 200:
            raise Error(f"SteamGridDB answered {status}")
        try:
            got = json.loads(body.decode("utf-8", "replace"))
            data = got.get("data")
        except (ValueError, AttributeError):
            raise Error("SteamGridDB sent something unexpected") from None
        return {**got, "data": [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []}

    def games(self, names) -> list:
        """The ids of the games called exactly one of `names` (case and punctuation aside; the first name that has any)."""
        import urllib.parse
        from .scraper import same_title
        for name in list(names)[:NAMES]:
            want = same_title(name)
            if not want or self.stopped():
                continue
            hits = [g["id"] for g in self.ask("search/autocomplete/" + urllib.parse.quote(name, safe="")).get("data", ())
                    if isinstance(g.get("id"), int) and same_title(str(g.get("name", ""))) == want]
            if hits:
                return hits[:GAMES]
        return []

    def picture(self, url: str) -> bytes:
        """A picture's bytes, b"" when it isn't there."""
        url = _picture_address(url)
        if not url:
            return b""
        status, data = self._get(url, {"User-Agent": USER_AGENT})     # (the key isn't sent for a picture)
        if status == 429:
            raise Error(TOO_MANY)
        return data if status == 200 else b""

    def pause(self) -> None:
        self._sleep(IMAGE_GAP)


class _List:
    """One type's pictures of the games, page after page, best rated first: `queue` is read and not looked at yet."""

    def __init__(self, kind: str, games: list):
        self.what, self.query = KINDS[kind][:2]
        self.games = list(games)
        self.page, self.queue, self.seen = 0, [], set()
        self.totals = {}                   # game -> how many it has (their count)
        self.looked = 0                    # taken from the queue, or left out as not wanted

    @property
    def ended(self) -> bool:
        return not self.games and not self.queue

    @property
    def total(self) -> int:
        return max(sum(self.totals.values()), self.looked + len(self.queue))

    def next(self, client: Client):
        """The next picture's entry, None when there is none (or the search was stopped)."""
        while not self.queue and self.games:
            new, on = [], []
            for gid in self.games:
                if client.stopped():
                    return None
                got = client.ask(f"{self.what}/game/{gid}?{self.query}&page={self.page}")
                data = got.get("data", [])
                fresh = [p for p in data if p.get("id") not in self.seen]
                self.seen.update(p.get("id") for p in data)
                if isinstance(got.get("total"), int):
                    self.totals[gid] = got["total"]
                # another page? By their count, else when this one was full; never after a page that brought nothing new
                if fresh and (self.page + 1) * PAGE < self.totals.get(gid, PAGE * (self.page + 1) + (len(data) >= PAGE)):
                    on.append(gid)
                good = [p for p in fresh if not _marked(p) and p.get("id") not in SKIP_IDS
                        and p.get("mime", "image/png") in ("image/png", "image/jpeg") and _picture_address(p.get("url"))]
                self.looked += len(fresh) - len(good)
                new += good
            new.sort(key=lambda p: (p.get("style") == "no_logo", -p["score"] if isinstance(p.get("score"), int) else 0))
            self.queue, self.games, self.page = new, on, self.page + 1
        if not self.queue:
            return None
        self.looked += 1
        return self.queue.pop(0)


class Search:
    """One game's pictures, in batches. `ended`: nothing more to come (all seen, or the site said no)."""

    def __init__(self, client: Client, names):
        self.client, self.names, self.lists = client, names, None
        self.failed = False

    def ended(self, kinds=None) -> bool:
        return self.failed or (self.lists is not None and all(lst.ended for k, lst in self.lists.items() if kinds is None or k in kinds))

    def count(self, kinds=None) -> tuple:
        """(looked at, all there are) of these types."""
        lists = [lst for k, lst in (self.lists or {}).items() if kinds is None or k in kinds]
        return sum(lst.looked for lst in lists), sum(lst.total for lst in lists)

    def batch(self, kinds=None):
        """(type, small preview's bytes, the full picture's address) one after another: the first time the best few of each type (or FIRST of
        the `kinds` that fit one cart), later MORE ones of the `kinds` the person is looking through, in turns."""
        try:
            first = self.lists is None
            if first:
                games = self.client.games(self.names)
                if self.client.stopped():
                    return
                self.lists = {k: _List(k, games) for k in KINDS}
            if first and kinds is None:
                plan = [k for k in KINDS for _ in range(KINDS[k][3])]
            else:
                open_ = [k for k in KINDS if (kinds is None or k in kinds) and not self.lists[k].ended]
                plan = [open_[n % len(open_)] for n in range(FIRST if first else MORE)] if open_ else []
            for kind in plan:
                if self.client.stopped():
                    return
                entry = self.lists[kind].next(self.client)
                if entry is None:
                    continue
                self.client.pause()
                data = self.client.picture(entry.get("thumb")) or self.client.picture(entry["url"])
                if data:
                    yield kind, data, entry["url"]
        except Error:
            self.failed = True
            raise


def names_of(game) -> list:
    from . import port_origins
    if port_origins.is_candidate(game):
        return port_origins.names_of(game)
    name = port_origins.clean(getattr(game, "title", ""))
    return [name] if name else []
