"""Taking a game's files out of the ROMs folder (owner's pick, 2026-11-23: CartShelf's own trash on the handheld and on
phones, Windows' Recycle Bin on the PC). No screens here: the pages use plan() / to_trash() / entries() / put_back() /
empty() / recycle(). Plan and reasons: notes delete-game-plan.md.

The trash is <ROMs folder>/.cartshelf-trash/<id>/: manifest.json (what was where) and files/0001.trashed ... (neutral
names, so no scan takes them for games). Files are only ever RENAMED, on one disk: never copied. Nothing is deleted except
by delete_entry() / empty(), and only inside the trash. Any doubt or disk error = Refused, with words for the user.

Rules: every file must really be inside a ROMs folder (no link or junction on the way), be an ordinary file, sit in a
system's folder (never in the ROMs folder itself), belong to no other game, and be unchanged since plan() looked.
A move is written down before it starts ("moving"), so recover() undoes one that a crash or power cut stopped.
"""
from __future__ import annotations

import json
import logging
import os
import re
import stat
import sys
import time
from .record import field, record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)

TRASH = ".cartshelf-trash"
OLD_TRASH = ".retroshelf-trash"                 # the trash before the rename (2026-11-28): renamed to TRASH the next time it is used  # OLD-NAME
LISTS = (".cue", ".gdi", ".m3u", ".ccd", ".toc")       # a disc's list of files: moved last, so it outlives its tracks
MAX_LIST = 256 * 1024          # a list file is a few lines; anything bigger is no list
MAX_FILES = 400
ARCADE = {"arcade", "mame", "fbneo", "fba", "neogeo", "cps1", "cps2", "cps3", "naomi", "naomi2", "atomiswave", "hbmame",
          "daphne", "model2", "model3", "triforce"}     # parent / clone / BIOS sets share files: no row (owner, 2026-11-23)
NO_ROMS = {"ports", "steam", "epic", "minecraft", "riot", "moonlight"}
NO_FILES = (".lnk", ".url", ".sh", ".bat", ".exe", ".desktop", ".appref-ms", ".psvita")


class Refused(Exception):
    """Not done, nothing changed; str() is for the user."""


@record(frozen=True)
class File:
    path: str              # as given (inside the ROMs folder)
    size: int
    mtime_ns: int


@record
class Plan:
    """What would go, and why not everything: `files` in the order they move (lists last)."""
    root: str
    files: list = field(default_factory=list)
    left: list = field(default_factory=list)      # ["Track 2.bin: not found", ...] named by a list but not touched
    main: str = ""

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    def relative(self, f: File) -> str:
        return os.path.relpath(f.path, self.root).replace(os.sep, "/")


@record
class Entry:
    """One trashed game. problem: "" | "partly" (files missing) | "unknown" (no readable record)."""
    root: str
    id: str
    title: str = ""
    system: str = ""
    key: str = ""
    when: float = 0.0
    state: str = "trash"
    items: list = field(default_factory=list)     # [{"from": "psx/A.cue", "to": "files/0001.trashed", "size", "mtime_ns"}]
    size: int = 0
    problem: str = ""

    @property
    def folder(self) -> str:
        return os.path.join(self.root, TRASH, self.id)


# -- may this game have the row at all -----------------------------------------------------------------------------------

def offered(game) -> bool:
    """A ROM file of a console: not a store game, program, port, shortcut, arcade set or a game kept as a folder."""
    if getattr(game, "demo", False):                  # PC: a made-up game, no file
        return False
    system = getattr(game, "system", None)
    sid = getattr(system, "id", "")
    base = getattr(system, "_base", None)
    sid = getattr(base, "id", sid)
    if not sid or sid in NO_ROMS or sid in ARCADE or str(sid).startswith("user-") or hasattr(game, "uri"):
        return False
    path = getattr(game, "path", None)
    return path is not None and Path(path).suffix.lower() not in NO_FILES


def busy(app) -> str:
    """Why nothing may be moved right now, for the user ("" = fine)."""
    kiosk = getattr(app, "kiosk", None)
    if kiosk is not None and getattr(kiosk, "locked", False):
        return "Not in kiosk mode"
    if getattr(app, "game_running", False) or getattr(app, "playing", None) or getattr(app, "pending", None) or getattr(app, "loading", None):
        return "Not while a game is starting or running"
    if getattr(app, "android_game", None) is not None:
        return "Not while a game is running"
    if getattr(app, "scanning", None) is not None or getattr(app, "_quiet", None) is not None:
        return "Wait until CartShelf has finished looking for games"
    if getattr(getattr(app, "cfg", None), "demo", False) or getattr(getattr(app, "cfg", None), "dry_run", False):
        return "Not in this test run"
    return ""


# -- paths ---------------------------------------------------------------------------------------------------------------

def _same(a: str, b: str) -> bool:
    return os.path.normcase(a) == os.path.normcase(b)


def _inside(path: str, root: str) -> str | None:
    """`path` relative to `root`, or None when it isn't strictly inside it (as written)."""
    try:
        rel = os.path.relpath(os.path.abspath(path), os.path.abspath(root))
    except ValueError:                             # another drive
        return None
    if rel in (os.curdir, os.pardir) or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel):
        return None
    return rel


def _no_links(path: str, root: str) -> bool:
    """Nothing between the ROMs folder and `path` is a link or junction (the ROMs folder itself may be one)."""
    rel = _inside(path, root)
    return rel is not None and _same(os.path.realpath(path), os.path.join(os.path.realpath(root), rel))


def root_of(path, roots) -> str | None:
    """The ROMs folder `path` lies in (the closest one)."""
    best = None
    for r in roots:
        if r and _inside(str(path), str(r)) is not None and (best is None or len(os.path.abspath(str(r))) > len(best)):
            best = os.path.abspath(str(r))
    return best


def _checked(path: str, root: str) -> File:
    """A File for an ordinary file in a system's folder under `root`, else Refused."""
    name = os.path.basename(path)
    rel = _inside(path, root)
    parts = rel.replace("\\", "/").split("/") if rel else []
    if len(parts) < 2:
        raise Refused(f"{name} isn't in a system's folder")
    if parts[0] in (TRASH, OLD_TRASH):
        raise Refused(f"{name} is in the trash already")
    if not _no_links(path, root):
        raise Refused(f"{name} isn't really in your ROMs folder (a link leads to it)")
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise Refused(f"{name} isn't an ordinary file")
    return File(path, st.st_size, st.st_mtime_ns)


def _trouble(exc: OSError, doing: str) -> Refused:
    """The safe way with any disk error (owner's question still open: refuse): nothing more is touched."""
    log.warning("%s: %s", doing, exc)
    return Refused(f"The disk or card reported a problem, so nothing was changed ({exc.strerror or type(exc).__name__})")


# -- a game's files ------------------------------------------------------------------------------------------------------

def _text(path: str) -> str:
    with open(path, "rb") as f:
        raw = f.read(MAX_LIST + 1)
    if len(raw) > MAX_LIST:
        raise Refused(f"{os.path.basename(path)} is too big for a list of files")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _names(path: str) -> list:
    """The files a list names, as written."""
    ext = os.path.splitext(path)[1].lower()
    text = _text(path)
    out = []
    if ext in (".cue", ".toc"):
        for line in text.splitlines():
            m = re.match(r'\s*(?:FILE|DATAFILE|AUDIOFILE)\s+(?:"([^"]*)"|(\S+))', line, re.I)
            if m:
                out.append(m.group(1) if m.group(1) is not None else m.group(2))
    elif ext == ".gdi":
        for line in text.splitlines()[1:]:          # the first line is the number of tracks
            m = re.match(r'\s*\d+\s+\d+\s+\d+\s+\d+\s+(?:"([^"]+)"|(\S+))', line)
            if m:
                out.append(m.group(1) or m.group(2))
    elif ext == ".m3u":
        out = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    elif ext == ".ccd":                              # names nothing: its .img / .sub have the same name
        stem = os.path.splitext(os.path.basename(path))[0]
        have = {n.casefold(): n for n in os.listdir(os.path.dirname(path))}
        out = [have[(stem + e).casefold()] for e in (".img", ".sub") if (stem + e).casefold() in have]
    return out


def _find(folder: str, name: str) -> str | None:
    """The file `name` (which may be in a sub-folder) under `folder`, any case; None when it isn't there."""
    at = folder
    for part in name.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        direct = os.path.join(at, part)
        if os.path.lexists(direct):
            at = direct
            continue
        try:
            found = next((n for n in os.listdir(at) if n.casefold() == part.casefold()), None)
        except (FileNotFoundError, NotADirectoryError):
            return None
        if found is None:
            return None
        at = os.path.join(at, found)
    return at if at != folder else None


def _escapes(name: str) -> bool:
    n = name.replace("\\", "/")
    return (n.startswith("/") or re.match(r"[A-Za-z]:", n) is not None or "\0" in n
            or any(p == ".." for p in n.split("/")))


def members(path: str, root: str, left: list | None = None, _seen=None, _depth: int = 0) -> list:
    """Every file of the game `path`, itself last, data before lists. `left` gets what a list names but stays."""
    left = [] if left is None else left
    seen = set() if _seen is None else _seen
    key = os.path.normcase(os.path.abspath(path))
    if key in seen:
        return []
    seen.add(key)
    out = []
    if os.path.splitext(path)[1].lower() in LISTS:
        if _depth > 3:
            raise Refused("These lists of discs name each other too deeply")
        for name in _names(path):
            if _escapes(name):
                left.append(f"{name}: outside this game's folder")
                continue
            found = _find(os.path.dirname(path), name)
            if found is None:
                left.append(f"{name}: not found")
                continue
            if not os.path.isfile(found) or os.path.islink(found) or not _no_links(found, root):
                left.append(f"{name}: not an ordinary file in this folder")
                continue
            out += members(found, root, left, seen, _depth + 1)
            if len(seen) > MAX_FILES:
                raise Refused("This game has too many files")
    out.append(path)
    return out


def _lists_beside(files: list) -> list:
    """Other list files in the same folders (hidden games, discs no shelf shows ...)."""
    mine = {os.path.normcase(os.path.abspath(p)) for p in files}
    out = []
    for folder in sorted({os.path.dirname(p) for p in files}):
        for up in (folder, os.path.dirname(folder)):
            try:
                names = os.listdir(up)
            except OSError:
                continue
            out += [os.path.join(up, n) for n in names if os.path.splitext(n)[1].lower() in LISTS
                    and os.path.normcase(os.path.abspath(os.path.join(up, n))) not in mine]
    return list(dict.fromkeys(out))


def plan(path, roots, others=()) -> Plan:
    """What taking the game at `path` out would move. `others`: the paths of the other games (files they use refuse)."""
    path = os.path.abspath(str(path))
    root = root_of(path, roots)
    if root is None:
        raise Refused("This game isn't in your ROMs folder")
    try:
        p = Plan(root, main=path)
        names = members(path, root, p.left)
        p.files = [_checked(n, root) for n in names]
        mine = {os.path.normcase(os.path.abspath(n)): n for n in names}
        # another game, or another list of discs, that uses one of these files
        rivals = [str(o) for o in others if os.path.normcase(os.path.abspath(str(o))) != os.path.normcase(path)]
        for rival in rivals + _lists_beside(names):
            rkey = os.path.normcase(os.path.abspath(rival))
            if rkey in mine and rival in rivals and os.path.splitext(path)[1].lower() != ".m3u":
                raise Refused(f"{os.path.basename(mine[rkey])} is a game of its own")
            if os.path.splitext(rival)[1].lower() not in LISTS or rkey in mine or not os.path.isfile(rival):
                continue
            try:
                theirs = members(os.path.abspath(rival), root)
            except Refused as exc:
                raise Refused(f"{os.path.basename(rival)} can't be read, and may need these files") from exc
            for t in theirs:
                if os.path.normcase(os.path.abspath(t)) in mine:
                    raise Refused(f"{os.path.basename(t)} is also used by {os.path.basename(rival)}")
        return p
    except OSError as exc:
        raise _trouble(exc, "plan") from exc


# -- the trash -----------------------------------------------------------------------------------------------------------

def _trash_dir(root: str, make: bool = False) -> str:
    d = os.path.join(root, TRASH)
    old = os.path.join(root, OLD_TRASH)
    if not os.path.lexists(d) and os.path.lexists(old) and stat.S_ISDIR(os.lstat(old).st_mode) and _no_links(old, root):
        try:
            os.rename(old, d)                       # (the trash from before the rename: one rename, everything in it as it was)
        except OSError:
            pass                                    # (can't be renamed now: its games wait there, shown once it can)
    if make and not os.path.lexists(d):
        os.mkdir(d)
    if os.path.lexists(d):
        if not stat.S_ISDIR(os.lstat(d).st_mode) or not _no_links(d, root):
            raise Refused("CartShelf's trash folder isn't an ordinary folder")
        nomedia = os.path.join(d, ".nomedia")       # Android's gallery and media scan stay out
        if make and not os.path.lexists(nomedia):
            with open(nomedia, "wb"):
                pass
    return d


def _sync_dir(folder: str) -> None:
    if os.name != "posix":
        return
    try:
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:                                  # some file systems can't: the manifest itself was synced
        pass


def _write(entry: Entry) -> None:
    data = {"version": 1, "state": entry.state, "title": entry.title, "system": entry.system, "key": entry.key,
            "when": entry.when, "items": entry.items}
    path = os.path.join(entry.folder, "manifest.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    safe_fs.replace(tmp, path)
    _sync_dir(entry.folder)


def _valid(item) -> bool:
    if not isinstance(item, dict):
        return False
    src, dst = item.get("from"), item.get("to")
    if not isinstance(src, str) or not isinstance(dst, str) or not re.fullmatch(r"files/\d{4}\.trashed", dst):
        return False
    parts = src.split("/")
    return (len(parts) >= 2 and not _escapes(src) and all(p not in ("", ".", "..") for p in parts) and parts[0] not in (TRASH, OLD_TRASH)
            and "\\" not in src and isinstance(item.get("size"), int) and isinstance(item.get("mtime_ns"), int))


def _read(root: str, ident: str) -> Entry:
    e = Entry(root, ident, title=ident, problem="unknown")
    try:
        with open(os.path.join(e.folder, "manifest.json"), encoding="utf-8") as f:
            d = json.load(f)
        items = d["items"]
        if not items or not all(_valid(i) for i in items) or len({i["to"] for i in items}) != len(items):
            raise ValueError("items")
        e.title, e.system, e.key = str(d.get("title") or ident), str(d.get("system") or ""), str(d.get("key") or "")
        e.when, e.state, e.items, e.problem = float(d.get("when") or 0), str(d["state"]), items, ""
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("trash entry %s has no readable record: %s", ident, exc)
    e.size = 0
    try:
        for f in os.scandir(os.path.join(e.folder, "files")):
            if f.is_file(follow_symlinks=False):
                e.size += f.stat(follow_symlinks=False).st_size
    except OSError:
        pass
    if not e.problem and not all(os.path.lexists(os.path.join(e.folder, i["to"])) for i in e.items):
        e.problem = "partly"
    return e


def _ids(root: str) -> list:
    try:
        d = _trash_dir(root)
        return sorted(x.name for x in os.scandir(d) if x.is_dir(follow_symlinks=False)
                      and _no_links(os.path.join(d, x.name), root))
    except FileNotFoundError:
        return []


def entries(roots) -> list:
    """Every trashed game in these ROMs folders, newest first."""
    out = []
    for root in roots:
        root = os.path.abspath(str(root))
        try:
            out += [_read(root, i) for i in _ids(root)]
        except (OSError, Refused) as exc:
            log.warning("trash in %s not read: %s", root, exc)
    return sorted(out, key=lambda e: (-e.when, e.id))


def _device(path: str) -> int:
    return os.lstat(path).st_dev


def _rename(src: str, dst: str) -> None:
    """os.rename that never replaces anything (on Linux it would)."""
    if os.path.lexists(dst):
        raise FileExistsError(17, "there is a file already", dst)
    os.rename(src, dst)


def to_trash(p: Plan, title: str, system: str = "", key: str = "", now: float | None = None) -> Entry:
    """Move the plan's files into the trash, all or none. Refused = nothing changed."""
    if not p.files:
        raise Refused("There is nothing to move")
    root = p.root
    try:
        trash = _trash_dir(root, make=True)
        home = _device(trash)
        for f in p.files:                            # all still what plan() saw, all on this disk
            now_f = _checked(f.path, root)
            if (now_f.size, now_f.mtime_ns) != (f.size, f.mtime_ns):
                raise Refused(f"{os.path.basename(f.path)} changed in the meantime; please try again")
            if _device(f.path) != home:
                raise Refused("This game is on another disk than your ROMs folder")
        stamp = time.time() if now is None else now
        base = time.strftime("%Y%m%d-%H%M%S", time.localtime(stamp))
        for n in range(1000):
            entry = Entry(root, f"{base}-{n:03}", title, system, key, stamp, "moving")
            try:
                os.mkdir(entry.folder)
                break
            except FileExistsError:
                continue
        else:
            raise Refused("The trash is full of games from this very second; please try again")
        entry.items = [{"from": p.relative(f), "to": f"files/{i:04}.trashed", "size": f.size, "mtime_ns": f.mtime_ns}
                       for i, f in enumerate(p.files, 1)]
        entry.size = p.size
        os.mkdir(os.path.join(entry.folder, "files"))
        _write(entry)
    except Refused:
        raise
    except OSError as exc:
        raise _trouble(exc, "to_trash") from exc
    done = []
    try:
        for f, item in zip(p.files, entry.items):
            _rename(f.path, os.path.join(entry.folder, item["to"]))
            done.append((f.path, os.path.join(entry.folder, item["to"])))
        entry.state = "trash"
        _write(entry)
    except OSError as exc:
        _undo(done, entry)
        raise _trouble(exc, "to_trash: undone") from exc
    log.info("trash: %s (%d files, %d bytes) -> %s", title, len(p.files), p.size, entry.id)
    return entry


def _undo(done: list, entry: Entry) -> None:
    """Put back what was moved; an entry that can't be undone completely stays "moving" for recover()."""
    ok = True
    for src, dst in reversed(done):
        try:
            _rename(dst, src)
        except OSError as exc:
            ok = False
            log.error("trash: %s not put back: %s", src, exc)
    if ok:
        _remove_empty(entry)


def _remove_empty(entry: Entry) -> None:
    """Take away an entry's folder once no game file is in it (never anything else)."""
    files = os.path.join(entry.folder, "files")
    try:
        if os.path.isdir(files) and os.listdir(files):
            return
        for name in ("manifest.json", "manifest.json.tmp"):
            path = os.path.join(entry.folder, name)
            if os.path.lexists(path):
                os.unlink(path)
        if os.path.isdir(files):
            os.rmdir(files)
        os.rmdir(entry.folder)
    except OSError as exc:
        log.warning("trash: empty entry %s left: %s", entry.id, exc)


def _target(entry: Entry, item: dict, make: bool = False) -> str:
    """Where an item goes back to, checked: inside the ROMs folder, no links, its system's folder exists."""
    parts = item["from"].split("/")
    at = entry.root
    for i, part in enumerate(parts[:-1]):
        at = os.path.join(at, part)
        if not os.path.lexists(at):
            if i == 0:
                raise Refused(f"The folder {part} is gone from your ROMs folder")
            if make:
                os.mkdir(at)
            continue
        if not stat.S_ISDIR(os.lstat(at).st_mode) or not _no_links(at, entry.root):
            raise Refused(f"The folder {part} isn't an ordinary folder any more")
    return os.path.join(at, parts[-1])


def put_back(entry: Entry) -> list:
    """Every file back to where it was, all or none, never over anything. The paths."""
    e = _read(entry.root, entry.id)
    if e.problem or e.state != "trash":
        raise Refused("Some of this game's files are missing from the trash" if e.problem == "partly"
                      else "CartShelf can't tell where these files came from")
    moves = []
    try:
        if not _no_links(e.folder, e.root):
            raise Refused("CartShelf's trash folder isn't an ordinary folder")
        for item in e.items:
            src, dst = os.path.join(e.folder, item["to"]), _target(e, item)
            st = os.lstat(src)
            if not stat.S_ISREG(st.st_mode) or st.st_size != item["size"]:
                raise Refused("A file in the trash isn't what was put there")
            if os.path.lexists(dst) or (os.path.isdir(os.path.dirname(dst)) and any(
                    n.casefold() == os.path.basename(dst).casefold() for n in os.listdir(os.path.dirname(dst)))):
                raise Refused(f"There is already a file called {os.path.basename(dst)}")
            moves.append((src, dst, item))
        e.state = "restoring"
        _write(e)
    except Refused:
        raise
    except OSError as exc:
        raise _trouble(exc, "put_back") from exc
    done = []
    try:
        for src, dst, item in moves:
            _target(e, item, make=True)
            _rename(src, dst)
            done.append((src, dst))
    except (OSError, Refused) as exc:
        ok = True
        for src, dst in reversed(done):
            try:
                _rename(dst, src)
            except OSError as again:
                ok = False
                log.error("trash: %s not taken back: %s", dst, again)
        if ok:
            e.state = "trash"
            try:
                _write(e)
            except OSError:
                pass                                 # recover() tidies it up
        if isinstance(exc, Refused):
            raise
        raise _trouble(exc, "put_back: undone") from exc
    _remove_empty(e)
    log.info("trash: %s put back (%d files)", e.title, len(done))
    return [dst for _, dst, _ in moves]


def delete_entry(entry: Entry) -> int:
    """Delete one trashed game for good; bytes freed. Touches only plain files directly in its own trash folder."""
    e = _read(entry.root, entry.id)
    freed = 0
    try:
        files = os.path.join(e.folder, "files")
        if not _no_links(e.folder, e.root) or (os.path.lexists(files) and not _no_links(files, e.root)):
            raise Refused("CartShelf's trash folder isn't an ordinary folder")
        found = list(os.scandir(files)) if os.path.isdir(files) else []
        for f in found:                              # look at everything before the first one goes
            if not f.is_file(follow_symlinks=False) or f.is_symlink():
                raise Refused("There is something in the trash CartShelf didn't put there, so it was left alone")
        if not e.problem or e.problem == "partly":
            e.state = "deleting"
            _write(e)
        for f in sorted(found, key=lambda f: f.name):
            size = f.stat(follow_symlinks=False).st_size
            os.unlink(f.path)
            freed += size
        _remove_empty(e)
    except Refused:
        raise
    except OSError as exc:
        log.warning("delete_entry: %s", exc)
        raise Refused(f"Not everything could be deleted ({exc.strerror or type(exc).__name__}); the rest is still in "
                      "the trash") from exc
    log.info("trash: %s deleted for good (%d bytes)", e.title, freed)
    return freed


def empty(roots) -> tuple:
    """Delete every trashed game for good: (games, bytes, [what was left and why]). Entries with no readable record stay."""
    n = freed = 0
    left = []
    for e in entries(roots):
        if e.problem == "unknown":
            left.append(f"{e.id}: CartShelf can't tell what it is")
            continue
        try:
            freed += delete_entry(e)
            n += 1
        except Refused as exc:
            left.append(f"{e.title}: {exc}")
    return n, freed, left


def recover(roots) -> int:
    """At the start and before using the trash: undo moves that were stopped half-way. How many were undone. Never deletes a
    game's file and never moves one over another: what can't be undone stays in the trash and shows as "partly"."""
    undone = 0
    for root in roots:
        root = os.path.abspath(str(root))
        try:
            ids = _ids(root)
        except (OSError, Refused) as exc:
            log.warning("trash in %s not checked: %s", root, exc)
            continue
        for ident in ids:
            e = _read(root, ident)
            if e.problem == "unknown" or e.state not in ("moving", "restoring", "deleting"):
                continue
            try:
                if e.state == "deleting":            # stopped before its first file: an ordinary entry again
                    if not e.problem:
                        e.state = "trash"
                        _write(e)
                    continue
                undone += _recover_one(e)
            except (OSError, Refused) as exc:
                log.warning("trash entry %s not undone: %s", ident, exc)
    return undone


def _recover_one(e: Entry) -> int:
    """A stopped move goes back to the shelf; a stopped put-back goes back to the trash."""
    clean = True
    for item in e.items:
        inside, home = os.path.join(e.folder, item["to"]), _target(e, item)
        if e.state == "moving" and os.path.lexists(inside):
            if os.path.lexists(home):
                clean = False                        # something new is there: ours stays in the trash
            else:
                _target(e, item, make=True)
                _rename(inside, home)
        elif e.state == "restoring" and os.path.lexists(home) and not os.path.lexists(inside):
            st = os.lstat(home)
            if stat.S_ISREG(st.st_mode) and (st.st_size, st.st_mtime_ns) == (item["size"], item["mtime_ns"]) \
                    and _no_links(home, e.root):
                _rename(home, inside)
            else:
                clean = False
    if e.state == "moving" and clean:
        _remove_empty(e)
    else:
        e.state = "trash"
        _write(e)
    log.info("trash: a stopped %s of %s was undone%s", "move" if e.state != "trash" or clean else "put-back", e.title,
             "" if clean else " as far as possible")
    return 1


# -- the PC: Windows' Recycle Bin ----------------------------------------------------------------------------------------

class _Windows:
    """The few Windows calls (tests use a stand-in)."""

    def fixed_drive(self, path: str) -> bool:
        import ctypes
        drive = os.path.splitdrive(os.path.abspath(path))[0]
        return bool(drive) and not drive.startswith("\\\\") and ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == 3

    def bin_limit(self, path: str):
        """(recycling is on, largest size in bytes or None) for the drive, from Windows' own settings."""
        import ctypes
        import winreg
        drive = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
        buf = ctypes.create_unicode_buffer(64)
        if not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(drive, buf, 64):
            return False, 0
        guid = buf.value[buf.value.index("{"):buf.value.index("}") + 1]
        base = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + "\\Volume\\" + guid) as k:
                nuke = winreg.QueryValueEx(k, "NukeOnDelete")[0]
                try:
                    limit = winreg.QueryValueEx(k, "MaxCapacity")[0] * 1024 * 1024
                except OSError:
                    limit = None
                return not nuke, limit
        except OSError:
            return True, None                        # never changed by the user: Windows' defaults

    def delete(self, paths: list) -> bool:
        """SHFileOperationW with undo. Not silent: if Windows would delete for good after all, IT asks (WANTNUKEWARNING)."""
        import ctypes
        from ctypes import wintypes

        class Op(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
                        ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
        joined = ctypes.create_unicode_buffer("\0".join(os.path.abspath(p) for p in paths) + "\0\0")
        flags = 0x40 | 0x10 | 0x4000                 # ALLOWUNDO | NOCONFIRMATION | WANTNUKEWARNING
        op = Op(None, 3, ctypes.cast(joined, ctypes.c_void_p), None, flags, False, None, None)
        return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted


def recycle(p: Plan, api=None) -> None:
    """Move the plan's files to Windows' Recycle Bin, or Refused. Never a permanent delete (owner, 2026-11-23)."""
    if api is None:
        if sys.platform != "win32":
            raise Refused("Only Windows has a Recycle Bin")
        api = _Windows()
    if not p.files:
        raise Refused("There is nothing to move")
    try:
        for f in p.files:
            now_f = _checked(f.path, p.root)
            if (now_f.size, now_f.mtime_ns) != (f.size, f.mtime_ns):
                raise Refused(f"{os.path.basename(f.path)} changed in the meantime; please try again")
            real = os.path.realpath(f.path)
            if not api.fixed_drive(real):
                raise Refused("Windows has no Recycle Bin for this drive, so nothing was moved")
            on, limit = api.bin_limit(real)
            if not on or (limit is not None and p.size > limit):
                raise Refused("Windows' Recycle Bin is off or too small for this game, so nothing was moved")
        ok = api.delete([f.path for f in p.files])
        still = [f for f in p.files if os.path.lexists(f.path)]
    except Refused:
        raise
    except OSError as exc:
        raise _trouble(exc, "recycle") from exc
    if not ok or still:
        if still and len(still) < len(p.files):
            raise Refused(f"Windows moved only a part: {len(still)} of {len(p.files)} files are still there. The others are "
                          "in the Recycle Bin")
        raise Refused("Windows didn't move the files, so they are still in your ROMs folder")
    log.info("recycle bin: %s (%d files, %d bytes)", os.path.basename(p.main), len(p.files), p.size)
