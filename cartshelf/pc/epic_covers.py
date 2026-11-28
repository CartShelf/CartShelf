"""Epic's own portrait covers for the Epic shelf (PC build; owner: on by default, 2026-11-22).

Where from: Epic's public store GraphQL, no log-in (checked read-only on real games, 2026-11-22):
    POST https://store.epicgames.com/graphql
    Catalog { catalogItem(namespace, id, locale) { keyImages { type url } } }
The portrait cover is keyImages type DieselGameBoxTall (else OfferImageTall, else Thumbnail), a picture on
cdn1 / cdn2.epicgames.com that the CDN resizes on request. Only the game's catalog namespace + item id are sent
(from installations.jsonl / the .item manifest, which epic.py already reads); nothing about the user. Undocumented:
it may change or stop. The covers are the publishers' art: shown on the
user's own PC, kept in CartShelf's own data folder, never shipped (the PC zip scan refuses .jpg anyway).

Files (agreed with the Scrape Helper session, 2026-11-22):
    <data_dir>/cache/epic_covers/<id>.jpg      Epic's own cover (this module), + missing.json (misses, MISS_DAYS)
    <data_dir>/covers/epic/<id>.png|jpg        the Scrape Helper's SteamGridDB fallback (user's own key)
    <data_dir>/labels/epic/<id>.png|jpg        a picture the user put there themselves
<id> = the key after "epic:" with <>:"/\\|?* and control characters as "_" (pc.video_path's rule).
Label order: the user's own picture > Epic's own > SteamGridDB > our printed label. Never writes Epic's files.

Downloads run on one background thread (Job), one game at a time, GAP s apart, each with a timeout and a size
cap; poll() tells the app once when new covers arrived (it then rescans quietly). "Download Epic covers"
(cfg.epic_covers, START > Games & Library) turns the downloads off; covers already saved still show.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .. import safe_fs

log = logging.getLogger(__name__)

GRAPHQL = "https://store.epicgames.com/graphql"
QUERY = ("query($ns:String!,$id:String!){Catalog{catalogItem(namespace:$ns,id:$id,locale:\"en-US\")"
         "{title keyImages{type url width height}}}}")
TALL = ("DieselGameBoxTall", "OfferImageTall", "Thumbnail")   # portrait covers, best first
IMAGE_HOSTS = ("cdn1.epicgames.com", "cdn2.epicgames.com")    # the only hosts a picture is fetched from
RESIZE = "h=900&w=675&resize=1"   # 3:4 at about the label's size on a 1440p screen; ~50-150 KB
MAX_BYTES = 3_000_000
TIMEOUT = 20
GAP = 1.0             # seconds between games
MISS_DAYS = 14        # a game Epic has no cover for is asked again after this
USER_AGENT = "CartShelf"
MISSING = "missing.json"
ENABLED = [False]     # configure() sets it from cfg.epic_covers

_LOCK = threading.Lock()
_JOB: list = [None]   # the running / last Job
_NEW: list = [False]  # covers arrived since the last poll()


class CoverError(Exception):
    """A network / server problem: try again another time (not recorded as a miss)."""


# -- names and places -----------------------------------------------------------------------------

def ident(key: str) -> str:
    from . import _BAD
    raw = key.split(":", 1)[1] if ":" in key else key
    return _BAD.sub("_", raw).strip(" .") or "game"


def folder(data_dir) -> Path:
    return Path(data_dir) / "cache" / "epic_covers"


def cover_path(data_dir, key: str) -> Path:
    """Epic's own cover for this game key, as saved here (whether or not it exists yet)."""
    return folder(data_dir) / f"{ident(key)}.jpg"


def _first(base: Path):
    return next((p for p in (base.with_suffix(".png"), base.with_suffix(".jpg")) if p.is_file()), None)


def own_label(data_dir, key: str):
    return _first(Path(data_dir) / "labels" / "epic" / ident(key))


def sgdb_cover(data_dir, key: str):
    return _first(Path(data_dir) / "covers" / "epic" / ident(key))


def pick(data_dir, key: str):
    """The picture this Epic game's cart shows: the user's own > Epic's own > SteamGridDB; None = printed label."""
    own = own_label(data_dir, key)
    if own is not None:
        return own
    epic = cover_path(data_dir, key)
    if epic.is_file():
        return epic
    return sgdb_cover(data_dir, key)


def ids_from_uri(uri: str):
    """(namespace, item id) from an Epic launch link, or None (old manifests without ids)."""
    try:
        ident_part = unquote(urlsplit(uri).path.lstrip("/"))
    except ValueError:
        return None
    parts = ident_part.split(":")
    return (parts[0], parts[1]) if len(parts) == 3 and parts[0] and parts[1] else None


def apply(data_dir, games) -> None:
    """Give each Epic game its picture (pick), shown like Steam's covers (kind "art": cropped to fill)."""
    for g in games:
        if g.label is not None:
            continue
        p = pick(data_dir, g.key)
        if p is not None:
            g.label, g.label_kind, g.choices = p, "art", (("art", p),)


# -- the network (injectable for tests) -------------------------------------------------------------

def _post(url: str, body: bytes, timeout: float) -> bytes:
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 - Epic's public store data
        return r.read(MAX_BYTES + 1)


def _get(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 - only IMAGE_HOSTS (checked first)
        return r.read(MAX_BYTES + 1)


def image_url(ns: str, item: str, post=_post):
    """The portrait cover's URL (resized), None when Epic has none; CoverError on a network problem."""
    body = json.dumps({"query": QUERY, "variables": {"ns": ns, "id": item}}).encode()
    try:
        data = json.loads(post(GRAPHQL, body, TIMEOUT))
    except (OSError, ValueError, urllib.error.URLError) as exc:
        raise CoverError(f"store lookup failed: {type(exc).__name__}") from exc
    try:
        images = data["data"]["Catalog"]["catalogItem"]["keyImages"] or []
    except (KeyError, TypeError):
        return None
    by_type = {i.get("type"): i.get("url") for i in images if isinstance(i, dict)}
    for kind in TALL:
        url = by_type.get(kind)
        if not url:
            continue
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in IMAGE_HOSTS:
            log.info("epic cover: skipped a picture on an unexpected host")
            continue
        return url + ("&" if parts.query else "?") + RESIZE
    return None


def fetch(ns: str, item: str, post=_post, get=_get):
    """The cover's bytes (a JPEG / PNG), None when Epic has none; CoverError on a network problem."""
    url = image_url(ns, item, post)
    if url is None:
        return None
    try:
        data = get(url, TIMEOUT)
    except (OSError, urllib.error.URLError) as exc:
        raise CoverError(f"cover download failed: {type(exc).__name__}") from exc
    if len(data) > MAX_BYTES or not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"):
        return None   # too big, or not a picture
    return data


# -- misses ---------------------------------------------------------------------------------------

def _load_missing(data_dir) -> dict:
    try:
        raw = json.loads((folder(data_dir) / MISSING).read_text(encoding="utf-8"))
        return {k: float(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save_missing(data_dir, missing: dict) -> None:
    f = folder(data_dir) / MISSING
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(missing, indent=1, sort_keys=True), encoding="utf-8")
    safe_fs.replace(tmp, f)


def wanted(data_dir, games, now: float | None = None) -> list:
    """[(key, namespace, item id)] still to fetch: ids known, no picture of the user's own, no Epic cover yet, no
    recent miss. A SteamGridDB cover doesn't stop it: Epic's own wins (manager / owner, 2026-11-22)."""
    now = time.time() if now is None else now
    missing = _load_missing(data_dir)
    out = []
    for g in games:
        ids = ids_from_uri(getattr(g, "uri", "") or "")
        if ids is None or own_label(data_dir, g.key) is not None or cover_path(data_dir, g.key).is_file():
            continue
        if now - missing.get(ident(g.key), 0) < MISS_DAYS * 86400:
            continue
        out.append((g.key, *ids))
    return out


# -- the background job ---------------------------------------------------------------------------

class Job(threading.Thread):
    def __init__(self, data_dir, todo: list, post=_post, get=_get, gap: float = GAP, sleep=time.sleep):
        super().__init__(name="epic-covers", daemon=True)
        self.data_dir, self.todo = Path(data_dir), list(todo)
        self.post, self.get, self.gap, self.sleep = post, get, gap, sleep
        self.saved = 0
        self.done = False

    def run(self) -> None:
        try:
            self._work()
        except Exception:   # noqa: BLE001 - a cover is never worth a crash
            log.exception("epic covers failed")
        finally:
            self.done = True
            if self.saved:
                with _LOCK:
                    _NEW[0] = True

    def _work(self) -> None:
        folder(self.data_dir).mkdir(parents=True, exist_ok=True)
        missing = _load_missing(self.data_dir)
        for n, (key, ns, item) in enumerate(self.todo):
            if not ENABLED[0]:
                break
            if n:
                self.sleep(self.gap)
            try:
                data = fetch(ns, item, self.post, self.get)
            except CoverError as exc:
                log.info("epic cover for %s: %s (stopping; next start tries again)", key, exc)
                break   # offline / server trouble: don't hammer it
            if data is None:
                missing[ident(key)] = time.time()
                continue
            dest = cover_path(self.data_dir, key)
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(data)
            safe_fs.replace(tmp, dest)
            missing.pop(ident(key), None)
            self.saved += 1
        _save_missing(self.data_dir, missing)
        log.info("epic covers: %d saved of %d looked up", self.saved, len(self.todo))


def configure(cfg) -> None:
    ENABLED[0] = bool(getattr(cfg, "epic_covers", False))


NET_ENV = "CARTSHELF_EPIC_COVERS_NET"   # "1" = downloads allowed: set by tools/pc_main.py (RetroShelf.exe) only,  # RENAME-STEP2
# so tests, previews and the self-test that build a PC App never touch the network (a dev run of main.py sets it by hand)


def start(data_dir, games, **kw):
    """Start downloading the covers these games still lack (one job at a time); the Job, or None."""
    if not ENABLED[0] or os.environ.get(NET_ENV) != "1":
        return None
    with _LOCK:
        running = _JOB[0]
        if running is not None and not running.done:
            return None
        todo = wanted(data_dir, games)
        if not todo:
            return None
        job = _JOB[0] = Job(data_dir, todo, **kw)
    job.start()
    return job


def poll() -> bool:
    """True once after a job saved new covers (the app then rescans quietly to show them)."""
    with _LOCK:
        new, _NEW[0] = _NEW[0], False
    return new


def with_covers(finder, data_dir):
    """A finder whose Epic games show their cover, and which starts fetching the missing ones."""
    def run():
        found = finder()
        games = found.get("epic", [])
        if games:
            apply(data_dir, games)
            start(data_dir, games)
        return found
    return run
