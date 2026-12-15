"""The user's own Steam achievements for ONE game, read from Steam's local files on this PC (2026-12-01, owner).

Read only. No Steam login, no password, no web sign-in, nothing written to Steam's folder. Steam keeps two binary
KeyValues files per game in <Steam>/appcache/stats/:
  UserGameStatsSchema_<appid>.bin           the game's list: per stat block, "bits" {bit: {name (API name),
                                            display {name, desc, hidden, icon, icon_gray}}}, and "gamename".
                                            No account data in it.
  UserGameStats_<account>_<appid>.bin       this account's progress: per block "data" (a bit field: which are
                                            earned) and "AchievementTimes" {bit: unix time}.
PRIVACY: only the file whose name ends in "_<that appid>.bin" is opened (a name match on the folder listing; other
games' files are never opened). The <account> part of the name is used to open the file and nothing else: it is
never returned, logged, shown or written. With several accounts on this PC, the newest file is used.
"""
from __future__ import annotations

import logging
import os
import re
import struct
from pathlib import Path

log = logging.getLogger(__name__)

STATS = ("appcache", "stats")


class KVError(ValueError):
    pass


# -- Valve binary KeyValues ---------------------------------------------------------------------------------------

def parse_kv(data: bytes, pos: int = 0, depth: int = 0) -> tuple:
    """(dict, end) from binary KeyValues: 0 = nested, 1 = string, 2 = int32, 3 = float32, 7 = uint64,
    10 = int64, 8 / 11 = end of this level. Anything else = KVError (never a guess)."""
    if depth > 32:
        raise KVError("nested too deep")
    out: dict = {}
    n = len(data)
    while pos < n:
        kind = data[pos]
        pos += 1
        if kind in (8, 11):
            return out, pos
        end = data.find(b"\0", pos)
        if end < 0:
            raise KVError("cut off name")
        key = data[pos:end].decode("utf-8", "replace")
        pos = end + 1
        if kind == 0:
            out[key], pos = parse_kv(data, pos, depth + 1)
        elif kind == 1:
            end = data.find(b"\0", pos)
            if end < 0:
                raise KVError("cut off text")
            out[key] = data[pos:end].decode("utf-8", "replace")
            pos = end + 1
        elif kind in (2, 3):
            if pos + 4 > n:
                raise KVError("cut off number")
            out[key] = struct.unpack_from("<i" if kind == 2 else "<f", data, pos)[0]
            pos += 4
        elif kind in (7, 10):
            if pos + 8 > n:
                raise KVError("cut off number")
            out[key] = struct.unpack_from("<Q" if kind == 7 else "<q", data, pos)[0]
            pos += 8
        else:
            raise KVError(f"unknown value type {kind}")
    if depth:
        raise KVError("cut off level")
    return out, pos


def _read_kv(path: Path) -> dict:
    with open(path, "rb") as f:
        data = f.read(8 * 1024 * 1024)          # schema files are a few KB to a few hundred KB
    return parse_kv(data)[0]


# -- the files ----------------------------------------------------------------------------------------------------

def stats_dir(steam_root) -> Path:
    return Path(steam_root).joinpath(*STATS)


def _appid(appid) -> str:
    s = str(appid).strip()
    if not s.isdigit():
        raise ValueError("a Steam app id is a number")
    return s


def _text(v, lang: str) -> str:
    """A display text: plain, or {"english": ..., "token": ..., <other languages>}."""
    if isinstance(v, dict):
        for k in (lang, "english"):
            if isinstance(v.get(k), str):
                return v[k]
        return ""
    return v if isinstance(v, str) else ""


def schema(steam_root, appid, lang: str = "english") -> dict:
    """{"game": name, "list": [{api, title, desc, hidden, icon, icon_gray, block, bit}]} in the game's order, or
    {"game": "", "list": []} when Steam has no schema file for it (never played on this PC / no achievements)."""
    aid = _appid(appid)
    path = stats_dir(steam_root) / f"UserGameStatsSchema_{aid}.bin"
    try:
        tree = _read_kv(path)
    except FileNotFoundError:
        return {"game": "", "list": []}
    except (OSError, KVError) as exc:
        log.info("Steam schema for app %s not read: %s", aid, exc)
        return {"game": "", "list": []}
    top = tree.get(aid) if isinstance(tree.get(aid), dict) else next(
        (v for v in tree.values() if isinstance(v, dict)), {})
    rows = []
    stats = top.get("stats") if isinstance(top.get("stats"), dict) else {}
    for block_key in sorted(stats, key=lambda k: (not k.isdigit(), int(k) if k.isdigit() else 0, k)):
        bits = stats[block_key].get("bits") if isinstance(stats[block_key], dict) else None
        if not isinstance(bits, dict):
            continue                              # a plain stat (e.g. StS2's one INT stat), not achievements
        for bit_key in sorted((b for b in bits if b.isdigit()), key=int):
            a = bits[bit_key]
            if not isinstance(a, dict) or not isinstance(a.get("name"), str):
                continue
            d = a.get("display") if isinstance(a.get("display"), dict) else {}
            icon = d.get("icon") if isinstance(d.get("icon"), str) else ""
            gray = d.get("icon_gray") if isinstance(d.get("icon_gray"), str) else ""
            rows.append({"api": a["name"], "title": _text(d.get("name"), lang) or a["name"],
                         "desc": _text(d.get("desc"), lang), "hidden": str(d.get("hidden", "0")) not in ("0", ""),
                         "icon": icon, "icon_gray": gray, "block": block_key, "bit": int(bit_key)})
    game = top.get("gamename") if isinstance(top.get("gamename"), str) else ""
    return {"game": game, "list": rows}


def _user_file(steam_root, aid: str):
    """The newest UserGameStats_*_<aid>.bin, by a name match on the listing (no other file is opened)."""
    pat = re.compile(r"UserGameStats_\d+_%s\.bin" % re.escape(aid))
    best, best_t = None, -1.0
    try:
        with os.scandir(stats_dir(steam_root)) as it:
            for e in it:
                if pat.fullmatch(e.name) and e.is_file():
                    t = e.stat().st_mtime
                    if t > best_t:
                        best, best_t = Path(e.path), t
    except OSError:
        return None
    return best


def user_unlocks(steam_root, appid, rows: list | None = None) -> dict:
    """{api: unix time} of the achievements this PC's Steam account has for the game ({} when none / no file).
    Times missing from Steam's file come back as 0. `rows` = schema(...)["list"] (read here when not given)."""
    aid = _appid(appid)
    if rows is None:
        rows = schema(steam_root, aid)["list"]
    path = _user_file(steam_root, aid)
    if path is None or not rows:
        return {}
    try:
        tree = _read_kv(path)
    except (OSError, KVError) as exc:
        log.info("Steam stats for app %s not read: %s", aid, type(exc).__name__)    # never the file name (account)
        return {}
    cache = tree.get("cache") if isinstance(tree.get("cache"), dict) else next(
        (v for v in tree.values() if isinstance(v, dict)), {})
    found = {}
    for a in rows:
        block = cache.get(a["block"])
        if not isinstance(block, dict):
            continue
        try:
            bits = int(block.get("data", 0)) & 0xFFFFFFFF
        except (TypeError, ValueError):
            continue
        if bits >> a["bit"] & 1:
            times = block.get("AchievementTimes") if isinstance(block.get("AchievementTimes"), dict) else {}
            t = times.get(str(a["bit"]), 0)
            found[a["api"]] = int(t) if isinstance(t, int) and t > 0 else 0
    log.info("Steam stats for app %s: %d of %d earned", aid, len(found), len(rows))
    return found


def game_names(steam_root) -> dict:
    """{appid: game name} for every game Steam keeps an achievement schema for on this PC (installed or not):
    used to match a port to its Steam game. Reads only the "gamename" text of the schema files (no account data)."""
    out = {}
    pat = re.compile(r"UserGameStatsSchema_(\d+)\.bin")
    try:
        entries = list(os.scandir(stats_dir(steam_root)))
    except OSError:
        return out
    for e in entries:
        m = pat.fullmatch(e.name)
        if not m:
            continue
        try:
            with open(e.path, "rb") as f:
                data = f.read(8 * 1024 * 1024)
        except OSError:
            continue
        i = data.rfind(b"\x01gamename\x00")
        if i < 0:
            continue
        start = i + len(b"\x01gamename\x00")
        end = data.find(b"\0", start)
        if end > start:
            out[m.group(1)] = data[start:end].decode("utf-8", "replace")
    return out
