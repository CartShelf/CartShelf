"""Scanning a folder: one Entry per game file (plus counts of everything else).

A *library* is a folder with roms\\ (a card, a copy of one) or a roms folder
itself (C:\\Emulation\\roms); bios\\ and system\\ are looked for beside roms\\. A *source* is any
folder of games (a download folder); its sub-folder names are used as a hint when they are system names.

Costs: one directory listing per folder, and for each game file its first 512 bytes (a few more
spots for .bin / .iso / unknown files). Results are cached by path + size + date (store.cache_dir()
/ scan.json), so scanning again only reads new or changed files. Ports sub-folders (PortMaster game
data, thousands of files) and media / image / video folders are never walked.
"""
from __future__ import annotations

import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import identify, names, store
from .identify import ARCHIVES, NOT_GAMES

CACHE_VERSION = 2
SKIP_DIRS = {"images", "videos", "manuals", "media", "downloaded_images", "downloaded_videos",
             "saves", "states", "portmaster", "to-remove", "$recycle.bin", "system volume information",
             ".git", "__pycache__", "snap", "snaps", "wheel", "marquees", "boxart", "screenshots"}
MAX_DEPTH = 6
TEXT_EXTS = (".cue", ".gdi", ".m3u")


@dataclass
class Entry:
    path: str
    rel: str                       # below the roms (or source) folder, with "/"
    size: int
    mtime: float
    ext: str
    folder_sys: str = ""           # system the folder says
    folder_name: str = ""          # the folder name as written (e.g. "genesis", "FC")
    system: str = ""               # our verdict ("" = unknown)
    how: str = ""                  # "header" | "extension" | "folder" | ""
    seen: str = ""                 # what the header said
    other: str = ""                # a system CartShelf doesn't show (from the extension)
    maybe: list = field(default_factory=list)    # possible systems when unsure
    archive: str = ""              # "zip" | "7z" (from its first bytes, not its name)
    members: list = field(default_factory=list)  # [name, size, crc] inside an archive
    archive_error: str = ""
    inner: str = ""                # the game file inside an archive
    crc: str = ""                  # CRC32 (from the zip's directory, or hashed)
    parts: list = field(default_factory=list)    # files a .cue / .gdi uses (relative to it)
    missing: list = field(default_factory=list)  # parts that aren't there
    in_m3u: str = ""               # the .m3u that lists this disc
    m3u: list = field(default_factory=list)      # discs an .m3u lists
    part_of: str = ""              # this file is a track of that .cue / .gdi (not a game itself)

    @property
    def name(self) -> names.Name:
        stem = os.path.basename(self.path)
        stem = stem[: -len(self.ext)] if self.ext and stem.lower().endswith(self.ext) else os.path.splitext(stem)[0]
        return names.parse(stem)

    @property
    def stem(self) -> str:
        return self.name.stem

    @property
    def is_game(self) -> bool:
        return not self.part_of


@dataclass
class Scan:
    root: str                      # what the owner picked
    roms: str                      # the folder system folders live in
    base: str                      # where bios\\ and system\\ are looked for ("" for a source)
    role: str                      # "library" | "source"
    entries: list = field(default_factory=list)
    others: dict = field(default_factory=dict)       # folder -> files, for folders CartShelf doesn't show
    not_games: int = 0
    seconds: float = 0.0
    read: int = 0                  # files whose bytes were read this time (the rest came from the cache)
    errors: list = field(default_factory=list)

    def games(self) -> list:
        return [e for e in self.entries if e.is_game]


def layout(root: Path) -> tuple:
    """(roms folder, base folder) for a library root."""
    if (root / "roms").is_dir():
        return root / "roms", root
    if root.name.lower() == "roms":
        return root, root.parent
    return root, root


# -- cache -----------------------------------------------------------------------------------------

class Cache:
    def __init__(self, path: Path | None = None):
        self.path = path or store.cache_dir() / "scan.json"
        raw = store.load_json(self.path, {})
        self.items = raw.get("items", {}) if raw.get("version") == CACHE_VERSION else {}
        self.dirty = False

    def get(self, path: str, size: int, mtime: float):
        hit = self.items.get(os.path.normcase(path))
        if hit and hit.get("size") == size and abs(hit.get("mtime", 0) - mtime) < 0.01:
            return hit
        return None

    def put(self, e: Entry) -> None:
        self.items[os.path.normcase(e.path)] = asdict(e)
        self.dirty = True

    def save(self) -> None:
        if self.dirty:
            store.save_json(self.path, {"version": CACHE_VERSION, "items": self.items})
            self.dirty = False


# -- one file ---------------------------------------------------------------------------------------

def _decide(e: Entry, ext: str, head_sys: str) -> None:
    ext_sys = identify.systems_for_ext(ext)
    if ext in (".sh",):
        ext_sys = ["ports"]
    hs = [s for s in head_sys.split("|") if s]
    if hs:
        e.how = "header"
        e.system = (e.folder_sys if e.folder_sys in hs else
                    next((s for s in hs if s in ext_sys), hs[0]))
        if len(hs) > 1 and e.folder_sys not in hs:
            e.maybe = hs
        return
    if ext_sys:
        e.how = "extension"
        if e.folder_sys in ext_sys:
            e.system = e.folder_sys
        elif len(ext_sys) == 1:
            e.system = ext_sys[0]
        else:
            e.maybe = ext_sys
            e.system = ""
        return
    if ext in identify.OTHER_EXTS:
        e.other = identify.OTHER_EXTS[ext]
        return
    if e.folder_sys and ext not in NOT_GAMES:
        e.how = "folder"


def identify_file(e: Entry, full: Path) -> None:
    """Reads the file's first bytes (and an archive's directory) and fills in e."""
    ext = e.ext
    try:
        f = open(full, "rb")
    except OSError as exc:
        e.archive_error = f"can't read: {exc}"
        return
    with f:
        head = f.read(512)
        e.archive = identify.archive_kind(head)
        if e.archive == "zip":
            arc = identify.list_zip(full)
        elif e.archive == "7z":
            arc = identify.list_7z(full)
        else:
            arc = None
            if ext in (".zip", ".7z"):
                blank = not head.strip(b"\0")
                e.archive_error = (f"has a {ext} name but isn't an archive" +
                                   (" (it starts with empty bytes: probably an incomplete download)" if blank else ""))
                return
        if arc is not None:
            e.members = [[m.name, m.size, m.crc] for m in arc.members]
            e.archive_error = arc.error
            games = arc.games()
            if games:
                index = [m for m in games if identify.ext_of(m.name) in (".cue", ".gdi", ".m3u")]
                main = index[0] if index else (max(games, key=lambda m: m.size) if len(games) > 1 else games[0])
                e.inner, e.crc = main.name, main.crc
                inner_ext = identify.ext_of(main.name)
                buf = arc.head
                head_sys, e.seen = identify.sniff(buf, (lambda o, n: buf[o:o + n]) if buf else None, main.size)
                _decide(e, inner_ext, head_sys)
            if not e.system and e.folder_sys and (not e.maybe or e.folder_sys in e.maybe or not games):
                e.system, e.how, e.maybe = e.folder_sys, "folder", []
            elif not e.system and e.folder_sys and e.maybe and e.archive_error == "":
                e.system, e.how, e.maybe = e.folder_sys, "folder", []
            return
        if ext in TEXT_EXTS:
            text = identify.read_text(full)
            parts = (identify.cue_files(text) if ext == ".cue" else
                     identify.gdi_files(text) if ext == ".gdi" else identify.m3u_files(text))
            if ext == ".m3u":
                e.m3u = parts
            else:
                e.parts = parts
            head_sys = ""
            if ext == ".cue" and parts:          # look at the first track
                try:
                    with open(full.parent / parts[0], "rb") as t:
                        th = t.read(512)
                        head_sys, e.seen = identify.sniff(th, lambda o, n: identify._read_at(t, o, n),
                                                          os.fstat(t.fileno()).st_size)
                except OSError:
                    pass
            _decide(e, ext, head_sys)
            return
        ambiguous = ext not in {x for s in identify.SYSTEMS for x in s.extensions} or \
            len(identify.systems_for_ext(ext)) > 1 or ext in (".bin", ".iso", ".img")
        head_sys, e.seen = identify.sniff(head, (lambda o, n: identify._read_at(f, o, n)) if ambiguous else None,
                                          e.size)
        _decide(e, ext, head_sys)


# -- a whole folder ---------------------------------------------------------------------------------

def _walk(top: Path, role: str):
    """(folder, [DirEntry files], rel parts) for every folder we look into."""
    stack = [(top, (), 0)]
    while stack:
        folder, parts, depth = stack.pop()
        try:
            items = list(os.scandir(folder))
        except OSError:
            continue
        files, dirs = [], []
        for it in items:
            try:
                if it.is_dir(follow_symlinks=False):
                    dirs.append(it)
                elif it.is_file():
                    files.append(it)
            except OSError:
                continue
        yield folder, files, parts
        if depth >= MAX_DEPTH:
            continue
        sys_here, _ = identify.folder_system(parts)
        for d in sorted(dirs, key=lambda d: d.name.casefold(), reverse=True):
            low = d.name.lower()
            if low in SKIP_DIRS or low.startswith("."):
                continue
            if sys_here == "ports":            # PortMaster game data: never walked
                continue
            stack.append((Path(d.path), parts + (d.name,), depth + 1))


def scan(root, role: str = "library", cache: Cache | None = None, progress=None, cancelled=None) -> Scan:
    """Scan root. progress(done, current) is called now and then; cancelled() stops early."""
    t0 = time.monotonic()
    root = Path(root)
    roms, base = layout(root) if role == "library" else (root, root)
    out = Scan(str(root), str(roms), str(base) if role == "library" else "", role)
    cache = cache or Cache()
    known = set(identify.FOLDER_ALIASES)
    done = 0
    for folder, files, parts in _walk(roms, role):
        if cancelled and cancelled():
            break
        fsys, fname = identify.folder_system(parts)
        if not fsys and role == "source":       # a scanned folder named like a system (e.g. ...\gba)
            fsys, fname = identify.folder_system((root.name,))
        if role == "library" and parts and parts[0].lower() not in known:
            n = sum(1 for f in files if identify.ext_of(f.name) not in identify.NOT_GAMES)
            if n:
                out.others[parts[0]] = out.others.get(parts[0], 0) + n
            continue
        if fsys == "ports" and len(parts) > 1:
            continue
        here = []
        for it in sorted(files, key=lambda i: i.name.casefold()):
            ext = identify.ext_of(it.name)      # ".p8.png" for PICO-8 carts, so plain ".png" is a picture
            if identify.not_a_game(ext, fsys):         # (a .md is a game in a Mega Drive folder, text elsewhere)
                out.not_games += 1
                continue
            try:
                st = it.stat()
            except OSError as exc:
                out.errors.append(f"{it.path}: {exc}")
                continue
            rel = "/".join(parts + (it.name,))
            hit = cache.get(it.path, st.st_size, st.st_mtime)
            if hit:
                e = Entry(**{k: v for k, v in hit.items() if k in Entry.__dataclass_fields__})
                e.rel, e.folder_sys, e.folder_name = rel, fsys, fname
            else:
                e = Entry(it.path, rel, st.st_size, st.st_mtime, ext, fsys, fname)
                identify_file(e, Path(it.path))
                out.read += 1
                cache.put(e)
            here.append(e)
            done += 1
            if progress and done % 25 == 0:
                progress(done, it.name)
        _link_parts(Path(folder), here)
        out.entries += here
    _link_m3u(out.entries)
    cache.save()
    out.seconds = time.monotonic() - t0
    if progress:
        progress(done, "")
    return out


def _link_parts(folder: Path, entries: list) -> None:
    """Marks tracks of .cue / .gdi files and discs listed by .m3u files; fills `missing`."""
    by_name = {os.path.basename(e.path).casefold(): e for e in entries}
    for e in entries:
        e.part_of = e.in_m3u = ""
    for e in entries:
        if e.ext in (".cue", ".gdi"):
            e.missing = []
            for p in e.parts:
                hit = by_name.get(os.path.basename(p).casefold()) if "/" not in p and "\\" not in p else None
                if hit is not None:
                    hit.part_of = e.path
                    if not hit.system and e.system:
                        hit.system = e.system
                elif not (folder / p).is_file():
                    e.missing.append(p)
            if not e.system and e.folder_sys:
                e.system, e.how = e.folder_sys, "folder"
        elif e.ext == ".m3u":
            e.missing = [p for p in e.m3u if not (folder / p).is_file()]
            if not e.system and e.folder_sys:
                e.system, e.how = e.folder_sys, "folder"


def _link_m3u(entries: list) -> None:
    """Discs an .m3u lists (also in sub-folders such as .multidisc\\) get in_m3u."""
    by_path = {os.path.normcase(os.path.normpath(e.path)): e for e in entries}
    for e in entries:
        if e.ext == ".m3u":
            for p in e.m3u:
                hit = by_path.get(os.path.normcase(os.path.normpath(os.path.join(os.path.dirname(e.path), p))))
                if hit is not None:
                    hit.in_m3u = e.path
                    if not e.system and hit.system:
                        e.system = hit.system
