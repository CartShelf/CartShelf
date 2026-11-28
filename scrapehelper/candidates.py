"""Every cover the user's sources have for one game, to choose from (owner's OK of the plan, 2026-11-25; plan part 1 + 3).

Only for a game the user opens on the Choose page: never for the whole list. The same sources and rules as the download:
  libretro thumbnails (no account; GitHub copies): Named_Boxarts for the file name, its revision-free names and other regions,
                       then Named_Titles / Named_Snaps (marked "title screen" / "screenshot");
  SteamGridDB          the user's own key: the best two name matches, portrait and wide grids, previews from its "thumb";
  TheGamesDB           the user's own key: front boxes of every hit (not only the first);
  ScreenScraper        the user's login in a build with developer access: box / label / cart pictures in every region.
No search engines, no other sites. One request at a time with a gap per source; answers are cached on this PC.
ScreenScraper's picture addresses carry the log-in: they stay in memory only, never in a file, a log or an error.
"""
from __future__ import annotations

import hashlib
import io
import threading
import time
import urllib.parse
from dataclasses import dataclass, field

from cartshelf import safe_fs, scraper
from cartshelf.library import rom_stem

from . import match, sgdb, store

GAP = {"libretro": 0.3, "tgdb": 1.0, "ss": 1.0}       # s between this source's requests (SteamGridDB: sgdb.Client's own)
MAX = 12                                              # candidates shown for one game
LIBRETRO_KINDS = (("Named_Boxarts", "box art", ""), ("Named_Titles", "title screen", "title screen"),
                  ("Named_Snaps", "screenshot", "screenshot"))
SS_KINDS = (("box-2D", "box"), ("support-texture", "label scan"), ("support-2D", "cart photo"))
SS_KIND_OF = {"box-2D": "art", "support-texture": "label", "support-2D": "cart"}
WIDE = "920x430,460x215"
TALL = "600x900,342x482,660x930"


@dataclass
class Candidate:
    source: str                 # "libretro" | "steamgriddb" | "thegamesdb" | "screenscraper"
    what: str                   # "box art", "screenshot", "grid", "box (Europe)" ...
    name: str                   # the game's name at the source (so a wrong game shows)
    ident: str                  # unique and safe for a file name: "libretro-boxarts-<hash>", "sgdb-12345"
    size: tuple = ()            # (w, h) when known
    author: str = ""
    link: str = ""              # a public page, never an address with a log-in in it
    note: str = ""              # "Cover of the original game" / "Other region" / "Screenshot"
    kind: str = "art"           # CartShelf's kind if it becomes the game's main picture: "art" | "label" | "cart"
    _full: object = field(default=None, repr=False, compare=False)       # () -> bytes
    _preview: object = field(default=None, repr=False, compare=False)    # () -> bytes
    data: bytes = field(default=b"", repr=False, compare=False)          # the full picture, once fetched

    @property
    def label(self) -> str:
        return {"libretro": "libretro", "steamgriddb": "SteamGridDB", "thegamesdb": "TheGamesDB",
                "screenscraper": "ScreenScraper"}.get(self.source, self.source) + " " + self.what

    def full(self) -> bytes:
        if not self.data:
            self.data = self._full()
            if not scraper.image_ext(self.data):
                self.data = b""
                raise scraper.ScrapeError("not a PNG or JPEG")
        return self.data

    def preview(self) -> bytes:
        return self._preview() if self._preview else self.full()


def picture_size(data: bytes) -> tuple:
    from . import pictures            # pygame: the built helper has no Pillow
    return pictures.size(data)


def fit(size: tuple, label_aspect: float) -> str:
    """How a picture of `size` sits on a label of this shape: "Fits" / "Trimmed a little" / "Blurred sides" (CartShelf's
    own numbers: label_fit crops to 1.3x, shapeart's LOGO_FROM 1.1x)."""
    from .shapeart import LOGO_FROM, MAX_CROP, ratio
    if not size or not size[0] or not size[1] or not label_aspect:
        return ""
    r = ratio(size[0] / size[1], label_aspect)
    return "Fits" if r <= LOGO_FROM else "Trimmed a little" if r <= MAX_CROP else "Blurred sides"


def label_aspect(game) -> float:
    from cartshelf import shapes
    from .shapeart import LABEL_ASPECT
    base = shapes.base_of(game.system)
    media = "port" if shapes.flexible(base.id) else base.media
    return LABEL_ASPECT.get(media, 0.0)


class Finder:
    """One per Choose page. `get(url) -> (status, body)` goes through the run's gate; `client` = sgdb.Client or None."""

    def __init__(self, accounts=None, client=None, get=scraper.http_get, sleep=time.sleep, clock=time.monotonic):
        self.acc = accounts or scraper.Accounts()
        self.client = client
        self.get, self.sleep, self.clock = get, sleep, clock
        self.ss = scraper.ScreenScraper(self.acc, self._get("ss")) if self.acc.ss_ready else None
        self.tgdb = scraper.TheGamesDB(self.acc, self._get("tgdb")) if self.acc.tgdb_ready else None
        self._last: dict = {}
        self._lock = threading.Lock()
        self.requests = 0

    def _get(self, source):
        def get(url):
            with self._lock:
                left = self._last.get(source, -1e9) + GAP.get(source, 1.0) - self.clock()
                if left > 0:
                    self.sleep(left)
                self._last[source] = self.clock()
                self.requests += 1
            return self.get(url)
        return get

    def _cached(self, source, url, fetch, name=""):
        """A picture from the PC's cache, else fetched (and kept). The cache file is named by `name`, else by a hash of the
        address (never for an address with a log-in in it: ScreenScraper's pictures pass their own `name`)."""
        f = store.cache_dir() / "choose" / (name or hashlib.sha256(url.encode("utf-8")).hexdigest()[:32])
        try:
            return f.read_bytes()
        except OSError:
            pass
        status, body = fetch(url)
        if status != 200 or not scraper.image_ext(body):
            raise scraper.ScrapeError(f"{source} picture did not download ({status})")
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".part")
            tmp.write_bytes(body)
            safe_fs.replace(tmp, f)
        except OSError:
            pass
        return body

    # -- the sources ---------------------------------------------------------------------------------------------------
    def libretro(self, game, names: list) -> list:
        folder = scraper.LIBRETRO_SYSTEMS.get(game.system.id)
        if not folder:
            return []
        base = scraper.LIBRETRO_GITHUB + urllib.parse.quote(folder.replace(" ", "_")) + "/master/"
        get, out, hit = self._get("libretro"), [], None
        stem = rom_stem(game.path)
        for name in names:
            url = base + "Named_Boxarts/" + urllib.parse.quote(name.translate(scraper._ILLEGAL)) + ".png"
            status, body = get(url)
            if status == 200 and scraper.image_ext(body):
                other = name.casefold() not in {n.casefold() for n in scraper.libretro_names(stem)}
                out.append(self._libretro_one(url, body, name, "box art", "Other region" if other else ""))
                hit = hit or name
                if len(out) >= 2:
                    break
        for kind, what, note in LIBRETRO_KINDS[1:]:
            name = hit or names[0] if names else None
            if not name:
                break
            url = base + kind + "/" + urllib.parse.quote(name.translate(scraper._ILLEGAL)) + ".png"
            status, body = get(url)
            if status == 200 and scraper.image_ext(body):
                out.append(self._libretro_one(url, body, name, what, note.capitalize()))
        return out

    @staticmethod
    def _libretro_one(url, body, name, what, note):
        ident = "libretro-" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        return Candidate("libretro", what, name, ident, picture_size(body), note=note, data=body,
                         link="https://github.com/libretro-thumbnails", _full=lambda b=body: b)

    def steamgriddb(self, game, query: str, wide: bool) -> list:
        if self.client is None or not query:
            return []
        found = self.client.search(query)
        if not found:
            return []
        scored = sorted(((sgdb.similarity(g.get("name", ""), query), g) for g in found[:8]), key=lambda t: -t[0])
        out = []
        for sim, g in [t for t in scored if t[0] >= 0.6][:2]:
            for dims in ((WIDE, TALL) if wide else (TALL, WIDE)):
                for grid in self.client.grids(g["id"], dims, limit=3 if dims == (WIDE if wide else TALL) else 1):
                    author = (grid.get("author") or {}).get("name", "")
                    out.append(Candidate("steamgriddb", "grid", g.get("name", ""), f"sgdb-{int(grid['id'])}",
                                         (grid.get("width", 0), grid.get("height", 0)), author,
                                         f"https://www.steamgriddb.com/grid/{int(grid['id'])}",
                                         _full=lambda gr=grid: self.client.image(gr), _preview=lambda gr=grid: self.client.thumb(gr)))
        return out

    def thegamesdb(self, game, query: str) -> list:
        platform = scraper.TGDB_PLATFORMS.get(game.system.id)
        if self.tgdb is None or platform is None or not query:
            return []
        data = self.tgdb._json("Games/ByGameName", name=query, **{"filter[platform]": platform})
        games = ((data.get("data") or {}).get("games") or [])[:4]
        if not games:
            return []
        ids = ",".join(str(g.get("id")) for g in games)
        data = self.tgdb._json("Games/Images", games_id=ids, **{"filter[type]": "boxart"})
        payload = data.get("data") or {}
        bases = payload.get("base_url") or {}
        full_base, small_base = bases.get("original", ""), bases.get("thumb", "") or bases.get("small", "")
        out = []
        for g in games:
            front = next((i for i in (payload.get("images") or {}).get(str(g.get("id"))) or [] if i.get("side") == "front"), None)
            if not front or not full_base:
                continue
            size = tuple(int(v) for v in str(front.get("resolution", "")).split("x") if v.isdigit())
            get = self._get("tgdb")
            out.append(Candidate("thegamesdb", "box", str(g.get("game_title", "")), f"tgdb-{int(front.get('id', 0))}",
                                 size if len(size) == 2 else (),
                                 link=f"https://thegamesdb.net/game.php?id={int(g.get('id'))}",
                                 _full=lambda u=full_base + front["filename"], get=get: self._cached("TheGamesDB", u, get),
                                 _preview=(lambda u=small_base + front["filename"], get=get: self._cached("TheGamesDB", u, get))
                                 if small_base else None))
        return out

    def screenscraper(self, game) -> list:
        if self.ss is None or game.system.id not in scraper.SS_SYSTEMS:
            return []
        medias = self.ss.medias(game.system.id, scraper.rom_info(game.path, game.system.id))
        out, get = [], self._get("ss")
        for kind, what in SS_KINDS:
            for m in [m for m in medias if m.get("type") == kind and m.get("url")][:2]:
                region = str(m.get("region", "")).upper()
                tag = hashlib.sha256((game.key + kind + region + str(m.get("crc", ""))).encode("utf-8")).hexdigest()[:16]
                out.append(Candidate("screenscraper", f"{what} ({region})" if region else what, game.title,
                                     f"ss-{tag}", kind=SS_KIND_OF[kind],
                                     _full=lambda u=m["url"], n=f"ss-{tag}": self._cached("ScreenScraper", u, get, n)))
        return out

    # -- all of them ---------------------------------------------------------------------------------------------------
    def find(self, game, queries: list, errors: list | None = None) -> list:
        """Candidates for `game`, best sources first. `queries` = match.queries(...) (or the user's typed name). A source
        that fails adds its words to `errors` (never an address) and the others still run."""
        errors = [] if errors is None else errors
        stem = rom_stem(game.path)
        sure = [q for q in queries if q.why != "original"]
        original = next((q for q in queries if q.why == "original"), None)
        names = scraper.libretro_names(stem) + match.region_names(stem)
        out = []

        def run(what, fn):
            try:
                return fn()
            except sgdb.BadKey:
                errors.append("SteamGridDB refused the key")
            except (scraper.ScrapeError, sgdb.SGDBError, OSError, ValueError) as exc:
                errors.append(f"{what}: {_words(exc)}")
            return []
        wide = label_aspect(game) >= 1.4
        main = sure[0].name if sure else (original.name if original else match.clean(stem))
        out += run("ScreenScraper", lambda: self.screenscraper(game))
        if not match.is_hack(stem):
            out += run("libretro", lambda: self.libretro(game, names))
        out += run("SteamGridDB", lambda: self.steamgriddb(game, main, wide))
        out += run("TheGamesDB", lambda: self.thegamesdb(game, main))
        if original is not None:
            more = run("SteamGridDB", lambda: self.steamgriddb(game, original.name, wide))
            more += run("TheGamesDB", lambda: self.thegamesdb(game, original.name))
            for c in more:
                c.note = "Cover of the original game"
            out += more
        elif match.is_hack(stem):
            for c in out:
                c.note = c.note or "May be the original game's cover"
        seen, uniq = set(), []
        for c in out:
            if c.ident not in seen:
                seen.add(c.ident)
                uniq.append(c)
        return uniq[:MAX]


def _words(exc) -> str:
    """An error's words without anything that looks like an address or a log-in."""
    import re
    text = str(exc)
    text = re.sub(r"https?://\S+", "(address)", text)
    text = re.sub(r"(?i)(devpassword|sspassword|password|apikey|devid|ssid)=\S+", "(log-in)", text)
    return text[:160]
