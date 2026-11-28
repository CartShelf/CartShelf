"""Animated SteamGridDB covers as the FALLBACK moving preview (owner, 2026-11-22).

Order of previews for a game: its trailer / video snap first (ScreenScraper for ROMs; Steam's
trailer streamed by CartShelf PC itself), then an animated cover from SteamGridDB, and the user's
own clip always wins over both. So CoversJob only fills games that have NO video yet, never
touches a clip it didn't make (clips.py), and a later ScreenScraper video replaces a cover it made
(jobs.RetroJob reads the same record).

Which file: the ready .webm preview for Small (about 1-2 MB), the full animated WebP / APNG only
for PC quality (often 10-20 MB: kept light on SteamGridDB). Converted by formatter.trim(cover=True):
from the start, no fades (covers are designed loops), silent, portrait kept.

Where: videos/<system>/<rom stem>.mp4 for ROM games and Ports; for the PC build's link shelves
(Epic, Minecraft, the user's own programs) videos/<system>/<id>.mp4, where <id> is the game key
after "<shelf>:" with characters Windows can't use made "_" (preview_rel). CartShelf PC reads
that path (PC session). Steam is left out: its trailer is streamed by CartShelf PC.
Record: videos/_animated.json {"<rel>": {"grid", "game", "author", "source"}}.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from cartshelf.library import rom_stem
from cartshelf.scraper import Progress

from . import formatter, names, problems, sgdb, store
from .clips import Clips
from .jobs import NOT_GAMES, QUERY, _Job, search_name

ANIMATED = "_animated.json"
LINK_SHELVES = ("epic", "minecraft", "riot")          # + the user's own shelves (pc/custom.py ids)
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def is_link(game) -> bool:
    return bool(getattr(game, "uri", ""))


def preview_rel(game) -> str:
    """videos/<this> for a game's preview (see the module docstring)."""
    sid = game.system.id
    if is_link(game):
        ident = game.key.split(":", 1)[1] if ":" in game.key else game.title
        return f"{sid}/{_BAD.sub('_', ident).strip(' .') or 'game'}.mp4"
    return f"{sid}/{rom_stem(game.path)}.mp4"


def load_record(vdir: Path) -> dict:
    try:
        raw = json.loads((vdir / ANIMATED).read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def save_record(vdir: Path, record: dict) -> None:
    vdir.mkdir(parents=True, exist_ok=True)
    tmp = vdir / (ANIMATED + ".part")
    tmp.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    from cartshelf import safe_fs
    safe_fs.replace(tmp, vdir / ANIMATED)   # retried: Windows may hold the file a moment


def link_games(card) -> list:
    """The PC build's Epic / Minecraft / own-program games (read-only, from the launchers' own
    files, as CartShelf PC does). Steam is left out (trailers are streamed). Nothing on a card."""
    if getattr(card, "kind", "card") != "pc":
        return []
    out = []
    try:
        from cartshelf.pc import custom, epic, minecraft, riot
        for finder in (epic.games, minecraft.games, riot.games, lambda: custom.games(card.data)):
            try:
                for games in finder().values():
                    out += games
            except Exception:       # an odd launcher install: skip that shelf, keep the rest
                continue
    except ImportError:
        return []
    return out


def steam_games(card) -> list:
    """Steam's installed games (PC place only), for the shape-art step and the "not in use" check ONLY:
    nothing else of the helper's touches Steam (its trailers are streamed; no cover or video job)."""
    if getattr(card, "kind", "card") != "pc":
        return []
    try:
        from cartshelf.pc import steam
        return list(steam.games().get("steam", []))
    except Exception:           # no Steam or an odd install: no Steam row
        return []


def games_for(card, sids: list, with_steam: bool = False) -> list:
    """The games on the shelves `sids` (ROM shelves scanned, PC store shelves from the launchers).
    Steam's games only with `with_steam` (the shape-art step and the tidy check)."""
    from cartshelf.library import scan_system
    from .cards import systems_for
    out = []
    for system in systems_for(card):
        if system.id in sids:
            out += names.apply(card, scan_system(system, card.roms, card.data / "labels"))   # the user's own names
    out += [g for g in link_games(card) if g.system.id in sids]
    if with_steam and "steam" in sids:
        out += steam_games(card)
    return out


class CoversJob(_Job):
    def __init__(self, card, client: sgdb.Client, games: list, settings=None, ffmpeg=None,
                 replace: bool = False, queries: dict | None = None, gate=None):
        super().__init__()
        self.card = card
        self.client = client
        self.games = [g for g in games if not (g.system.id == "ports" and NOT_GAMES.match(g.path.name))]
        self.settings = settings or formatter.VideoSettings()
        self.ffmpeg = ffmpeg if ffmpeg is not None else formatter.find_ffmpeg()
        self.replace = replace
        self.queries = dict(queries or {})
        self.gate = gate or (lambda: None)
        if gate is not None:
            _get = client.get
            client.get = lambda url, headers: (gate(), _get(url, headers))[1]

    def run(self):
        p = self.progress = Progress(total=len(self.games))
        vdir = self.card.data / "videos"
        record = load_record(vdir)
        own = Clips(vdir)
        if not self.ffmpeg:
            p.message, p.finished = "Animated covers need ffmpeg (part of the helper's install)", True
            return
        try:
            for game in self.games:
                if self.cancelled:
                    p.message = "Stopped"
                    break
                p.current = game.title
                rel = preview_rel(game)
                target = vdir / rel
                ours = rel in record
                has_video = bool(getattr(game, "video", None)) or target.is_file()
                if own.own(rel) or (has_video and not (ours and self.replace)):
                    p.skipped += 1       # a trailer / snap / the user's own clip, or a cover already made
                    p.done += 1
                    continue
                try:
                    self._one(game, rel, target, record, own)
                except sgdb.BadKey:
                    raise
                except (sgdb.SGDBError, OSError) as exc:
                    p.errors += 1
                    self.say(f"{game.title}: {exc}")
                    self.failed(game.title, exc)
                p.done += 1
        except sgdb.BadKey as exc:
            p.message = str(exc)
            self.stopped(exc)
        finally:
            own.save()
        if record:
            save_record(vdir, record)
        if not p.message:
            p.message = f"Animated covers: {p.found} new, {p.missing} games have none"
        p.current = ""
        p.finished = True

    def _one(self, game, rel, target, record, own):
        p = self.progress
        key = rom_stem(game.path) if not is_link(game) else game.title
        forced = self.queries.get(key) or QUERY.get(key)
        query = forced or search_name(key, game.title)
        found = self.client.search(query)
        if not found:
            p.missing += 1
            return
        best, sim = sgdb.pick(found, query)
        if not forced and not sgdb.good_match(best, sim, query):
            p.missing += 1
            return
        grids = self.client.animated(best["id"])
        if game.system.id == "ports" or is_link(game):
            # the tall Deck-style cart window: a wide cover would be cropped to its middle
            grids = [g for g in grids if g.get("height", 0) > g.get("width", 0)]
        if not grids:
            p.missing += 1
            return
        grid = grids[0]
        data, ext = self.client.animation(grid, full=self.settings.profile is formatter.PC)
        raw = store.cache_dir() / "trim" / f"cover-{grid['id']}{ext}"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(data)
        kept = None
        try:
            kept = own.keep_copy(target, game.system.id) if own.unclear(rel) else None
            why = formatter.trim(self.ffmpeg, raw, target, self.settings, cover=True)
        finally:
            raw.unlink(missing_ok=True)
        if why:
            if kept:
                kept.unlink(missing_ok=True)
            p.errors += 1
            self.say(f"{game.title}: animated cover not converted ({why})")
            self.failed(game.title, problems.convert_reason(why))
            return
        author = (grid.get("author") or {}).get("name", "")
        record[rel] = {"grid": grid["id"], "game": best.get("name", ""), "author": author,
                       "source": f"https://www.steamgriddb.com/grid/{grid['id']}"}
        own.add(rel)
        p.found += 1
        self.say(f"{game.title}: animated cover by {author or 'unknown'}")
