"""What to search for when a game's file name doesn't find its cover (owner's OK of the plan, 2026-11-25; plan:
helper-choose-covers-2026-11-25.md, part 2).

Pure functions: names in, names out. Nothing here asks a server. Rules:
  - the user's own name for a game wins (the helper's search-name fixes, "system:file stem" keys; old Ports keys by stem);
  - the cleaned file name: brackets dropped, "_" / "." as spaces, CamelCase split, "Title, The" turned round;
  - arcade short codes (sf2.zip) become their title (cartshelf.arcade_names: hand-typed + Wikidata; no download);
  - a ROM hack is searched without its hack tags, but is never a sure match: the title keeps them, and the cover of the
    original game is offered with a note, never put on by itself;
  - other regions of the same No-Intro name are candidates, marked as such.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# what may stand in brackets of a game that is NOT a hack (No-Intro / Redump / GoodTools); anything else = maybe a hack
REGIONS = ("usa", "europe", "japan", "world", "asia", "australia", "brazil", "canada", "china", "france", "germany",
           "hong kong", "italy", "korea", "netherlands", "spain", "sweden", "taiwan", "uk", "russia", "scandinavia",
           "latin america", "mexico", "portugal", "denmark", "finland", "norway", "greece", "poland", "unknown")
_GOOD_CODES = {"u", "e", "j", "w", "ue", "ju", "je", "jue", "k", "a", "f", "g", "i", "s", "b", "c", "h", "nl", "!", "pd"}
_MEANING = re.compile(
    r"^(rev\s*[\w.]+|v\s*\d[\w.]*|disc\s*\d+|disk\s*\d+|side\s*[ab]|beta\s*\d*|proto\s*\d*|prototype|demo|sample|"
    r"unl|alt\s*\d*|virtual console|kiosk|rumble version|sgb enhanced|cgb\+sgb enhanced|gb compatible|"
    r"ndsi enhanced|dsi enhanced|en|fr|de|es|it|nl|pt|sv|no|da|fi|ja|zh|ko|ru|pl|"
    r"(?:[a-z]{2}(?:,[a-z]{2})+)|\d{4}-\d{2}-\d{2}|program|aftermarket|limited edition|collector's edition|"
    r"[a-z ]*edition|[a-z ]*version|[a-z ]*collection|.* compilation.*)$")
_HACK = re.compile(r"(hack|patch|romhack|randomi[sz]er|translat|\bt[+-]\w|\btr\b|\bmod\b|hard ?mode|improvement|"
                   r"restoration|redux|\bfix\b|deluxe hack|^h\d*$|^t\b|^t\+|^b\d*$|^o\d*$|^f\d*$|^a\d+$)", re.I)
_BRACKETS = re.compile(r"\s*([\(\[])([^\)\]]*)[\)\]]")
_HACK_OF = re.compile(r"\b(?:hack|romhack|mod) of ([^\)\]]+)", re.I)
REGION_TRIES = ("USA", "World", "USA, Europe", "Europe", "Japan")


@dataclass(frozen=True)
class Query:
    name: str          # what is typed into a source's search
    why: str           # "own" | "file" | "title" | "arcade" | "original" | "no hack tags"
    sure: bool         # an equal title from a source may be used without asking


def brackets(stem: str) -> list:
    """The bracket contents of a file name, in order: [("(", "USA"), ("[", "h1")]."""
    return [(m.group(1), m.group(2).strip()) for m in _BRACKETS.finditer(stem)]


def _meaningful(inner: str) -> bool:
    words = inner.casefold().strip()
    if not words:
        return True
    if words in _GOOD_CODES:
        return True
    parts = [p.strip() for p in words.split(",")]
    if all(p in REGIONS for p in parts):
        return True
    return bool(_MEANING.match(words))


def hack_tags(stem: str) -> list:
    """The bracket contents that say "hack" (or that no plain release would have): kept in the title, left out of searches."""
    return [inner for _, inner in brackets(stem) if _HACK.search(inner) or not _meaningful(inner)]


def is_hack(stem: str) -> bool:
    return bool(hack_tags(stem)) or bool(re.search(r"\b(hack|romhack|patched|randomi[sz]er)\b", strip_brackets(stem), re.I))


def original_of(stem: str) -> str:
    """"Moss Keeper (Hack of Tin Parade)" -> "Tin Parade"; "" when the name doesn't say."""
    m = _HACK_OF.search(stem)
    return m.group(1).strip() if m else ""


def strip_brackets(stem: str) -> str:
    return re.sub(r"\s+", " ", _BRACKETS.sub(" ", stem)).strip()


def clean(stem: str) -> str:
    """A file name as a search: brackets dropped, "_" and dots as spaces, CamelCase split, "Name, The" turned round."""
    base = strip_brackets(stem)
    base = re.sub(r"(?<=[^\W\d])\.(?=\w)|(?<=\w)\.(?=[^\W\d])", " ", base.replace("_", " "))   # (v1.5 keeps its dots)
    base = re.sub(r"\s+", " ", base).strip(" -.")
    if " " not in base:
        base = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", base)
    m = re.match(r"^(.*?), (The|A|An)(\b.*)$", base)
    if m:
        base = f"{m.group(2)} {m.group(1)}{m.group(3)}"
    return base.strip() or stem


def own_key(system_id: str, stem: str) -> str:
    return f"{system_id}:{stem}"


def own_name(queries: dict, system_id: str, stem: str) -> str:
    """The user's own search name for a game: "system:stem" (new), else the stem alone (the Ports fixes, older)."""
    queries = queries or {}
    return (queries.get(own_key(system_id, stem)) or queries.get(stem) or "").strip()


def queries(system_id: str, stem: str, title: str = "", user: dict | None = None, arcade=None, named: str = "") -> list:
    """What to search for, best first, without repeats. `named` = the user's own name for the game in CartShelf (sure,
    also for a hack: the user said what it is); `user` = the helper's search-name fixes; `title` = the gamelist title;
    `arcade` = a function code -> title (cartshelf.arcade_names) for the arcade shelves."""
    out = []

    def add(name, why, sure):
        name = re.sub(r"\s+", " ", (name or "")).strip()
        if name and all(q.name.casefold() != name.casefold() for q in out):
            out.append(Query(name, why, sure))
    hack = is_hack(stem)
    add(named, "own", True)
    add(own_name(user, system_id, stem), "own", True)
    if arcade is not None:
        add(arcade(stem) or "", "arcade", not hack)
    if title and title != stem:
        add(clean(title), "title", not hack)
    add(clean(stem), "file" if not hack else "no hack tags", not hack)
    orig = original_of(stem)
    if orig:
        add(clean(orig), "original", False)
    return out


def region_names(stem: str) -> list:
    """The same No-Intro name with other regions, for sources that match file names exactly (libretro): "Tin Parade
    (Europe) (En,Fr)" -> "Tin Parade (USA)", "Tin Parade (World)", ... Never for a hack."""
    have = re.match(r"^(.*?)\s*\(([^)]*)\)", stem)
    if is_hack(stem) or not have or not all(p.strip().casefold() in REGIONS for p in have.group(2).split(",")):
        return []                 # no region in the name: not a No-Intro name, other regions mean nothing
    base, mine = have.group(1).strip(), have.group(2).strip().casefold()
    return [f"{base} ({r})" for r in REGION_TRIES if r.casefold() != mine]


def shown_title(stem: str, title: str = "") -> str:
    """The title kept on the shelf: a hack keeps its tags ("Moss Keeper (Hard Mode v2)")."""
    tags = [(o, inner) for o, inner in brackets(stem) if inner in hack_tags(stem)]
    base = clean(title) if title and title != stem else clean(stem)
    return base + "".join(f" {o}{t}{')' if o == '(' else ']'}" for o, t in tags if t not in base)
