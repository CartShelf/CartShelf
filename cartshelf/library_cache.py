"""Last time's library, saved, so start-up doesn't wait for the scan (owner, 2026-11-21: "start
from last time's library, rescan quietly in the background"). On the RG SP's exFAT card the scan
still took ~1 s (each folder listing is slow), all of it before the first frame.

<data_dir>/cache/library.json holds every game of the last scan. `load` gives the library back,
or None when the file is missing, unreadable, from another version or for other folders: then
the app scans as before. App starts a quiet scan right after and swaps the result in when
something changed (App._finish_quiet_scan).
"""
from __future__ import annotations

from . import record as _record
import json
import logging
import os
import threading
from pathlib import Path

from .library import Game, LinkGame
from .systems import EXTRA, PC_EMU_SYSTEMS, PC_SYSTEMS, SYSTEMS

log = logging.getLogger(__name__)

_SAVING = threading.Lock()   # (two passes that end together share one .tmp name)
VERSION = 1   # bump when Game's fields or their meaning change
FIELDS = [f.name for f in _record.fields(Game)]


def path_for(data_dir) -> Path:
    return Path(data_dir) / "cache" / "library.json"


def _game_dict(g: Game) -> dict:
    # a game drawn in another cart shape (shapes.py) may show another picture first: save its own order
    kind, label = g.__dict__.get("_label0", (g.label_kind, g.label))
    d = {"path": str(g.path), "title": g.__dict__.get("_title0", g.title), "label": str(label) if label else None,
         "key": g.key, "label_kind": kind,
         "choices": [[k, str(p)] for k, p in g.__dict__.get("_choices0", g.choices)], "year": g.year,
         "video": str(g.video) if g.video else None}
    if getattr(g, "sort_name", ""):   # gamelist.xml's <sortname> (2026-11-28): an extra key, so FIELDS and older files stay as they are
        d["sort_name"] = g.sort_name
    if isinstance(g, LinkGame):   # PC build: Steam / Epic / Minecraft (handheld files never have "uri")
        d["uri"] = g.uri
    return d


def save(path: Path, library: dict, roms_dir, labels_dir) -> None:
    data = {"version": VERSION, "fields": FIELDS, "roms_dir": str(roms_dir),
            "labels_dir": str(labels_dir),
            "systems": {sid: [_game_dict(g) for g in games] for sid, games in library.items()}}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, separators=(",", ":"))
        from . import safe_fs
        with _SAVING:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            safe_fs.replace(tmp, path)   # retried: Windows may hold the file a moment
    except OSError as exc:   # a full or damaged card: next start-up just scans
        log.warning("library cache not saved: %s", exc)


def load(path: Path, roms_dir, labels_dir) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("library cache unreadable, scanning instead: %s", exc)
        return None
    try:
        if (data.get("version") != VERSION or data.get("fields") != FIELDS
                or data.get("roms_dir") != str(roms_dir) or data.get("labels_dir") != str(labels_dir)):
            log.info("library cache is for another version or folder: scanning instead")
            return None
        # the PC build's store shelves and newer consoles too, so its quick start works (2026-11-22)
        systems = {s.id: s for s in (*SYSTEMS, *PC_SYSTEMS, *PC_EMU_SYSTEMS, *EXTRA.values())}
        library = {}
        for sid, games in data["systems"].items():
            system = systems.get(sid)
            if system is None:
                return None
            library[sid] = [_game(system, g) for g in games]
        return library
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        log.warning("library cache damaged, scanning instead: %s", exc)
        return None


def _game(system, g: dict) -> Game:
    args = (system, Path(g["path"]), g["title"], Path(g["label"]) if g["label"] else None, g["key"],
            g["label_kind"], tuple((k, Path(p)) for k, p in g["choices"]), g["year"],
            _video(g["video"]))
    game = LinkGame(*args, uri=g["uri"]) if "uri" in g else Game(*args)
    if g.get("sort_name"):
        game.sort_name = str(g["sort_name"])
    return game


def _video(v):
    if not v:
        return None
    if v.startswith("steam-trailer:"):   # PC build: a Steam trailer, streamed when resting (pc/steam_trailers.py)
        from .pc import steam_trailers
        return steam_trailers.source_for(v.split(":", 1)[1])
    return Path(v)


def signature(library: dict) -> dict:
    """What a quiet rescan compares: per game key, everything that shows on screen. A game's OWN title, label and
    choices, as _game_dict saves them: a game drawn in a picked cart shape (shapes.apply: _label0 / _choices0) or with
    a name of the user's (game_names: _title0) has other ones on screen, which a fresh scan never has (SP 4 2026-12-19:
    "background rescan: 7 games changed" at every start with nothing changed, and the whole swap each time)."""
    def own(g):
        kind, label = g.__dict__.get("_label0", (g.label_kind, g.label))
        return (str(g.path), g.__dict__.get("_title0", g.title), str(label), kind,
                tuple((k, str(p)) for k, p in g.__dict__.get("_choices0", g.choices)), g.year, str(g.video),
                getattr(g, "sort_name", "")) + ((g.uri,) if isinstance(g, LinkGame) else ())
    return {g.key: own(g) for games in library.values() for g in games}
