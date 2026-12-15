"""Read a port's OWN achievement list from the game's save files (2026-12-01, owner: "Own-list games").

The port is never changed: these readers only open the game's own files inside its port folder, after a game ends
(the no-overhead rule: nothing runs or watches during play). Each returns {Steam API name: unix time}; the time is the
save file's change time (none of these games store when an achievement was earned). Results are kept per file size +
change time, so an unchanged save is never parsed twice.

  dicey     Dicey Dungeons   conf/local/Terry Cavanagh Games/diceydungeons/achievements.xml  <achievement id achieved>;
                             the ids are Steam's API names (the game's data/text/achievements.xml and Steam's schema
                             agree, checked 2026-12-01: "challenges", "episode6" ...)
  stardew   Stardew Valley   savedata/<farm>/SaveGameInfo (the farmer): <achievements><int>N</int>...; Steam's names
                             are "a0" for 0 and the number for the rest (Steam's schema: a0, 1, 2, 3 ...)
  balatro   Balatro          saves/love/Balatro/settings.jkr: raw DEFLATE of a Lua "return {...}" table, earned keys in
                             ACHIEVEMENTS_EARNED (e.g. ante_up = true); key -> Steam name ("BAL_01") from the game's own
                             functions/common_events.lua inside Balatro.exe on the card (a zip), never shipped by us
  ftl       FTL              conf/FasterThanLight/ae_prof.sav: little-endian int32s; format (9 = Advanced Edition),
                             a "newbie" int for format 9, then a count and per entry a length-prefixed id ("ACH_...")
                             and a difficulty int; victory achievements carry 3 more ints (told apart by what follows)
  isaac     Binding of Isaac: Rebirth  conf/binding of isaac rebirth/persistentgamedata1-3.dat: a 16-byte header
                             "ISAACNGSAVE06R" (08R / 09R for the later versions), 4 bytes, then the achievements chunk:
                             int32 type (1), int32 size, int32 count, then one byte per achievement (index 0 unused);
                             non-zero = earned. Steam's names are the numbers ("1" ... ). A union over the 3 save slots.
  sonic     Sonic Mania (RSDKv5 decomp)  Achievements.bin (1024 bytes): one little-endian int32 per achievement in the
                             game's order, which is Steam's order (ACH_GOLD_MEDAL ... ACH_TMZ, 18). Any value outside
                             that shape = not read (never a guess).
Both layouts were read off the SP's own files' structure (header bytes and counts only, 2026-12-01, read only).
"""
from __future__ import annotations

import logging
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

log = logging.getLogger(__name__)

_seen: dict = {}            # (reader, path) -> ((size, mtime_ns), result)


def _cached(name: str, path: Path, parse) -> dict:
    """parse(path, t) once per file version. Missing / unreadable / damaged = {} (never an error on the shelf)."""
    try:
        st = path.stat()
    except OSError:
        return {}
    sig = (st.st_size, st.st_mtime_ns)
    key = (name, str(path))
    hit = _seen.get(key)
    if hit and hit[0] == sig:
        return dict(hit[1])
    try:
        got = parse(path, int(st.st_mtime))
    except (OSError, ValueError, KeyError, IndexError, struct.error, ET.ParseError, zlib.error,
            zipfile.BadZipFile, UnicodeDecodeError) as exc:
        log.info("%s save not read: %s", name, type(exc).__name__)
        got = {}
    _seen[key] = (sig, dict(got))
    return got


def clear() -> None:
    _seen.clear()


# -- Dicey Dungeons --------------------------------------------------------------------------------------------------

DICEY = ("conf", "local", "Terry Cavanagh Games", "diceydungeons", "achievements.xml")
TRUE = ("true", "1", "yes")


def _dicey(path: Path, t: int) -> dict:
    root = ET.parse(path).getroot()
    out = {}
    for e in root.iter("achievement"):
        aid = e.get("id") or (e.findtext("id") or "").strip()
        got = e.get("achieved") if e.get("achieved") is not None else (e.findtext("achieved") or "")
        if aid and str(got).strip().lower() in TRUE:
            out[aid] = t
    return out


def dicey(folder) -> dict:
    return _cached("dicey", Path(folder).joinpath(*DICEY), _dicey)


# -- Stardew Valley --------------------------------------------------------------------------------------------------

def stardew_name(n: int) -> str:
    return "a0" if n == 0 else str(n)


def _stardew(path: Path, t: int) -> dict:
    root = ET.parse(path).getroot()
    ach = next((c for c in root if c.tag.rsplit("}", 1)[-1] == "achievements"), None)
    out = {}
    for c in ach if ach is not None else ():
        s = (c.text or "").strip()
        if s.isdigit():
            out[stardew_name(int(s))] = t
    return out


def stardew(folder) -> dict:
    """Every farm's achievements (the game shares them across farms on Steam, so a union)."""
    out: dict = {}
    for info in sorted(Path(folder, "savedata").glob("*/SaveGameInfo")):
        for k, v in _cached("stardew", info, _stardew).items():
            out[k] = min(out.get(k, v), v)
    return out


# -- Balatro ---------------------------------------------------------------------------------------------------------

BALATRO = ("saves", "love", "Balatro", "settings.jkr")
STEAMID = re.compile(r"(\w+)\s*=\s*\{\s*order\s*=\s*\d+\s*,\s*tier\s*=\s*\d+\s*,\s*earned\s*=\s*\w+\s*,\s*steamid\s*=\s*\"(\w+)\"")


def unpack_jkr(raw: bytes) -> str:
    """LÖVE's compress('string', 'deflate'): raw DEFLATE (a zlib stream is read too); plain text when it starts
    with "return"."""
    if raw[:6] == b"return":
        return raw.decode("utf-8", "replace")
    for wbits in (-15, 15):
        try:
            return zlib.decompress(raw, wbits).decode("utf-8", "replace")
        except zlib.error:
            continue
    raise zlib.error("not a packed Balatro file")


def _table_after(text: str, key: str) -> str:
    """The {...} that follows `key =` / `["key"] =` in a Lua table text ("" when missing)."""
    m = re.search(r"\[?\"?%s\"?\]?\s*=\s*\{" % re.escape(key), text)
    if not m:
        return ""
    depth, i = 0, m.end() - 1
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i + 1:j]
    return ""


def _balatro_map(folder: Path) -> dict:
    """{game key: Steam name} from the game's own code in Balatro.exe on the card."""
    exe = next((p for p in (folder / "Balatro.exe", *folder.glob("*/Balatro.exe")) if p.is_file()), None)
    if exe is None:
        return {}

    def parse(path: Path, _t: int) -> dict:
        with zipfile.ZipFile(path) as z:
            text = z.read("functions/common_events.lua").decode("utf-8", "replace")
        return dict(STEAMID.findall(text))
    return _cached("balatro-names", exe, parse)


def _balatro(path: Path, t: int) -> dict:
    inner = _table_after(unpack_jkr(path.read_bytes()), "ACHIEVEMENTS_EARNED")
    return {k: t for k in re.findall(r"\[?\"?(\w+)\"?\]?\s*=\s*true", inner)}


def balatro(folder) -> dict:
    folder = Path(folder)
    keys = _cached("balatro", folder.joinpath(*BALATRO), _balatro)
    names = _balatro_map(folder)
    return {names.get(k, k): t for k, t in keys.items()}


# -- FTL -------------------------------------------------------------------------------------------------------------

FTL = ("conf", "FasterThanLight", "ae_prof.sav")


def _ftl(path: Path, t: int) -> dict:
    data = path.read_bytes()
    pos = 0

    def i32():
        nonlocal pos
        v = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        return v
    fmt = i32()
    if fmt not in (4, 9):
        raise ValueError(f"unknown FTL profile format {fmt}")
    if fmt == 9:
        i32()                                   # the "newbie" flag
    count = i32()
    if not 0 <= count <= 1000:
        raise ValueError("bad count")
    out = {}
    for k in range(count):
        n = i32()
        if not 0 < n <= 200:
            raise ValueError("bad id length")
        aid = data[pos:pos + n].decode("utf-8" if fmt == 9 else "cp1252")
        pos += n
        i32()                                   # difficulty it was earned on
        out[aid] = t
        if fmt == 9 and k < count - 1:
            # a victory achievement has 3 variant ints (-1..2) before the next id; an id's length is never that small
            nxt = struct.unpack_from("<i", data, pos)[0]
            if -1 <= nxt <= 2:
                pos += 12
    return out


def ftl(folder) -> dict:
    return _cached("ftl", Path(folder).joinpath(*FTL), _ftl)


# -- Binding of Isaac: Rebirth ----------------------------------------------------------------------------------------

ISAAC = ("conf", "binding of isaac rebirth")


def _isaac(path: Path, t: int) -> dict:
    data = path.read_bytes()
    if not data.startswith(b"ISAACNGSAVE"):
        raise ValueError("not an Isaac save")
    kind, _size, count = struct.unpack_from("<3i", data, 20)
    if kind != 1 or not 1 < count <= 2000 or 32 + count > len(data):
        raise ValueError("no achievements chunk")
    flags = data[32:32 + count]
    return {str(i): t for i in range(1, count) if flags[i]}


def isaac(folder) -> dict:
    out: dict = {}
    for f in sorted(Path(folder).joinpath(*ISAAC).glob("persistentgamedata*.dat")):
        for k, v in _cached("isaac", f, _isaac).items():
            out[k] = min(out.get(k, v), v)
    return out


# -- Sonic Mania (RSDKv5 decomp) -------------------------------------------------------------------------------------

SONIC_ORDER = ("ACH_GOLD_MEDAL", "ACH_SILVER_MEDAL", "ACH_EMERALDS", "ACH_GAME_CLEARED", "ACH_STARPOST", "ACH_SIGNPOST",
               "ACH_GHZ", "ACH_CPZ", "ACH_SPZ", "ACH_FBZ", "ACH_PGZ", "ACH_SSZ", "ACH_HCZ", "ACH_MSZ", "ACH_OOZ",
               "ACH_LRZ", "ACH_MMZ", "ACH_TMZ")


def _sonic(path: Path, t: int) -> dict:
    data = path.read_bytes()
    if len(data) % 4 or len(data) < 4 * len(SONIC_ORDER):
        raise ValueError("not the achievements file")
    values = struct.unpack("<%di" % (len(data) // 4), data)
    if any(v not in (0, 1) for v in values) or any(values[len(SONIC_ORDER):]):
        raise ValueError("unexpected layout")            # not one 0/1 int32 per achievement: don't guess
    return {name: t for name, v in zip(SONIC_ORDER, values) if v}


def sonic(folder) -> dict:
    return _cached("sonic", Path(folder) / "Achievements.bin", _sonic)


READERS = {"dicey": dicey, "stardew": stardew, "balatro": balatro, "ftl": ftl, "isaac": isaac, "sonic": sonic}
