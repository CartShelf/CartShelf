"""SteamGridDB covers as box art for the games libretro can't help (owner, 2026-11-22): every Switch
game (libretro has no Switch set) and the GameCube / Wii / 3DS games libretro misses (3DS: PC only,
2026-11-22, system id "n3ds", drawn on the DS game card for now).

Runs AFTER the normal art job (so libretro / ScreenScraper / TheGamesDB come first), with the
user's OWN SteamGridDB key, matched by title with the same rules as the Ports carts (QUERY fixes,
the user's renames, the sequel-number rule, MIN_MATCH). Static portrait covers only, no NSFW /
joke / Valve-branded ones (sgdb.Client.covers).

Never overwrites art the user already has: a game with ANY label / cart photo / box art (the
helper's folders, Skraper's, gamelist.xml or ES-DE's) is skipped. "Replace" only swaps covers this
job downloaded itself (listed in boxart/_sgdb_credits.json). Saved as boxart/<system>/<stem>.png|jpg,
CartShelf's box-art slot, which it fits onto the disc / game card itself.
"""
from __future__ import annotations

import json
from pathlib import Path

from cartshelf import scraper
from cartshelf.library import rom_stem
from cartshelf.scraper import Progress

from . import sgdb
from .jobs import QUERY, _Job, search_name

SYSTEMS = ("switch", "gc", "wii", "n3ds")
CREDITS = "_sgdb_credits.json"
ART_KINDS = ("label", "cart", "art")


def has_art(game) -> bool:
    return any(kind in ART_KINDS for kind, _ in getattr(game, "choices", ()))


class BoxArtJob(_Job):
    def __init__(self, card, client: sgdb.Client, games: list, replace: bool = False,
                 queries: dict | None = None, gate=None):
        super().__init__()
        self.card = card
        self.client = client
        self.games = [g for g in games if g.system.id in SYSTEMS]
        self.replace = replace
        self.queries = dict(queries or {})
        if gate is not None:          # every request waits while the user is busy
            _get = client.get
            client.get = lambda url, headers: (gate(), _get(url, headers))[1]

    def _credits_file(self):
        return self.card.data / "boxart" / CREDITS

    def run(self):
        p = self.progress = Progress(total=len(self.games))
        try:
            credits = json.loads(self._credits_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            credits = {}
        try:
            for game in self.games:
                if self.cancelled:
                    p.message = "Stopped"
                    break
                p.current = game.title
                rel = f"{game.system.id}/{rom_stem(game.path)}"
                if has_art(game) and not (self.replace and rel in credits):
                    p.skipped += 1           # the user's own art (or another source's) stays
                    p.done += 1
                    continue
                try:
                    self._one(game, rel, credits)
                except sgdb.BadKey:
                    raise
                except (sgdb.SGDBError, scraper.ScrapeError, OSError) as exc:
                    p.errors += 1
                    self.say(f"{game.title}: {exc}")
                    self.failed(game.title, exc)
                p.done += 1
        except sgdb.BadKey as exc:
            p.message = str(exc)
            self.stopped(exc)
        if credits:
            f = self._credits_file()
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(CREDITS + ".part")
            tmp.write_text(json.dumps(credits, indent=1, ensure_ascii=False), encoding="utf-8")
            from cartshelf import safe_fs
            safe_fs.replace(tmp, f)   # retried: Windows may hold the file a moment
        if not p.message:
            p.message = f"SteamGridDB box art: {p.found} new, {p.missing} not found"
        p.current = ""
        p.finished = True

    def _one(self, game, rel, credits):
        p = self.progress
        stem = rom_stem(game.path)
        forced = self.queries.get(stem) or QUERY.get(stem)
        query = forced or search_name(stem, game.title)
        found = self.client.search(query)
        if not found:
            p.missing += 1
            return
        best, sim = sgdb.pick(found, query)
        if not forced and not sgdb.good_match(best, sim, query):
            p.missing += 1
            return
        covers = self.client.covers(best["id"])
        if not covers:
            p.missing += 1
            return
        grid = covers[0]
        scraper.save_label(self.card.data / "labels", game, self.client.image(grid), kind="art")
        author = (grid.get("author") or {}).get("name", "")
        credits[rel] = {"game": best.get("name", ""), "grid": grid["id"], "author": author,
                        "source": f"https://www.steamgriddb.com/grid/{grid['id']}"}
        p.found += 1
        self.say(f"{game.title}: box art by {author or 'unknown'}")


# -- the PC build's Epic shelf (owner, 2026-11-22: "just in case") ----------------------------------
# Epic's own art, when there is any, wins: a game whose LinkGame already carries a picture (choices)
# is skipped, and so is a cover file the user put there themselves (not in our credits).
LINK_ART = "covers"               # <data_dir>/covers/<system>/<id>.png|jpg: CartShelf PC reads it (PC session)
LINK_SYSTEMS = ("epic", "minecraft", "riot")   # owner, 2026-11-22: all covers on (the user's own picture still wins)


def epic_own_cover(card, game):
    """Epic's own cover as CartShelf PC caches it (PC session, 2026-11-22: <data_dir>/cache/epic_covers/
    <id>.jpg; cartshelf.pc.epic_covers.cover_path once that's committed), or None."""
    try:
        from cartshelf.pc import epic_covers
        f = Path(epic_covers.cover_path(card.data, game.key))
    except Exception:          # not there yet: the same path by hand
        f = card.data / "cache" / "epic_covers" / (link_art_rel(game).split("/", 1)[1] + ".jpg")
    return f if f.is_file() else None


def own_label(card, game):
    """A picture the user put in labels/<system>/<id>.png|jpg themselves, or None."""
    sid, name = link_art_rel(game).split("/", 1)
    return next((f for f in (card.data / "labels" / sid / (name + e) for e in (".png", ".jpg")) if f.is_file()), None)


def link_art_rel(game) -> str:
    """covers/<this> without the extension: the same <system>/<id> as the preview videos."""
    from .covers import preview_rel
    return preview_rel(game)[:-len(".mp4")]


class LinkArtJob(_Job):
    """SteamGridDB portrait covers for Epic games (the user's own key). dry_run: look up and list
    the matches only (search + grid lists, cached; no picture is downloaded or written)."""

    def __init__(self, card, client: sgdb.Client, games: list, replace: bool = False,
                 queries: dict | None = None, dry_run: bool = False, gate=None):
        super().__init__()
        self.card = card
        self.client = client
        self.games = [g for g in games if g.system.id in LINK_SYSTEMS]
        self.replace = replace
        self.queries = dict(queries or {})
        self.dry_run = dry_run
        self.results = []          # {"title", "search", "game", "grid", "status"} per game
        if gate is not None:
            _get = client.get
            client.get = lambda url, headers: (gate(), _get(url, headers))[1]

    def _dir(self, game):
        return self.card.data / LINK_ART / game.system.id

    def run(self):
        p = self.progress = Progress(total=len(self.games))
        credits_by_dir: dict = {}
        try:
            for game in self.games:
                if self.cancelled:
                    p.message = "Stopped"
                    break
                p.current = game.title
                folder = self._dir(game)
                credits = credits_by_dir.setdefault(folder, _load_json(folder / CREDITS))
                rel = link_art_rel(game)
                name = rel.split("/", 1)[1]
                existing = [f for f in (folder / (name + e) for e in (".png", ".jpg")) if f.is_file()]
                ours = name in credits
                row = {"title": game.title, "search": "", "game": "", "grid": None, "status": ""}
                self.results.append(row)
                epic_own = getattr(game, "choices", ()) or epic_own_cover(self.card, game)
                users = own_label(self.card, game)
                # owner's order (PC session): the user's own > Epic's own > SteamGridDB > printed label
                if users or epic_own or (existing and not (self.replace and ours)):
                    row["status"] = ("your own picture" if users or (existing and not ours) else
                                     "Epic's own art" if epic_own else "a SteamGridDB cover already")
                    p.skipped += 1
                    p.done += 1
                    continue
                try:
                    self._one(game, name, folder, credits, row)
                except sgdb.BadKey:
                    raise
                except (sgdb.SGDBError, OSError) as exc:
                    row["status"] = str(exc)
                    p.errors += 1
                    self.failed(game.title, exc)
                p.done += 1
        except sgdb.BadKey as exc:
            p.message = str(exc)
            self.stopped(exc)
        if not self.dry_run:
            for folder, credits in credits_by_dir.items():
                if credits:
                    _save_json(folder / CREDITS, credits)
        if not p.message:
            p.message = (f"Epic covers{' (dry run)' if self.dry_run else ''}: {p.found} "
                         f"{'would be added' if self.dry_run else 'new'}, {p.missing} not found")
        p.current = ""
        p.finished = True

    def _one(self, game, name, folder, credits, row):
        p = self.progress
        forced = self.queries.get(game.title)
        query = forced or search_name(game.title, game.title)
        row["search"] = query
        found = self.client.search(query)
        if not found:
            row["status"] = "not on SteamGridDB"
            p.missing += 1
            return
        best, sim = sgdb.pick(found, query)
        row["game"] = best.get("name", "")
        if not forced and not sgdb.good_match(best, sim, query):
            row["status"] = f"no sure match ({sim:.2f})"
            p.missing += 1
            return
        covers = self.client.covers(best["id"])
        if not covers:
            row["status"] = "no cover on SteamGridDB"
            p.missing += 1
            return
        grid = covers[0]
        row["grid"] = grid["id"]
        if self.dry_run:
            row["status"] = "would use this cover"
            p.found += 1
            return
        data = self.client.image(grid)
        ext = scraper.image_ext(data) or ".png"
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / (name + ".part" + ext)
        tmp.write_bytes(data)
        from cartshelf import safe_fs
        safe_fs.replace(tmp, folder / (name + ext))   # retried: Windows may hold the file a moment
        for other in (".png", ".jpg"):
            if other != ext:
                (folder / (name + other)).unlink(missing_ok=True)
        author = (grid.get("author") or {}).get("name", "")
        credits[name] = {"game": best.get("name", ""), "grid": grid["id"], "author": author,
                         "source": f"https://www.steamgriddb.com/grid/{grid['id']}"}
        row["status"] = "cover added"
        p.found += 1


def _load_json(path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_json(path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    from cartshelf import safe_fs
    safe_fs.replace(tmp, path)   # retried: Windows may hold the file a moment
