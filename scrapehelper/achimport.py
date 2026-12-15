"""The Helper's achievements import for one port (2026-12-01, owner): Steam's local files -> the port's
achievements.json on the card, plus a dated rarity snapshot and the pictures.

  list    names / descriptions / hidden from Steam's schema (steamstats.schema), with the card's picture files
  earned  the user's own Steam unlocks (steamstats.user_unlocks), added as "where": "steam" (add-only: an unlock made
          on the SP is never removed, the earliest time wins)
  pct     Steam's public global % (rarity.fetch) with today's date; if Steam can't be reached the old snapshot stays
Nothing is sent to Steam; nothing about the user leaves the PC (the rarity / picture requests carry only the game's
number). Never writes outside the port's folder.

A game Steam lists no achievements for but that keeps its own (Slay the Spire 2 in Early Access): the list comes from
the game's own files in its PC install (OWN_LISTS: names / descriptions from its text, pictures from its textures,
read with godotpck), so its "This game" page has names; its unlocks come from its own save on the SP.
"""
from __future__ import annotations

import logging
from pathlib import Path

from cartshelf import port_achievements as pa

from . import achicons, godotpck, rarity, steamstats

log = logging.getLogger(__name__)

# appid -> where the game's own list lives in its PC install (a Godot pack)
OWN_LISTS = {
    2868840: {"pck": "SlayTheSpire2.pck", "text": "localization/eng/achievements.json",
              "icon": "images/packed/achievements/unlocked/{lower}.png"},
}


def game_dir(steam_root, appid: int):
    """The game's install folder on this PC (Steam's own manifests), or None."""
    try:
        from cartshelf.pc import steam
        return next((Path(g["dir"]) for g in steam.installed(Path(steam_root)) if str(g["appid"]) == str(appid)), None)
    except Exception as exc:                  # an odd library: no own list
        log.info("game folder not found for app %s: %s", appid, type(exc).__name__)
        return None


def own_list(steam_root, appid: int, pictures: bool = True) -> list:
    """[{api, title, desc, hidden, picture (PNG / WebP bytes or None)}] from the game's own files, or [] (not
    installed on this PC, not a game in OWN_LISTS, or its files don't read)."""
    spec = OWN_LISTS.get(int(appid))
    where = game_dir(steam_root, appid) if spec else None
    if where is None:
        return []
    try:
        import json
        pack = godotpck.Pack(where / spec["pck"])
        raw = pack.read(spec["text"])
        text = json.loads(raw.decode("utf-8-sig")) if raw else {}
    except (OSError, ValueError) as exc:
        log.info("own list of app %s not read: %s", appid, type(exc).__name__)
        return []
    rows = []
    for key in sorted(k[:-len(".title")] for k in text if isinstance(k, str) and k.endswith(".title")):
        pic = None
        if pictures:
            try:
                pic = pack.texture(spec["icon"].format(lower=key.lower()))
            except OSError:
                pic = None
        rows.append({"api": key, "title": str(text.get(key + ".title") or key),
                     "desc": str(text.get(key + ".description") or ""), "hidden": False, "picture": pic})
    return rows


def _own_pictures(rows: list, folder: Path) -> dict:
    """The own list's pictures as the card's 64x64 JPEGs (achievements/<api>.jpg); {api: file name}."""
    out = {}
    for r in rows:
        if not r.get("picture"):
            continue
        name = r["api"].lower() + ".jpg"
        target = folder / name
        try:
            if not target.is_file():
                folder.mkdir(parents=True, exist_ok=True)
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(achicons._shrink(r["picture"]))
                from cartshelf import safe_fs
                safe_fs.replace(tmp, target)
            out[r["api"]] = name
        except Exception as exc:              # one picture never stops the rest
            log.info("own picture %s not made: %s", name, type(exc).__name__)
    return out


def import_game(folder, appid: int, steam_root, get=None, today: str | None = None, pictures: bool = True,
                rarity_on: bool = True) -> dict:
    """Updates <folder>/achievements.json. Returns what the row shows:
    {"total", "steam_earned", "sp_earned", "new", "pct_date", "rarity_ok", "pictures"}."""
    folder = Path(folder)
    path = folder / pa.FILE
    data = pa.load(path)
    sch = steamstats.schema(steam_root, appid)
    rows = sch["list"]
    files = {}
    own = [] if rows else own_list(steam_root, appid, pictures)
    if pictures and rows:
        files = achicons.fetch(appid, rows, folder / pa.ICONS, get=get)
    if own:                                   # the game's own list (no Steam achievements): its names, its pictures
        files = _own_pictures(own, folder / pa.ICONS) if pictures else {}
        pa.set_list(data, [{"api": r["api"], "title": r["title"], "desc": r["desc"], "hidden": False,
                            "icon": files.get(r["api"], "")} for r in own])
    if rows:
        pa.set_list(data, [{"api": r["api"], "title": r["title"], "desc": r["desc"], "hidden": r["hidden"],
                            "icon": files.get(r["api"], "")} for r in rows])
    data["steam_appid"] = int(appid)
    if sch["game"]:
        data["game"] = sch["game"]
    new = pa.add_earned(data, steamstats.user_unlocks(steam_root, appid, rows), "steam")
    ok = False
    if rarity_on and rows:
        try:
            pa.set_rarity(data, rarity.fetch(appid, get=get), today or rarity.today())
            ok = True
        except rarity.RarityError as exc:
            log.info("rarity kept from %s: %s", data.get("pct_date") or "never", exc)
    pa.save(path, data)
    earned = data["earned"].values()
    return {"total": len(data["list"]), "steam_earned": sum(1 for e in earned if e["where"] == "steam"),
            "sp_earned": sum(1 for e in earned if e["where"] == "sp"), "new": new,
            "pct_date": data.get("pct_date", ""), "rarity_ok": ok, "pictures": len(set(files.values()))}


def refresh_rarity(folder, appid: int, get=None, today: str | None = None) -> bool:
    """The row's "Refresh rarity" link: only the % snapshot is fetched again. False = Steam not reached (kept)."""
    path = Path(folder) / pa.FILE
    data = pa.load(path)
    try:
        pa.set_rarity(data, rarity.fetch(appid, get=get), today or rarity.today())
    except rarity.RarityError:
        return False
    pa.save(path, data)
    return True
