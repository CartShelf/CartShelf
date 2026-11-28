"""DAT files the owner supplies (No-Intro / Redump: Logiqx XML or clrmamepro text; also inside a
.zip). ROM Tools never downloads DATs: the owner puts them in a folder and picks it.

Index: SHA-1 -> match, and (CRC, size) -> match. A match = (DAT name, game name, ROM file name).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

MAX_DAT = 200 * 1024 * 1024


@dataclass(frozen=True)
class Match:
    dat: str
    game: str
    rom: str


@dataclass
class Dats:
    files: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    by_sha1: dict = field(default_factory=dict)
    by_crc: dict = field(default_factory=dict)
    games: int = 0

    def add(self, dat: str, game: str, rom: str, size, crc, sha1) -> None:
        m = Match(dat, game, rom)
        if sha1:
            self.by_sha1.setdefault(sha1.lower(), m)
        if crc:
            try:
                self.by_crc.setdefault((crc.upper().zfill(8), int(size)), m)
            except (TypeError, ValueError):
                pass

    def find(self, crc: str = "", size: int = 0, sha1: str = "") -> Match | None:
        if sha1 and sha1.lower() in self.by_sha1:
            return self.by_sha1[sha1.lower()]
        if crc:
            return self.by_crc.get((crc.upper(), int(size)))
        return None

    def __bool__(self):
        return bool(self.by_sha1 or self.by_crc)


def _xml(d: Dats, data: bytes, fallback: str) -> None:
    root = ET.fromstring(data)
    name = root.findtext("header/name") or fallback
    for game in root.iter():
        if game.tag not in ("game", "machine"):
            continue
        d.games += 1
        for rom in game.iter("rom"):
            d.add(name, game.get("name", ""), rom.get("name", ""), rom.get("size"), rom.get("crc"), rom.get("sha1"))


TOKEN = re.compile(r'"([^"]*)"|(\()|(\))|([^\s()"]+)')


def _clrmame(d: Dats, text: str, fallback: str) -> None:
    """clrmamepro text: game ( name "x" rom ( name "y" size 1 crc AB sha1 CD ) )"""
    toks = [m.group(1) if m.group(1) is not None else m.group(0) for m in TOKEN.finditer(text)]
    name = fallback
    i, n = 0, len(toks)

    def block(j):
        """parse "( k v k v ... )" starting at toks[j] == "(": (dict, list of sub-blocks, next index)"""
        vals, subs = {}, []
        j += 1
        while j < n and toks[j] != ")":
            k = toks[j]
            if j + 1 < n and toks[j + 1] == "(":
                sub, _, j = block(j + 1)
                subs.append((k, sub))
                continue
            vals.setdefault(k, toks[j + 1] if j + 1 < n else "")
            j += 2
        return vals, subs, j + 1

    while i < n:
        t = toks[i]
        if i + 1 < n and toks[i + 1] == "(":
            vals, subs, i = block(i + 1)
            if t == "clrmamepro":
                name = vals.get("name", name)
            elif t in ("game", "machine", "resource"):
                d.games += 1
                for k, rom in subs:
                    if k == "rom":
                        d.add(name, vals.get("name", ""), rom.get("name", ""), rom.get("size"), rom.get("crc"), rom.get("sha1"))
            continue
        i += 1


def _one(d: Dats, data: bytes, label: str) -> None:
    stripped = data.lstrip()[:64]
    if stripped.startswith(b"<?xml") or stripped.startswith(b"<datafile") or stripped.startswith(b"<!DOCTYPE"):
        _xml(d, data, label)
    else:
        _clrmame(d, data.decode("utf-8", "replace"), label)


def load(folder) -> Dats:
    d = Dats()
    if not folder:
        return d
    folder = Path(folder)
    try:
        paths = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".dat", ".xml", ".zip"))
    except OSError as exc:
        d.errors.append(f"{folder}: {exc}")
        return d
    for p in paths:
        try:
            if p.stat().st_size > MAX_DAT:
                d.errors.append(f"{p.name}: too big, skipped")
                continue
            if p.suffix.lower() == ".zip":
                with zipfile.ZipFile(p) as z:
                    for info in z.infolist():
                        if info.filename.lower().endswith((".dat", ".xml")) and info.file_size <= MAX_DAT:
                            _one(d, z.read(info), Path(info.filename).stem)
                            d.files.append(f"{p.name}/{info.filename}")
            else:
                _one(d, p.read_bytes(), p.stem)
                d.files.append(p.name)
        except (OSError, ET.ParseError, zipfile.BadZipFile, ValueError) as exc:
            d.errors.append(f"{p.name}: {exc}")
    return d


def from_text(text: str, label: str = "test") -> Dats:
    d = Dats()
    _one(d, text.encode("utf-8"), label)
    return d

