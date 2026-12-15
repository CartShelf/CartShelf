"""Titles for arcade games, whose files are named by short codes (sf2.zip): the fbneo and mame shelves (library.py).

Owner's picks (2026-11-22): two shelves (fbneo, mame); a title comes from, in this order:
  1. gamelist.xml, unless its name only repeats the code
  2. a names list already on the user's machine (ES-DE's mamenames.xml), read live, never copied or written
  3. arcade_table.TABLE: Wikidata, CC0 (tools/make_arcade_names.py)
  4. OWN: titles typed by hand
  5. the code in capitals
No network, nothing written. No MAME / FBNeo / libretro / ES-DE list is shipped (licences: CREDITS.md).
"""
from __future__ import annotations

import re
from pathlib import Path

SYSTEMS = ("fbneo", "mame", "neogeo")
MAX_BYTES = 32 * 1024 * 1024   # a names list bigger than this isn't one (ES-DE's is 4.5 MB)

# typed by hand: common games Wikidata's property didn't have (2026-11-22)
OWN = {
    "1942": "1942",
    "ddragon": "Double Dragon",
    "dkong": "Donkey Kong",
    "dkongjr": "Donkey Kong Jr.",
    "kof98": "The King of Fighters '98",
    "mvsc": "Marvel vs. Capcom",
    "pacman": "Pac-Man",
    "sfiii3": "Street Fighter III: 3rd Strike",
    "simpsons": "The Simpsons",
    "ssf2t": "Super Street Fighter II Turbo",
    "tmnt": "Teenage Mutant Ninja Turtles",
    "xmvsf": "X-Men vs. Street Fighter",
}
# BIOS sets kept beside the games: not games themselves (plus the user's own mamebioses / mamedevices lists)
BIOS = frozenset(("neogeo", "qsound", "qsound_hle", "pgm", "decocass", "skns", "stvbios", "naomi", "awbios"))

_PAIR = re.compile(r"<mamename>\s*([^<]{1,64}?)\s*</mamename>\s*<realname>\s*([^<]{1,300}?)\s*</realname>")
_NOT_GAME = re.compile(r"<(bios|device)>\s*([^<]{1,64}?)\s*</\1>")
_TAGS = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")


def _read(path) -> str:
    """The file's text; "" when it's missing, unreadable or too big (a lookup must never stop a scan)."""
    try:
        p = Path(path)
        if p.stat().st_size > MAX_BYTES:
            return ""
        return p.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return ""


def read_names(path, wanted) -> dict:
    """{code: title} for the `wanted` codes only, from a mamenames.xml (not one XML document: many <game> roots)."""
    import html            # here, not at the top: library imports this module at every start, an arcade scan needs html (lean imports, ~17 ms on the SP)
    want = {c.casefold() for c in wanted}
    out = {}
    for m in _PAIR.finditer(_read(path)) if want else ():
        code = m.group(1).casefold()
        if code in want:
            out.setdefault(code, html.unescape(m.group(2)))
    return out


def read_not_games(*paths) -> frozenset:
    """Codes in mamebioses.xml / mamedevices.xml."""
    return frozenset(m.group(2).casefold() for p in paths for m in _NOT_GAME.finditer(_read(p)))


def _useful(code: str, name) -> str:
    """A gamelist name, or "" when it only repeats the code."""
    name = (name or "").strip()
    return "" if name.casefold() == code.casefold() else name


def title(code: str, gamelist_name: str = "", local: dict | None = None, table: dict | None = None) -> str:
    """`code` = the file name without extension; `local` = read_names(); `table` = arcade_table.TABLE unless given."""
    own = _useful(code, gamelist_name)
    if own:
        return own
    key = code.casefold()
    if table is None:
        from .arcade_table import TABLE as table
    found = (local or {}).get(key) or ""
    found = _TAGS.sub("", found).strip() or found      # "(World 910522)"
    return found or table.get(key) or OWN.get(key) or code.upper()


def titles(entries, local: dict | None = None, table: dict | None = None) -> dict:
    """{code: title} for [(code, gamelist name)]: when the dropped tags would make two sets of the names list look the
    same (clones), those keep their tags."""
    out = {code: title(code, name, local, table) for code, name in entries}
    count: dict = {}
    for t in out.values():
        count[t.casefold()] = count.get(t.casefold(), 0) + 1
    for code, name in entries:
        full = (local or {}).get(code.casefold())
        if full and not _useful(code, name) and count[out[code].casefold()] > 1:
            out[code] = full
    return out


def hidden(code: str, gamelist_name: str = "", not_games: frozenset = frozenset()) -> bool:
    """A BIOS / device set rather than a game. A file the user gave a real title is never hidden."""
    key = code.casefold()
    return (key in BIOS or key in not_games) and not _useful(code, gamelist_name)
