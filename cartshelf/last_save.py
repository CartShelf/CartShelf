"""When a game was last saved, for its info card (owner, 2026-12-05): "2 days ago, slot 3" / "none yet".

Cheap on purpose: only stat calls on a fixed handful of names (no directory walks, no file reads), and only when the
info card opens (never during play).
  RetroArch games (Knulli): /userdata/saves/<system>/<rom stem> + .srm (the game's own save), .state / .state1-9
    (save-state slots; plain .state = slot 0) and .state.auto (the auto save) - the newest one wins.
  Our ports (port_achievements.PORTS): the game's own save files in its port folder (PORT_SAVES: a couple of small
    globs; settings files never count). Ports we don't know: nothing shown.
  A game started by a link (Steam / Epic ...) or a build where saves can't be found (the PC): nothing shown.
"""
from __future__ import annotations

import glob
import os
from pathlib import Path

from . import port_achievements as pa

SLOTS = 10
MIN_BYTES = 16                       # an empty / stub file is not a save
# PORTS kind -> globs inside the port's folder (the game's own save files; names with these words never count)
PORT_SAVES = {
    "sts2": ("conf/SlayTheSpire2/steam/*/profile*/saves/*.save",),
    "dicey": ("conf/local/Terry Cavanagh Games/diceydungeons/*.json",),
    "stardew": ("savedata/*/*",),
    "balatro": ("saves/love/Balatro/*/*.jkr",),
    "ftl": ("conf/FasterThanLight/*.sav",),
    "isaac": ("conf/binding of isaac rebirth/persistentgamedata*.dat", "conf/binding of isaac rebirth/gamestate*.dat"),
}
NOT_SAVES = ("setting", "language", "config", "option", "input", "achievement")


def _stat(path) -> float:
    try:
        st = os.stat(path)
    except OSError:
        return 0.0
    return st.st_mtime if st.st_size >= MIN_BYTES else 0.0


def retroarch(saves_dir, game) -> tuple | None:
    """(mtime, what) of the newest save of a RetroArch game, or None. what: "slot N" / "auto save" / "in-game save"."""
    base = Path(saves_dir) / game.system.id / Path(game.path).stem
    names = [(".srm", "in-game save"), (".state.auto", "auto save"), (".state", "slot 0")]
    names += [(f".state{n}", f"slot {n}") for n in range(1, SLOTS)]
    best = None
    for ext, what in names:
        t = _stat(str(base) + ext)
        if t and (best is None or t > best[0]):
            best = (t, what)
    return best


def port(roms_dir, script: str) -> tuple | None:
    """(mtime, "") of a known port's newest save, or None (unknown port, or no save yet)."""
    spec = pa.PORTS.get(script)
    globs = PORT_SAVES.get(spec["kind"]) if spec else None
    if not globs:
        return None
    folder = pa.port_dir(roms_dir, script)
    best = 0.0
    for g in globs:
        for f in glob.glob(str(folder / g)):
            if any(w in os.path.basename(f).lower() for w in NOT_SAVES):
                continue
            best = max(best, _stat(f))
    return (best, "") if best else None


def words(found, now: float | None = None) -> str:
    """"2 days ago, slot 3" / "yesterday (in-game save)" / "none yet"."""
    if not found:
        return "none yet"
    from .resume import age_words
    t, what = found
    ago = age_words(t, now)
    if not what:
        return ago
    return f"{ago}, {what}" if what.startswith("slot") else f"{ago} ({what})"


def for_game(cfg, game, now: float | None = None) -> str | None:
    """The card's words, or None when this game / build has no saves to look at (no row then)."""
    path = Path(str(getattr(game, "path", "") or ""))
    if getattr(game, "uri", None) or not path.name:
        return None
    from .profiles import PROFILES
    prof = PROFILES.get(getattr(cfg, "profile", None) or "")
    on_device = bool(prof is not None and prof.device)
    if game.system.id == "ports" or path.suffix.lower() == ".sh":
        spec = pa.PORTS.get(path.name)
        if not spec or spec["kind"] not in PORT_SAVES:
            return None
        return words(port(path.parent.parent, path.name), now)
    from .resume import saves_dir
    saves = saves_dir(cfg)
    if not on_device and not (Path(saves) / game.system.id).is_dir():
        return None                                  # the PC: its emulators keep saves where CartShelf can't know
    return words(retroarch(saves, game), now)
