"""The "Saves & achievements" tab's data, without any window (2026-12-01, owner: Helper mock-up 1 v2, option A).

One row per port on the SD card whose game is among this PC's Steam games (installed, or one Steam keeps an achievement
list for). Each row says what the page shows, and Copy / Undo do the work:
  Copy   (in a worker thread) the PC save onto the card, dated backup first (saves.py), if "Saves" is ticked and the
         game has a known save; Steam's achievements + a dated rarity snapshot + pictures (achimport.py), if
         "Achievements" is ticked. The old achievements file is kept in memory for Undo.
  Undo   puts the card's save back from the backup and the achievements file back as it was.
Read only on the PC side (Steam's files, the game's save); writes only in the port's folder on the card.
"""
from __future__ import annotations

import datetime
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from cartshelf import port_achievements as pa

from . import achimport, portmatch, rarity, saves, steamstats

log = logging.getLogger(__name__)


@dataclass
class Row:
    script: str
    folder: Path
    title: str
    appid: int | None
    how: str                        # portmatch: saved / known / store / name / likely
    candidates: list = field(default_factory=list)      # "likely": [(appid, name)] for the inline pick
    can_save: bool = False          # the Helper knows this game's save folders
    pc_save: float = 0.0
    card_save: float = 0.0
    card_newer: bool = False
    total: int = 0                  # Steam's achievement count (0 = none on Steam)
    steam_earned: int = 0           # this PC's Steam account, for this game
    sp_earned: int = 0
    pct_date: str = ""
    rarity_old: bool = False
    own_list: bool = False          # the list is the game's own (no Steam achievements): achimport.OWN_LISTS


def steam_games(steam_root) -> dict:
    """{appid (str): name} of this PC's Steam games: installed ones and every game Steam keeps an achievement list for."""
    names = dict(steamstats.game_names(steam_root))
    try:
        from cartshelf.pc import steam
        for g in steam.installed(Path(steam_root)):
            names.setdefault(str(g["appid"]), g["name"])
    except Exception as exc:                       # never let one odd library stop the page
        log.info("installed Steam games not read: %s", type(exc).__name__)
    return names


def _fill(row: Row, card_root, steam_root, appdata, now: datetime.date | None) -> Row:
    aid = row.appid
    row.can_save = aid in saves.SAVES
    if row.can_save:
        st = saves.state(aid, card_root, appdata)
        row.pc_save, row.card_save, row.card_newer = st["pc"], st["card"], st["card_newer"]
    sch = steamstats.schema(steam_root, aid)
    row.total = len(sch["list"])
    if not row.total and aid in achimport.OWN_LISTS:
        row.total = len(achimport.own_list(steam_root, aid, pictures=False))
        row.own_list = row.total > 0
    row.steam_earned = len(steamstats.user_unlocks(steam_root, aid, sch["list"])) if row.total else 0
    data = pa.load(row.folder / pa.FILE)
    kind = pa.PORTS.get(row.script, {}).get("kind", "")
    if kind:
        pa.add_earned(data, pa.game_unlocks(row.folder, kind), "sp")          # reading only; nothing is written
    row.sp_earned = sum(1 for e in data["earned"].values() if e["where"] == "sp")
    row.pct_date = data.get("pct_date", "")
    row.rarity_old = bool(row.pct_date) and rarity.is_old(row.pct_date, now)
    return row


def collect(card_root, steam_root, appdata=None, now: datetime.date | None = None) -> list:
    """The page's rows, by title. Ports whose game isn't among this PC's Steam games aren't listed."""
    games = steam_games(steam_root)
    rows = []
    for p in portmatch.list_ports(card_root):
        aid, how, cands = portmatch.match(p["folder"], p["script"], games)
        if aid is not None and str(aid) not in games:
            continue
        if aid is None and not cands:
            continue
        row = Row(p["script"], p["folder"], games.get(str(aid), p["title"]) if aid else p["title"], aid, how,
                  [(c, games.get(str(c), str(c))) for c in cands])
        rows.append(_fill(row, card_root, steam_root, appdata, now) if aid else row)
    return sorted(rows, key=lambda r: r.title.casefold())


def pick(row: Row, appid: int, card_root, steam_root, appdata=None) -> Row:
    """The inline pick for a "likely" row: saved in the port's file, so the next look finds it."""
    path = row.folder / pa.FILE
    data = pa.load(path)
    data["steam_appid"] = int(appid)
    pa.save(path, data)
    row.appid, row.how, row.candidates = int(appid), "saved", []
    return _fill(row, card_root, steam_root, appdata, None)


def copy(row: Row, card_root, steam_root, do_saves: bool, do_achievements: bool, get=None, appdata=None,
         now: datetime.datetime | None = None) -> dict:
    """The row's Copy button (run it in a worker thread: rarity and pictures go online). Returns what Undo needs and
    what the row says: {"backup", "old_file", "had_file", "import", "saved", "when"}."""
    if row.appid is None:
        raise ValueError("pick the game first")
    out = {"backup": None, "old_file": None, "had_file": False, "import": None, "saved": False,
           "when": (now or datetime.datetime.now()).strftime("%H:%M")}
    if do_saves and row.can_save and row.pc_save:
        out["backup"] = saves.copy(row.appid, card_root, appdata, now=now)
        out["saved"] = True
    if do_achievements and row.total:
        path = row.folder / pa.FILE
        out["had_file"] = path.is_file()
        out["old_file"] = path.read_bytes() if out["had_file"] else None
        out["import"] = achimport.import_game(row.folder, row.appid, steam_root, get=get,
                                              today=(now.date().isoformat() if now else None))
    return out


def undo(row: Row, card_root, result: dict) -> None:
    """Puts back what Copy changed: the card's save (from its dated backup) and the achievements file."""
    if result.get("backup"):
        saves.undo(row.appid, card_root, result["backup"])
    if result.get("import") is not None:
        path = row.folder / pa.FILE
        if result.get("had_file") and result.get("old_file") is not None:
            tmp = path.with_suffix(".undo.tmp")
            tmp.write_bytes(result["old_file"])
            from cartshelf import safe_fs
            safe_fs.replace(tmp, path)
        elif path.exists():
            os.unlink(path)


def save_words(row: Row) -> tuple:
    """(first line, amber?) for the row's save line, in the mock-up's words."""
    if not row.can_save:
        return "Saves: not supported for this game yet", False
    if not row.pc_save:
        return "PC save: none on this PC", False
    pc = _day(row.pc_save)
    if not row.card_save:
        return f"PC save: {pc}   ·   none on the SP yet", False
    if row.card_newer:
        return f"PC save: {pc}   ·   SP save is newer ({_day(row.card_save)}): copying replaces it", True
    return f"PC save: {pc}   ·   SP save: {_day(row.card_save)}", False


def achievement_words(row: Row) -> str:
    if row.appid is None:
        return "Which game is this? Pick it below."
    if row.own_list:
        return f"Achievements: {row.total} in the game's own list (none on Steam yet)   ·   {row.sp_earned} on this SP"
    if not row.total:
        if pa.PORTS.get(row.script, {}).get("kind") == "sts2":
            return "Achievements: the game keeps its own list in the save (none on Steam yet)"
        return "Achievements: none on Steam for this game"
    words = f"Achievements: {row.steam_earned} of {row.total} earned on Steam   ·   {row.sp_earned} on this SP"
    if row.pct_date:
        words += f"   ·   Rarity from {_date(row.pct_date)}"
    return words


def _day(t: float) -> str:
    d = datetime.datetime.fromtimestamp(t)
    today = datetime.date.today()
    if d.date() == today:
        return f"today {d:%H:%M}"
    return f"{d.day} {d:%b}" if d.year == today.year else f"{d.day} {d:%b %Y}"


def _date(iso: str) -> str:
    try:
        d = datetime.date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.day} {d:%b %Y}"
