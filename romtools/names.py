"""No-Intro / Redump style file names: "Title (Region) (Rev 1) (Disc 2) [!]".

parse() splits a file stem into the title and its tags. `key` is the title folded for
comparing (case, punctuation, accents, "The" moved to the front ignored); hacks / patched games keep
their own key (the owner keeps e.g. Paper Mario and Paper Mario (patched) as different games).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

REGIONS = {
    "usa", "europe", "japan", "world", "asia", "australia", "brazil", "canada", "china", "france",
    "germany", "hong kong", "italy", "korea", "netherlands", "spain", "sweden", "taiwan", "uk",
    "united kingdom", "russia", "scandinavia", "latin america", "mexico", "portugal", "denmark",
    "finland", "norway", "poland", "greece", "unknown", "u", "e", "j", "w", "ue", "ju", "eu", "jue",
}
# region preference when suggesting which version to keep (lower = keep first)
REGION_ORDER = ("usa", "world", "u", "ue", "jue", "europe", "e", "eu", "uk", "australia",
                "canada", "japan", "j", "ju")
LANG = re.compile(r"^[A-Z][a-z](?:-[A-Z][a-z])?$")
REV = re.compile(r"^(?:rev\s*([\w.]+)|v(\d[\w.]*))$", re.I)
DISC = re.compile(r"^(?:disc|disk|cd)\s*(\d+)(?:\s*of\s*(\d+))?$", re.I)
SIDE = re.compile(r"^(?:disk|disc)?\s*\d*\s*side\s*([ab])$", re.I)
GROUP = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]")
FLAGS = {"beta": "beta", "proto": "prototype", "prototype": "prototype", "demo": "demo",
         "sample": "sample", "kiosk": "kiosk", "unl": "unlicensed", "pirate": "pirate",
         "hack": "hack", "patched": "patched", "aftermarket": "aftermarket", "homebrew": "homebrew",
         "translated": "translation", "virtual console": "virtual console"}
BRACKETS = {"b": "bad dump", "h": "hack", "t": "translation", "o": "overdump", "a": "alternate",
            "f": "fixed", "p": "pirate", "!": "verified"}
# flags that make a different game, not another copy of the same one
OWN_GAME = {"hack", "patched", "translation", "homebrew"}


@dataclass
class Name:
    stem: str
    title: str
    key: str
    regions: tuple = ()
    languages: tuple = ()
    revision: str = ""
    disc: int | None = None
    discs: int | None = None
    flags: frozenset = field(default_factory=frozenset)
    other: tuple = ()          # tags we don't know (kept, shown as they are)

    @property
    def version(self) -> str:
        """Region + revision + flags, for showing ("USA, Rev 1, hack")."""
        bits = [", ".join(r.upper() if len(r) <= 3 else r.title() for r in self.regions)] if self.regions else []
        if self.revision:
            bits.append(f"Rev {self.revision}")
        bits += sorted(self.flags - {"verified"})
        bits += list(self.other)
        return ", ".join(bits)

    @property
    def group_key(self) -> str:
        """Same group_key = same game in another region / revision (multi-disc parts excluded)."""
        own = sorted(self.flags & OWN_GAME)
        return self.key + ("|" + "+".join(own) if own else "")

    def rank(self) -> tuple:
        """Lower = better to keep: no bad dumps / betas, preferred region, newest revision."""
        bad = len(self.flags & {"bad dump", "beta", "prototype", "demo", "sample", "pirate", "overdump"})
        reg = min((REGION_ORDER.index(r) for r in self.regions if r in REGION_ORDER), default=len(REGION_ORDER))
        try:
            rev = -float(re.sub(r"[^\d.]", "", self.revision) or 0)
        except ValueError:
            rev = 0.0
        return bad, reg, rev, "verified" not in self.flags


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = text.replace("&", " and ").replace("_", " ")
    text = re.sub(r"[^\w]+", " ", text).strip()
    text = re.sub(r"\s+", " ", text)
    if text.endswith(" the"):         # "Legend of Zelda, The" == "The Legend of Zelda"
        text = "the " + text[:-4]
    return text


def parse(stem: str) -> Name:
    title = GROUP.split(stem, maxsplit=1)[0].strip().rstrip("-").strip() or stem
    regions, langs, other, flags = [], [], [], set()
    revision, disc, discs = "", None, None
    for paren, bracket in GROUP.findall(stem):
        if not paren.strip() and not bracket.strip():
            continue
        if bracket.strip():
            tag = bracket.strip()
            low = tag.lower()
            if low in BRACKETS:
                flags.add(BRACKETS[low])
            elif low[:1] in BRACKETS and (low[1:2].isdigit() or low[1:2] in "+-"):
                flags.add(BRACKETS[low[0]])
            else:
                other.append(tag)
            continue
        tag = paren.strip()
        parts = [p.strip() for p in tag.split(",") if p.strip()]
        low = tag.lower()
        if parts and all(p.lower() in REGIONS for p in parts):
            regions += [p.lower() for p in parts]
        elif parts and all(LANG.match(p) for p in parts):
            langs += parts
        elif REV.match(tag):
            m = REV.match(tag)
            revision = m.group(1) or m.group(2)
        elif DISC.match(tag):
            m = DISC.match(tag)
            disc, discs = int(m.group(1)), int(m.group(2)) if m.group(2) else None
        elif SIDE.match(tag):
            disc = " ab".index(SIDE.match(tag).group(1).lower())
        elif any(low == k or low.startswith(k + " ") for k in FLAGS):
            flags.add(next(v for k, v in FLAGS.items() if low == k or low.startswith(k + " ")))
        else:
            other.append(tag)
    return Name(stem, title, fold(title), tuple(regions), tuple(langs), revision, disc, discs,
                frozenset(flags), tuple(other))


# characters the libretro thumbnail server (and some scrapers) replace with "_": names that
# carry them may not find their art by name
ART_UNSAFE = set('&*/:`<>?\\|"')


def name_problems(stem: str, system: str) -> list:
    """Short notes about a file name that can stop gamelist / art matching."""
    out = []
    if stem != stem.strip():
        out.append("starts or ends with a space")
    if "  " in stem:
        out.append("double space")
    bad = sorted(set(stem) & ART_UNSAFE)
    if bad:
        out.append("has " + " ".join(bad) + " (art sites change these to _)")
    if system == "ports" and "'" in stem:
        out.append("apostrophe in a Ports file name (launchers break on it)")
    if any(ord(ch) < 32 for ch in stem):
        out.append("control character in the name")
    return out
