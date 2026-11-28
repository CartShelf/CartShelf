"""SteamGridDB, with the user's own API key, throttled and cached.

SteamGridDB's terms: personal, non-commercial use; no redistributing its content; no heavy
automated load. So: the user brings their own key, the art goes onto their own card only, at
most one API request per API_GAP seconds, and every answer / picture is cached on this PC so
a re-run doesn't ask again (API answers for CACHE_DAYS, pictures for good).
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://www.steamgriddb.com/api/v2/"
USER_AGENT = "CartShelf-ScrapeHelper/0.1"
API_GAP = 1.0           # seconds between API requests
IMAGE_GAP = 0.5         # seconds between picture downloads
CACHE_DAYS = 14
MIN_MATCH = 0.8         # name similarity needed to trust a search hit (make_altart.py's rule)
# Other artists' ready-made Deck carts with Valve's STEAM DECK logo: never picked.
SKIP_GRIDS = {776125, 790582}
DIMENSIONS = "600x900,342x482,660x930"   # portrait covers, best fit for the shell's window first


class SGDBError(Exception):
    pass


class BadKey(SGDBError):
    pass


def http_get(url: str, headers: dict, timeout: float = 30) -> tuple:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""
    except (urllib.error.URLError, OSError) as exc:
        raise SGDBError(f"network error: {getattr(exc, 'reason', exc)}") from None


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}


def plain(s: str) -> str:
    """norm() with roman sequel numbers as digits: "Hades II" and "Hades 2" are the same name."""
    return norm(" ".join(ROMAN.get(w, w) for w in re.findall(r"[a-z0-9]+", s.lower())))


def numbers(s: str) -> set:
    """Sequel numbers in a name ("Fallout 2" -> {"2"}); roman II..X count too."""
    words = re.findall(r"[a-z0-9]+", s.lower())
    return {ROMAN.get(w, w).lstrip("0") or "0" for w in words if w.isdigit() or w in ROMAN}


def similarity(name: str, title: str) -> float:
    """Name likeness, 0..1. A different sequel number ("Fallout 2" vs "Fallout 3", found in
    the first live test, 2026-11-21) can't be a match however alike the letters are."""
    if numbers(name) != numbers(title):
        return 0.0
    # "Fallout 2: A Post Nuclear Role Playing Game" is "Fallout 2" with a subtitle
    return max(difflib.SequenceMatcher(None, plain(n), plain(title)).ratio()
               for n in {name, name.split(":")[0]})


def pick(found: list, title: str):
    """(best, similarity): best name match; among equally good ones the OLDEST release
    (an original wins over a remake of the same name). From make_altart.py."""
    scored = [(similarity(g.get("name", ""), title), g) for g in found[:8]]
    top = max(s for s, _ in scored)
    ties = [g for s, g in scored if s >= top - 0.02]
    best = min(ties, key=lambda g: g.get("release_date") or 10 ** 11)
    return best, top


def good_match(best: dict, sim: float, title: str) -> bool:
    name = best.get("name", "")
    if numbers(name) != numbers(title):
        return False
    return sim >= MIN_MATCH or norm(title) in norm(name)


class Client:
    def __init__(self, key: str, cache: Path, get=http_get, sleep=time.sleep, clock=time.monotonic):
        self.key = key.strip()
        self.cache = Path(cache)
        self.get = get
        self.sleep = sleep
        self.clock = clock
        self._last = {"api": -1e9, "img": -1e9}
        self._lock = threading.Lock()
        self.requests = 0       # real network requests made (tests, the log)

    def _wait(self, kind: str, gap: float):
        with self._lock:
            left = self._last[kind] + gap - self.clock()
            if left > 0:
                self.sleep(left)
            self._last[kind] = self.clock()

    def _cache_file(self, kind: str, name: str) -> Path:
        return self.cache / kind / name

    def api(self, path: str):
        name = hashlib.sha1(path.encode()).hexdigest() + ".json"
        f = self._cache_file("api", name)
        try:
            if time.time() - f.stat().st_mtime < CACHE_DAYS * 86400:
                return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self._wait("api", API_GAP)
        self.requests += 1
        status, body = self.get(API + path, {"Authorization": "Bearer " + self.key,
                                             "User-Agent": USER_AGENT})
        if status in (401, 403):
            raise BadKey("SteamGridDB refused the API key. Check it on your SteamGridDB profile.")
        if status == 404:
            data = {"success": False, "data": []}
        elif status == 429:
            raise SGDBError("SteamGridDB says too many requests. Wait a while, then try again.")
        elif status != 200:
            raise SGDBError(f"SteamGridDB answered {status}")
        else:
            try:
                data = json.loads(body.decode("utf-8", errors="replace"))
            except ValueError:
                raise SGDBError("SteamGridDB sent something unexpected") from None
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data), encoding="utf-8")
        return data

    def check_key(self) -> bool:
        """True if the key works (one small request, not cached)."""
        self._wait("api", API_GAP)
        self.requests += 1
        status, _ = self.get(API + "search/autocomplete/tetris",
                             {"Authorization": "Bearer " + self.key, "User-Agent": USER_AGENT})
        if status in (401, 403):
            return False
        if status != 200:
            raise SGDBError(f"SteamGridDB answered {status}")
        return True

    def search(self, title: str) -> list:
        """SteamGridDB's matches for a name. Its search doesn't find "and" written for "&" (the owner's "Mario and Luigi
        Brothership", 2026-11-28): with no good match, the "&" form is asked once more and its hits come first."""
        found = self.api("search/autocomplete/" + urllib.parse.quote(title)).get("data") or []
        amp = re.sub(r"\s+and\s+", " & ", title, flags=re.I)
        if amp != title and not (found and good_match(*pick(found, title), title)):
            found = (self.api("search/autocomplete/" + urllib.parse.quote(amp)).get("data") or []) + found
        return found

    def covers(self, game_id: int) -> list:
        """Static portrait covers, top-rated first, minus NSFW / joke / Valve-branded ones."""
        data = self.api(f"grids/game/{game_id}?dimensions={DIMENSIONS}&types=static").get("data") or []
        return [g for g in data
                if not g.get("nsfw") and not g.get("humor")
                and g.get("mime") in ("image/png", "image/jpeg")
                and g.get("id") not in SKIP_GRIDS and g.get("url")]

    def grids(self, game_id: int, dimensions: str, limit: int = 4) -> list:
        """Static grids of these sizes ("920x430,460x215"), top-rated first, with the same rules as covers()."""
        data = self.api(f"grids/game/{game_id}?dimensions={dimensions}&types=static").get("data") or []
        return [g for g in data
                if not g.get("nsfw") and not g.get("humor")
                and g.get("mime") in ("image/png", "image/jpeg")
                and g.get("id") not in SKIP_GRIDS and g.get("url")][:limit]

    def thumb(self, grid: dict) -> bytes:
        """The small preview SteamGridDB keeps beside a grid (its "thumb"), cached; the full picture when there is none."""
        url = grid.get("thumb")
        if not url:
            return self.image(grid)
        f = self._cache_file("thumbs", f"{grid['id']}{Path(url.split('?')[0]).suffix.lower() or '.jpg'}")
        try:
            return f.read_bytes()
        except OSError:
            pass
        self._wait("img", IMAGE_GAP)
        self.requests += 1
        status, body = self.get(url, {"User-Agent": USER_AGENT})
        if status != 200 or not (body.startswith(b"\x89PNG") or body.startswith(b"\xff\xd8") or body[8:12] == b"WEBP"):
            raise SGDBError(f"preview {grid['id']} did not download ({status})")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f.suffix + ".part")
        tmp.write_bytes(body)
        from cartshelf import safe_fs
        safe_fs.replace(tmp, f)
        return body

    def image(self, grid: dict) -> bytes:
        ext = ".png" if grid.get("mime") == "image/png" else ".jpg"
        f = self._cache_file("covers", f"{grid['id']}{ext}")
        try:
            return f.read_bytes()
        except OSError:
            pass
        self._wait("img", IMAGE_GAP)
        self.requests += 1
        status, body = self.get(grid["url"], {"User-Agent": USER_AGENT})
        if status != 200 or not (body.startswith(b"\x89PNG") or body.startswith(b"\xff\xd8")):
            raise SGDBError(f"cover {grid['id']} did not download ({status})")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f.suffix + ".part")
        tmp.write_bytes(body)
        from cartshelf import safe_fs
        safe_fs.replace(tmp, f)   # retried: Windows may hold the file a moment
        return body

    # -- animated covers (owner, 2026-11-22: the fallback moving preview) --------------------------
    def animated(self, game_id: int) -> list:
        """Animated covers, portrait first (they fill the cart / Deck window best), then the rest;
        within each, SteamGridDB's own order (top-rated first). No NSFW / joke / Valve-branded."""
        data = self.api(f"grids/game/{game_id}?types=animated").get("data") or []
        ok = [g for g in data if not g.get("nsfw") and not g.get("humor") and g.get("id") not in SKIP_GRIDS
              and g.get("url")]
        return sorted(ok, key=lambda g: 0 if g.get("height", 0) > g.get("width", 0) else 1)

    def animation(self, grid: dict, full: bool) -> tuple:
        """(bytes, extension) of an animated cover: the ready .webm preview (small, ~1-2 MB), or the
        full animated file (WebP / APNG / GIF, often 10-20 MB) only when `full` (PC quality)."""
        url = grid["url"] if full or not grid.get("thumb") else grid["thumb"]
        ext = Path(url.split("?")[0]).suffix.lower() or ".bin"
        f = self._cache_file("animated", f"{grid['id']}-{'full' if full else 'preview'}{ext}")
        try:
            return f.read_bytes(), ext
        except OSError:
            pass
        self._wait("img", IMAGE_GAP)
        self.requests += 1
        status, body = self.get(url, {"User-Agent": USER_AGENT})
        if status != 200 or len(body) < 1024:
            raise SGDBError(f"animated cover {grid['id']} did not download ({status})")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f.suffix + ".part")
        tmp.write_bytes(body)
        from cartshelf import safe_fs
        safe_fs.replace(tmp, f)   # retried: Windows may hold the file a moment
        return body, ext
