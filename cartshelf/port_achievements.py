"""Achievements for ports (2026-12-01, owner): the per-port file, its merge rules, rarity bands. No UI, no network.

Steam can't be told about anything: only the Steam client unlocks. So each port keeps its own list on the card,
`roms/ports/<port>/achievements.json`, filled by two writers:
  - the port itself on the SP ("where": "sp"), e.g. Buckshot's port_ach.gd add-on;
  - CartShelf Helper on the PC ("where": "steam"): the user's own Steam unlocks, the list (names, descriptions, icon
    files) from Steam's local schema, and a rarity snapshot (Steam's public global %, with the date it was taken).
CartShelf only reads it. Ports that keep their own list in their save (Slay the Spire 2: progress.save) are read
where they are (READERS); ports we didn't make are never changed (owner, 2026-12-01: "Read only").

The file (version 1; unknown keys are kept, so newer writers don't lose data to older ones):
  {"version": 1, "game": "Buckshot Roulette", "steam_appid": 2835570,
   "list": [{"api": "ach1", "title": "70K", "desc": "Beat the game.", "hidden": false, "icon": "b6336f0050b5.jpg"}],
   "earned": {"ach1": {"t": 1700000000, "where": "steam"}, "ach13": {"t": 1700100000, "where": "sp"}},
   "pct": {"ach1": 62.4}, "pct_date": "2026-12-01"}
Rules: "earned" only grows (an import never removes an SP unlock and the other way round); the earliest time wins,
with its "where"; "list" and "pct" are replaced whole by a newer import. Written as a temporary file, then renamed,
so a power cut never leaves half a file. Never any account data in it.

Rarity bands (owner 2026-12-01: "5% and below is like super hard ... 75% ... easier"): RA's 7 band colours, by the
share of Steam players who have it, in halving steps (Steam counts every owner, so even "beat the game" is ~60%).
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)

FILE = "achievements.json"
ICONS = "achievements"            # roms/ports/<port>/achievements/<icon file>: 64x64 JPEG, the earned picture only
VERSION = 1
WHERE = ("steam", "sp")

# (lowest %, word, colour): RA's band colours (ra_look.BANDS), rarest = the last
RARITY = ((50.0, "Common", (0x4E, 0x96, 0xF5)), (25.0, "Uncommon", (0x40, 0xC8, 0xEC)),
          (15.0, "Rare", (0xE8, 0xDE, 0x48)), (10.0, "Rare", (0xF6, 0xB2, 0x28)),
          (5.0, "Very rare", (0xF7, 0x80, 0x2C)), (2.0, "Super rare", (0xF0, 0x48, 0x40)),
          (0.0, "Super rare", (0xE8, 0x4A, 0xB2)))
UNKNOWN = (176, 182, 196)          # no % known (never imported): soft silver, 8.5:1 on ra_look's dark plate

# The ports CartShelf knows how to read, by launcher script name (the Ports shelf's game). "kind": "file" = the
# port writes achievements.json; "sts2" = the game's own progress.save; the rest = a reader in port_readers.READERS
# (the game's own list, read after it ends; the port is never changed). Any other port still gets a file from the
# Helper's Steam import (display only).
PORTS = {
    "Buckshot Roulette.sh": {"folder": "buckshot", "steam_appid": 2835570, "kind": "file"},
    "Slay the Spire 2.sh": {"folder": "sts2", "steam_appid": 2868840, "kind": "sts2"},
    "Dicey Dungeons.sh": {"folder": "diceydungeons", "steam_appid": 861540, "kind": "dicey"},
    "StardewValley.sh": {"folder": "stardewvalley", "steam_appid": 413150, "kind": "stardew"},
    "Balatro.sh": {"folder": "balatro", "steam_appid": 2379780, "kind": "balatro"},
    "FTL.sh": {"folder": "ftl", "steam_appid": 212680, "kind": "ftl"},
    "Binding Of Isaac Rebirth.sh": {"folder": "tboirebirth", "steam_appid": 250900, "kind": "isaac"},
    "Sonic Mania.sh": {"folder": "sonicmania", "steam_appid": 584400, "kind": "sonic"},
}
STS2_STUB_ID = "76561197960287930"   # the port's Steam stand-in's fixed placeholder account (not a real person)


def rarity(pct) -> tuple:
    """(word, colour) for a global unlock %, or ("", UNKNOWN) when it isn't known."""
    try:
        p = float(pct)
    except (TypeError, ValueError):
        return "", UNKNOWN
    if p != p or p < 0:                # NaN / nonsense
        return "", UNKNOWN
    for low, word, colour in RARITY:
        if p >= low:
            return word, colour
    return RARITY[-1][1], RARITY[-1][2]


def empty(game: str = "", appid=None) -> dict:
    return {"version": VERSION, "game": game, "steam_appid": appid, "list": [], "earned": {}, "pct": {},
            "pct_date": ""}


def _clean(data) -> dict:
    """A loaded file made safe to use: right types everywhere, unknown keys kept."""
    out = empty()
    if isinstance(data, dict):
        out.update(data)
    if not isinstance(out.get("list"), list):
        out["list"] = []
    out["list"] = [a for a in out["list"] if isinstance(a, dict) and isinstance(a.get("api"), str) and a["api"]]
    earned = out.get("earned") if isinstance(out.get("earned"), dict) else {}
    good = {}
    for api, e in earned.items():
        if isinstance(api, str) and isinstance(e, dict):
            try:
                t = int(e.get("t") or 0)
            except (TypeError, ValueError):
                t = 0
            good[api] = {"t": max(0, t), "where": e.get("where") if e.get("where") in WHERE else "sp"}
    out["earned"] = good
    pct = out.get("pct") if isinstance(out.get("pct"), dict) else {}
    out["pct"] = {k: float(v) for k, v in pct.items() if isinstance(k, str) and isinstance(v, (int, float))}
    if not isinstance(out.get("pct_date"), str):
        out["pct_date"] = ""
    return out


def load(path) -> dict:
    """The port's file, or an empty one (missing, unreadable or damaged: never an error on the shelf)."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return _clean(json.load(f))
    except FileNotFoundError:
        return empty()
    except (OSError, ValueError) as exc:
        log.info("achievements file not read (%s): %s", Path(path).name, type(exc).__name__)
        return empty()


def save(path, data) -> None:
    """Writes the file whole: a temporary file in the same folder, then a rename (atomic on the same drive)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".achievements-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(_clean(data), f, ensure_ascii=False, indent=1, sort_keys=True)
        safe_fs.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def add_earned(data: dict, found: dict, where: str) -> int:
    """Adds unlocks {api: unix time} found by one writer. Add-only; the earliest time wins (with its "where").
    Returns how many were new."""
    if where not in WHERE:
        raise ValueError(where)
    earned = data.setdefault("earned", {})
    new = 0
    for api, t in found.items():
        if not isinstance(api, str) or not api:
            continue
        try:
            t = max(0, int(t or 0))
        except (TypeError, ValueError):
            t = 0
        old = earned.get(api)
        if old is None:
            earned[api] = {"t": t, "where": where}
            new += 1
        elif t and (not old.get("t") or t < old["t"]):
            earned[api] = {"t": t, "where": where}
    return new


def set_list(data: dict, rows: list) -> None:
    """Replaces the list (names / descriptions / icons) with a newer import; earned unlocks are untouched."""
    data["list"] = [dict(r) for r in rows if isinstance(r, dict) and r.get("api")]


def set_rarity(data: dict, pct: dict, date: str) -> None:
    """Replaces the rarity snapshot and its date ("YYYY-MM-DD"): a % can change over time, so it is always dated."""
    data["pct"] = {k: float(v) for k, v in pct.items() if isinstance(v, (int, float))}
    data["pct_date"] = date


def canon(api: str) -> str:
    """An id as a match key: case, "_", "-" and spaces ignored ("ALL_CARDS_UPGRADED" = "AllCardsUpgraded" =
    "all_cards_upgraded"): a game's own save may spell its ids another way than its text files (StS2)."""
    return "".join(ch for ch in str(api).casefold() if ch.isalnum())


def rows(data: dict) -> list:
    """The page's rows in the game's order: {api, title, description, hidden, icon, t, where, pct}. Unlocks that
    aren't in the list (an SP unlock before any import) come last, named by their id. Unlocks match the list by
    canon() (the earliest time when two spellings were both recorded)."""
    earned, pct = data.get("earned", {}), data.get("pct", {})
    by_canon: dict = {}
    for k, e in earned.items():
        c = canon(k)
        if c not in by_canon or (e.get("t") and (not by_canon[c][1].get("t") or e["t"] < by_canon[c][1]["t"])):
            by_canon[c] = (k, e)
    out, seen = [], set()
    for a in data.get("list", []):
        api = a["api"]
        hit = by_canon.get(canon(api))
        if hit:
            seen.add(hit[0])
        e = hit[1] if hit else {}
        out.append({"api": api, "title": a.get("title") or api, "description": a.get("desc") or "",
                    "hidden": bool(a.get("hidden")), "icon": a.get("icon") or "", "t": e.get("t") if e else None,
                    "where": e.get("where", "") if e else "", "pct": pct.get(api)})
    for api in sorted(k for c, (k, _e) in by_canon.items() if k not in seen):
        e = earned[api]
        out.append({"api": api, "title": api, "description": "", "hidden": False, "icon": "", "t": e["t"],
                    "where": e["where"], "pct": pct.get(api)})
    return out


def counts(data: dict) -> tuple:
    """(earned, total) for the This game row; total counts the list, or the unlocks when there's no list yet."""
    r = rows(data)
    return sum(1 for a in r if a["t"] is not None), len(r)


# -- ports that keep their own list -----------------------------------------------------------------------------

def sts2_unlocked(conf_dir) -> dict:
    """Slay the Spire 2 keeps its own achievements in profileN/saves/progress.save ("unlocked_achievements"), so the
    port needs nothing added. Union over the profiles: {id: unix time or 0}. The entry shape isn't seen yet (every
    list so far was empty), so a plain id string and a dict with "achievement" / "id" (+ a time) are both read."""
    base = Path(conf_dir) / "SlayTheSpire2" / "steam" / STS2_STUB_ID
    found: dict = {}
    for save in sorted(base.glob("profile*/saves/progress.save")):
        try:
            data = json.loads(save.read_text(encoding="utf-8-sig", errors="replace"))
        except (OSError, ValueError):
            continue
        items = data.get("unlocked_achievements") if isinstance(data, dict) else None
        for it in items if isinstance(items, list) else ():
            if isinstance(it, str):
                aid, t = it, 0
            elif isinstance(it, dict):
                aid = it.get("achievement") or it.get("id")
                t = next((it[k] for k in ("unlock_time", "time", "timestamp", "unlocked_at") if isinstance(it.get(k), int)), 0)
            else:
                continue
            if isinstance(aid, str) and aid:
                old = found.get(aid)
                if old is None or (t and (not old or t < old)):     # the earliest real time wins over "unknown" (0)
                    found[aid] = t
    return found


def port_dir(roms_dir, script: str):
    """roms/ports/<folder> for a known port, else None."""
    p = PORTS.get(script)
    return Path(roms_dir) / "ports" / p["folder"] if p else None


def load_port(roms_dir, script: str) -> dict | None:
    """Everything the SP page needs for one port: its file, plus what the game keeps itself. None = not a port
    CartShelf knows (the Helper's import makes a file for others; see the Helper)."""
    d = port_dir(roms_dir, script)
    if d is None:
        return None
    data = load(d / FILE)
    add_earned(data, game_unlocks(d, PORTS[script]["kind"]), "sp")
    return data


def game_unlocks(folder, kind: str) -> dict:
    """What the game itself has recorded ({} for kinds that keep nothing of their own)."""
    if kind == "sts2":
        return sts2_unlocked(Path(folder) / "conf")
    from . import port_readers
    reader = port_readers.READERS.get(kind)
    return reader(folder) if reader else {}


def record_after_play(roms_dir, script: str) -> int:
    """Call ONLY after the port's game has ended (no-overhead rule): the game's own new unlocks go into the port's
    file as "sp" so they stay even if the game's save is later replaced. Writes only when something is new.
    Returns how many were new."""
    d = port_dir(roms_dir, script)
    if d is None or PORTS[script]["kind"] == "file":
        return 0
    found = game_unlocks(d, PORTS[script]["kind"])
    if not found:
        return 0
    data = load(d / FILE)
    new = add_earned(data, found, "sp")
    if new:
        if not data.get("steam_appid"):
            data["steam_appid"] = PORTS[script]["steam_appid"]
        save(d / FILE, data)
    return new
