"""The drop folder (owner, 2026-12-15): friends copy games over File sharing into ONE folder, "Drop games here", and the
handheld puts each on the right shelf by itself. No Helper app, no system folders to match.

/userdata/Drop games here (beside roms/, so it is in the share too; samba_drop.py also shares it on its own). Every few
seconds (POLL_S) CartShelf looks at the folder; a file still being copied (it changed in the last SETTLE_S seconds, or
Samba still has it open) is left for the next look. Each game is identified by rom_sniff.guess (extension, then header
bytes, discs, zips) and MOVED (a rename on the same card: nothing copied, nothing deleted) into roms/<system>/:
  * a .cue / .gdi / .m3u moves with the files it names; a dropped folder that holds one game (a disc in tracks) moves
    whole; a folder named like a system ("gba", "Genesis") says what its files are; other folders are looked into.
  * BIOS files go to bios/ only when their MD5 is in Knulli's own BIOS list (bios_table: read live, nothing shipped).
  * a name already on the shelf: the same file stays here ("already on the shelf"), a different one gets " (2)".
  * can't tell (a .bin with no header, an .iso that isn't PS1 / PSP...): asked on the handheld (drop_ask.py), the likeliest
    system first; until then it stays here. Not a game, another console's game: stays here, with a line saying why.
Nothing is ever deleted; only folders this emptied are removed. Every move and every file left gets a line in
"What happened.txt" in the folder (newest last, the last LOG_LINES kept). The work runs on a thread at low priority and
never while a game runs; the shelf rescans quietly afterwards and a note says what was added.
State in <data>/drop_folder.json: the questions waiting, and the files already reported (so a file left here is
reported once, until it changes).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
from pathlib import Path

from . import port_files, rom_sniff, safe_fs

log = logging.getLogger(__name__)

FOLDER = "Drop games here"
LOG = "What happened.txt"
STATE = "drop_folder.json"
POLL_S, SETTLE_S, SNOOZE_S = 5.0, 8.0, 600.0
LOG_LINES, MAX_DEPTH = 300, 3
BIOS_MAX = 16 * 1024 * 1024
# Knulli's / Batocera's BIOS check lists (2026-12-15: /usr/bin/knulli-systems, Python, 591 md5 / file entries): {"md5": "...", "file": "bios/..."} entries. Read live.
BIOS_LISTS = ("/usr/bin/knulli-systems", "/usr/bin/batocera-systems", "/usr/share/batocera/batocera-systems",
              "/usr/share/knulli/batocera-systems")
HEADER = ("Drop any games in this folder: CartShelf puts each one on the right shelf by itself.",
          "Nothing is ever deleted. Files left here are safe to move or delete yourself.", "")


def folder_for(cfg) -> Path:
    return Path(cfg.roms_dir).parent / FOLDER


def ensure(folder: Path) -> bool:
    """The folder and its note, made if missing. False when they can't be (a read-only card)."""
    try:
        folder.mkdir(exist_ok=True)
        note = folder / LOG
        if not note.exists():
            note.write_bytes("\r\n".join(HEADER).encode("utf-8") + b"\r\n")
        return True
    except OSError as exc:
        log.warning("drop folder: %s", exc)
        return False


# -- what is in the folder --------------------------------------------------------------------------------------------

class Unit:
    """One game's files (or one file left alone): `top` = what moves (a file, or a folder kept whole)."""
    __slots__ = ("top", "files", "main", "hint", "whole")

    def __init__(self, top: Path, files: list, main: Path, hint: str = "", whole: bool = False):
        self.top, self.files, self.main, self.hint, self.whole = top, files, main, hint, whole

    def rel(self, base: Path) -> str:
        return self.top.relative_to(base).as_posix()

    def sig(self) -> list:
        out = []
        for f in self.files:
            try:
                st = f.stat()
                out.append([f.name, st.st_size, int(st.st_mtime)])
            except OSError:
                out.append([f.name, -1, 0])
        return out


def _skip(name: str) -> bool:
    low = name.lower()
    return low in rom_sniff.JUNK or name.startswith(("._", ".")) or low.endswith((".part", ".tmp", ".crdownload"))


def units(folder: Path, hint: str = "", depth: int = 0) -> list:
    """The units in a folder: track lists claim their files; sub-folders by the rules in the docstring."""
    try:
        items = sorted(os.scandir(folder), key=lambda e: e.name.casefold())
    except OSError:
        return []
    files = [Path(e.path) for e in items if not _skip(e.name) and e.is_file(follow_symlinks=False)]
    dirs = [Path(e.path) for e in items if not _skip(e.name) and e.is_dir(follow_symlinks=False)]
    out, claimed = [], set()
    by_name = {f.name.casefold(): f for f in files}
    for f in files:
        if rom_sniff.ext_of(f.name) in rom_sniff.TRACKS:
            parts = []
            for p in rom_sniff.parts_of(f):
                full = (folder / p.replace("\\", "/"))
                hit = by_name.get(p.casefold()) if "/" not in p and "\\" not in p else (full if full.is_file() else None)
                if hit is not None and hit != f:
                    parts.append(hit)
            if parts or rom_sniff.ext_of(f.name) != ".m3u":
                claimed.update(parts)
                out.append(Unit(f, [f] + parts, f, hint))
    for u in list(out):                       # an .m3u's discs are .cue files: their tracks come along
        if rom_sniff.ext_of(u.main.name) == ".m3u":
            for other in [o for o in out if o is not u and o.main in u.files]:
                u.files += [x for x in other.files if x not in u.files]
                out.remove(other)
    for f in files:
        if f not in claimed and not any(f is u.main or f == u.main for u in out):
            out.append(Unit(f, [f], f, hint))
    for d in dirs:
        named = rom_sniff.FOLDER_ALIASES.get(d.name.lower().replace(" ", ""), "")
        if named:
            out += units(d, named, depth + 1)
            continue
        if depth >= MAX_DEPTH:
            continue
        inner = units(d, hint, depth + 1)
        games = [u for u in inner if not rom_sniff.guess(u.main, hint).not_game]
        if len(games) == 1 and all(u.top.parent == d for u in inner) and len(games[0].files) > 1:
            every = [Path(r) / n for r, _, ns in os.walk(d) for n in ns]
            out.append(Unit(d, every, games[0].main, hint, whole=True))     # one disc game in its own folder: moves whole
        else:
            out += inner
    return out


def open_by_samba() -> set:
    """Files smbd has open right now (Linux /proc), so a copy in progress is never moved."""
    held = set()
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return held
    for pid in pids:
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() != "smbd":
                    continue
            for fd in os.listdir(f"/proc/{pid}/fd"):
                try:
                    held.add(os.readlink(f"/proc/{pid}/fd/{fd}"))
                except OSError:
                    pass
        except OSError:
            continue
    return held


def settled(u: Unit, now: float, held: set) -> bool:
    for f in u.files:
        try:
            st = f.stat()
        except OSError:
            return False
        if now - st.st_mtime < SETTLE_S or str(f) in held:
            return False
    return True


# -- BIOS --------------------------------------------------------------------------------------------------------------

_BIOS_ENTRY = re.compile(r"""\{[^{}]*?["']md5["']\s*:\s*["']([0-9a-fA-F]{32})["'][^{}]*?["']file["']\s*:\s*["'](bios/[^"']+)["'][^{}]*\}"""
                         r"""|\{[^{}]*?["']file["']\s*:\s*["'](bios/[^"']+)["'][^{}]*?["']md5["']\s*:\s*["']([0-9a-fA-F]{32})["'][^{}]*\}""")


def bios_table(paths=BIOS_LISTS) -> dict:
    """MD5 -> path below /userdata (bios/...), from the device's own list; {} when there is none."""
    out = {}
    for p in paths:
        try:
            text = Path(p).read_text("utf-8", "replace")
        except OSError:
            continue
        for m in _BIOS_ENTRY.finditer(text):
            md5, file = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
            out.setdefault(md5.lower(), file)
    return out


def _digest(path: Path, kind: str = "md5") -> str:
    h = hashlib.new(kind)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# -- moving ------------------------------------------------------------------------------------------------------------

def _same(a: Path, b: Path) -> bool:
    try:
        if a.is_dir() or b.is_dir():
            return False
        return a.stat().st_size == b.stat().st_size and _digest(a, "sha1") == _digest(b, "sha1")
    except OSError:
        return False


def _free_name(dest: Path) -> Path:
    stem, ext = (dest.name, "") if dest.is_dir() else (dest.name[: -len(rom_sniff.ext_of(dest.name)) or None], rom_sniff.ext_of(dest.name))
    for n in range(2, 100):
        cand = dest.with_name(f"{stem} ({n}){ext}")
        if not cand.exists():
            return cand
    raise OSError("no free name")


def move(u: Unit, base: Path, target_dir: Path) -> tuple:
    """Moves the unit into target_dir. ("moved", where) / ("same", where) / ("clash", where) / ("failed", why)."""
    target_dir.mkdir(parents=True, exist_ok=True)
    if u.whole or len(u.files) == 1:
        dest = target_dir / u.top.name
        if dest.exists():
            if _same(u.top, dest):
                return "same", dest
            dest = _free_name(dest)
        try:
            os.rename(u.top, dest)
        except OSError as exc:
            return "failed", str(exc)
        _tidy(u.top.parent, base)
        return "moved", dest
    # a track list and its files: where they are below the list's folder stays the same
    root = u.main.parent
    pairs = [(f, target_dir / f.relative_to(root)) for f in u.files]
    if any(d.exists() for _, d in pairs):
        if all(d.exists() and _same(f, d) for f, d in pairs):
            return "same", target_dir / u.main.name
        return "clash", target_dir / u.main.name
    done = []
    for f, d in pairs:
        try:
            d.parent.mkdir(parents=True, exist_ok=True)
            os.rename(f, d)
            done.append((f, d))
        except OSError as exc:
            for back_from, back_to in reversed([(d2, f2) for f2, d2 in done]):     # put back what moved: all or nothing
                try:
                    os.rename(back_from, back_to)
                except OSError:
                    pass
            return "failed", str(exc)
    for f, _ in pairs:
        _tidy(f.parent, base)
    return "moved", target_dir / u.main.name


def _tidy(folder: Path, base: Path) -> None:
    """Removes the folders this emptied (only empty ones, never the drop folder itself)."""
    while folder != base and base in folder.parents:
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


# -- one look at the folder --------------------------------------------------------------------------------------------

def _shelf(sid: str) -> str:
    from .systems import BY_ID
    s = BY_ID.get(sid)
    return f"{s.name} shelf (roms/{sid})" if s else f"roms/{sid}"


def title_of(name: str) -> str:
    stem = name[: -len(rom_sniff.ext_of(name))] if rom_sniff.ext_of(name) else name
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", stem).strip() or stem


class Result:
    def __init__(self):
        self.added, self.asks, self.lines, self.later, self.leftover = [], [], [], False, {}
        self.ports = []                 # ports that got a game file they lacked


def look(base: Path, roms: Path, state: dict, now: float, answers: dict | None = None, bios: dict | None = None,
         held: set | None = None, waiting=None) -> Result:
    """One pass over the drop folder. answers = {rel: system or ""} from the handheld's question. waiting = the port whose files the
    user was just shown how to add (port_files.claim): a new file it lacks goes there, not to a shelf."""
    res, answers = Result(), answers or {}
    told = state.setdefault("told", {})
    pending = {p["rel"]: p for p in state.get("pending", [])}
    held = open_by_samba() if held is None else held
    alive = set()
    for u in units(base):
        rel = u.rel(base)
        alive.add(rel)
        if not settled(u, now, held):
            res.later = True
            continue
        sig = u.sig()
        if rel in answers:
            sid = answers.pop(rel)
            pending.pop(rel, None)
            if not sid:
                told[rel] = sig
                res.lines.append(f"{u.top.name}  left here (you said it isn't a game)")
                continue
            _place(u, base, roms, sid, rel, res, told, sig)
            continue
        if told.get(rel) == sig or (rel in pending and pending[rel].get("sig") == sig):
            continue
        port = port_files.claim(waiting, u.top.name, roms) if len(u.files) == 1 and not u.whole else None
        if port is not None:
            kind, where = move(u, base, port[0])
            if kind == "moved":
                res.ports.append(port[1])
                res.lines.append(f"{u.top.name}  -> {port[1]} (a port's game file)")
            else:
                told[rel] = sig
                res.lines.append(f"{u.top.name}  couldn't be moved to {port[1]} ({where}): left here")
            continue
        g = rom_sniff.guess(u.main, u.hint)
        to_bios = _bios_place(u, bios) if bios and len(u.files) == 1 and not g.system else None
        if to_bios is not None:
            dest = roms.parent / to_bios
            if dest.exists():
                told[rel] = sig
                res.lines.append(f"{u.top.name}  a BIOS file that is already in {Path(to_bios).parent.as_posix()}: left here")
                continue
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.rename(u.top, dest)
            except OSError as exc:
                told[rel] = sig
                res.lines.append(f"{u.top.name}  a BIOS file that couldn't be moved ({exc}): left here")
                continue
            res.lines.append(f"{u.top.name}  -> {Path(to_bios).parent.as_posix()} (a BIOS file, checked by its MD5)")
            continue
        if g.system:
            _place(u, base, roms, g.system, rel, res, told, sig)
        elif g.maybe:
            pending[rel] = {"rel": rel, "name": u.top.name, "maybe": g.maybe[:3], "sig": sig}
            res.asks.append(rel)
            names = ", ".join(rom_sniff.name_of(s) for s in g.maybe[:3])
            res.lines.append(f"{u.top.name}  could be {names}: CartShelf asks on the handheld")
        else:
            told[rel] = sig
            why = (f"a {g.other} game: this handheld doesn't play those" if g.other else
                   "not a game: left here" if g.not_game else f"CartShelf can't tell what this is ({g.seen or 'no header'}): left here")
            if g.seen != "junk":
                res.lines.append(f"{u.top.name}  {why}")
    res.leftover = answers                      # answers for files still being copied: kept for the next look
    state["pending"] = [p for r, p in pending.items() if r in alive]
    state["told"] = {r: s for r, s in told.items() if r in alive}
    return res


def _bios_place(u: Unit, bios: dict):
    f = u.main
    try:
        if f.stat().st_size > BIOS_MAX:
            return None
        return bios.get(_digest(f, "md5"))
    except OSError:
        return None


def _place(u, base, roms, sid, rel, res, told, sig) -> None:
    kind, where = move(u, base, roms / sid)
    shelf = _shelf(sid)
    if kind == "moved":
        res.added.append((title_of(u.top.name if not u.whole else u.main.name), sid))
        extra = f", as {where.name}" if where.name != u.top.name else ""
        res.lines.append(f"{u.top.name}  -> {shelf}{extra}")
    else:
        told[rel] = sig
        res.lines.append({"same": f"{u.top.name}  already on the {shelf} (the same file): left here",
                          "clash": f"{u.top.name}  a different game with these file names is already on the {shelf}: left here",
                          }.get(kind, f"{u.top.name}  couldn't be moved ({where}): left here"))


def write_log(base: Path, lines: list, when: float | None = None) -> None:
    if not lines:
        return
    stamp = time.strftime("%d %b %H:%M", time.localtime(when or time.time()))
    note = base / LOG
    try:
        old = note.read_bytes().decode("utf-8", "replace").splitlines() if note.exists() else list(HEADER)
        body = old[len(HEADER):] if old[:2] == list(HEADER[:2]) else old
        body = (body + [f"{stamp}  {ln}" for ln in lines])[-LOG_LINES:]
        tmp = note.with_name(LOG + ".new")
        tmp.write_bytes("\r\n".join(list(HEADER) + body).encode("utf-8") + b"\r\n")
        safe_fs.replace(tmp, note)
    except OSError as exc:
        log.warning("drop folder note: %s", exc)


def take_key(app) -> None:
    """A SteamGridDB key file in the folder (sgdb_art.take_key_file), before the sorting calls it no game."""
    try:
        from . import sgdb_art
    except ImportError:                     # (taken out)
        return
    sgdb_art.take_key_file(app)


# -- the watcher in the app -------------------------------------------------------------------------------------------

class Watcher:
    def __init__(self, base: Path, roms: Path, data_dir: Path):
        self.base, self.roms, self.state_path = base, roms, Path(data_dir) / STATE
        self.state = self._load()
        self.next_look = 0.0
        self.last_sig = None
        self.thread = None
        self.result = None
        self.answers: dict = {}
        self.snooze_until = 0.0
        self.asking = None              # the question menu on screen (drop_ask.py)
        self._bios = None
        self.waiting = None             # (port_files.Need, until): its files may come in here

    def _load(self) -> dict:
        try:
            got = safe_fs.read_json(self.state_path)
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        import json
        try:
            tmp = self.state_path.with_name(STATE + ".new")
            tmp.write_text(json.dumps(self.state, indent=1), "utf-8")
            safe_fs.replace(tmp, self.state_path)
        except OSError as exc:
            log.warning("drop folder state: %s", exc)

    def _top_sig(self):
        try:
            out = []
            for root, dirs, files in os.walk(self.base):
                for n in files:
                    if n == LOG:
                        continue
                    try:
                        st = os.stat(os.path.join(root, n))
                        out.append((root, n, st.st_size, int(st.st_mtime)))
                    except OSError:
                        pass
                if len(out) > 5000:
                    break
            return tuple(sorted(out))
        except OSError:
            return None

    def busy(self) -> bool:
        return self.thread is not None

    def tick(self, app, now: float) -> None:
        if self.thread is not None and not self.thread.is_alive():
            self.thread = None
            self._apply(app)
        if self.thread is not None or getattr(app, "game_running", False) or getattr(app, "playing", None) is not None:
            return
        if now < self.next_look and not self.answers:
            self._maybe_ask(app, now)
            return
        self.next_look = now + POLL_S
        sig = self._top_sig()
        if not sig or (sig == self.last_sig and not self.answers):
            self._maybe_ask(app, now)
            return
        self.last_sig = sig
        take_key(app)
        answers, self.answers = self.answers, {}
        self.thread = threading.Thread(target=self._work, args=(answers,), name="drop-folder", daemon=True)
        self.thread.start()

    def _work(self, answers: dict) -> None:
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)     # (Linux: this thread only)
        except (AttributeError, OSError):
            pass
        try:
            if self._bios is None:
                self._bios = bios_table()
            res = look(self.base, self.roms, self.state, time.time(), answers, self._bios, waiting=self.waiting)
            write_log(self.base, res.lines)
            self._save()
            self.result = res
        except Exception:   # noqa: BLE001 - never take the app down; tried again at the next change
            log.exception("drop folder")
            self.result = None

    def _apply(self, app) -> None:
        res, self.result = self.result, None
        if res is None:
            return
        self.answers.update({r: s for r, s in res.leftover.items() if r not in self.answers})
        if res.later:
            self.last_sig = None              # something was still copying: look again
        for line in res.lines:
            log.info("drop folder: %s", line)
        if res.ports and getattr(app.menu, "files", None) is None:      # (its page says it itself)
            app.notify(f"{res.ports[0]}: your game file is in", 6, whole=True)
        if res.added:
            names = ", ".join(t for t, _ in res.added[:3]) + (f" and {len(res.added) - 3} more" if len(res.added) > 3 else "")
            n = len(res.added)
            app.notify(f"Added {n} game{'s' if n != 1 else ''}: {names}", 6, whole=True)
            if getattr(app, "_quiet", None) is None and getattr(app, "scanning", None) is None:
                app._start_quiet_scan()

    def answer(self, rel: str, sid: str) -> None:
        """The handheld's answer: a system id, or "" = not a game (it stays)."""
        self.answers[rel] = sid
        self.state["pending"] = [p for p in self.state.get("pending", []) if p["rel"] != rel]
        self.next_look = 0.0
        self.last_sig = None

    def _maybe_ask(self, app, now: float) -> None:
        from . import drop_ask
        pending = self.state.get("pending") or []
        if self.asking is not None:
            if app.menu is not self.asking:            # closed without an answer (B): ask again later
                rel = getattr(self.asking, "drop_rel", None)
                self.asking = None
                if any(p["rel"] == rel for p in self.state.get("pending", [])):
                    self.snooze_until = now + SNOOZE_S
            return
        if not pending or now < self.snooze_until or not drop_ask.can_ask(app):
            return
        self.asking = drop_ask.open_question(app, self, pending[0], len(pending))


def start(app):
    """The watcher, on the handheld only (a live Knulli device); None elsewhere."""
    from .menus import knulli_build, on_device
    if not (knulli_build(app) and on_device() and getattr(app.device, "live", False)):
        return None
    base = folder_for(app.cfg)
    if not ensure(base):
        return None
    from . import samba_drop                       # File sharing already on (Never off, or on before CartShelf started)

    def share():
        try:
            samba_drop.apply(app.cfg.data_dir, base)
        except Exception:   # noqa: BLE001 - the folder in "share" still works
            log.exception("drop share")
    threading.Thread(target=share, name="drop-share", daemon=True).start()
    return Watcher(base, Path(app.cfg.roms_dir), Path(app.cfg.data_dir))


def tick(app, now: float) -> None:
    w = app.__dict__.get("drop")
    if w is None:
        if app.__dict__.get("_drop_tried"):
            return
        app._drop_tried = True
        w = app.drop = start(app)
        if w is None:
            return
    w.tick(app, now)
