"""<data_dir>/scan-report.txt after every scan (owner, 2026-11-25: "a log with just their game names and no absolute file paths saved ... so we know if
the new scan works and what it found"). A friend sends it (README: Win+R, %APPDATA%\\RetroShelf). The last 3 are kept (scan-report.txt, -1, -2).  [RENAME-STEP2]

What is in it: CartShelf's version, the date, how long the scan took; per shelf the count and the games (a file's own name, never its folder; a game in
an archive as "archive > game"); the emulators found, with their version when the program says it, and only the KIND of place they are in (Program
Files, Steam, Downloads ...); the Not sure list (name + why); what was left out and why (counts only); which folder-name rules matched (the rule, never
the folder). What is never in it: a path, a drive letter, a folder's name, the user's name. Every line goes through _safe(), which takes out anything
that looks like one, and the tests fail if one gets through.
"""
from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path

log = logging.getLogger(__name__)

NAME = "scan-report.txt"
KEEP = 3
MOST_ARCHIVES = 500                 # archives looked into again for "archive > game" (their name lists only)
_DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:(?=[\\/\s,.;)]|$)|\\\\|%[A-Za-z_()]+%")


def _people() -> list:
    """This PC's user name (and the home folder's name), as they may turn up in text: never written."""
    out = set()
    for v in (os.environ.get("USERNAME"), os.path.basename(os.environ.get("USERPROFILE") or "")):
        if v and len(v) >= 3:
            out.add(v.casefold())
    return sorted(out, key=len, reverse=True)


def _safe(text: str, people: list) -> str:
    """One line of the report: no path, drive, folder or user name gets through. A name with a slash keeps only its last part."""
    text = str(text).replace("\r", " ").replace("\n", " ")
    text = _DRIVE.sub("…", text)
    text = text.replace("\\", "/")
    if "/" in text:
        text = " ".join(part.rsplit("/", 1)[-1] if "/" in part else part for part in text.split(" "))
    low = text.casefold()
    for who in people:
        while who in low:
            i = low.index(who)
            text, low = text[:i] + "(name)" + text[i + len(who):], low[:i] + "(name)" + low[i + len(who):]
    return text


def _shown_name(game) -> str:
    """A ROM: its file's own name; a store game, a game kept as a folder: its title."""
    p = getattr(game, "path", None)
    title = str(game.title).replace("/", "-").replace("\\", "-")      # (a title isn't a path: "A/B Test" stays whole)
    if getattr(game, "uri", "") or p is None:
        return title
    p = Path(p)
    exts = tuple(getattr(game.system, "extensions", ()) or ())
    return p.name if p.suffix.lower() in exts or p.suffix.lower() in (".zip", ".7z", ".rar", ".cue", ".m3u", ".iso") else title


def _inside(path: Path, looked: list) -> str:
    """The game an archive holds ("" = can't tell), from its name list only; not for one that is a link or only in the cloud."""
    from . import disc_look, rom_places
    if looked[0] >= MOST_ARCHIVES or rom_places._left(path):
        return ""
    looked[0] += 1
    ext = path.suffix.lower()
    names = (disc_look.zip_names if ext == ".zip" else disc_look.rar_names if ext == ".rar" else disc_look.sevenz_names)(path)
    sid = rom_places._zip_holds(names)
    if sid is None:
        return ""
    exts = rom_places._systems()[sid].extensions
    games = [n.replace("\\", "/").rsplit("/", 1)[-1] for n in names if os.path.splitext(n)[1].lower() in exts]
    return games[0] + (f" (+{len(games) - 1})" if len(games) > 1 else "") if games else ""


# -- emulators: the kind of place, never the place ------------------------------------------------------------------------------------------------------

def place_kind(path, env=None) -> str:
    """Where a program is, as a kind: "Program Files", "installed for this user", "Steam", "Downloads", "Desktop", "Documents", "EmuDeck",
    "a folder of its own". Never the path."""
    env = {k.upper(): v for k, v in (os.environ if env is None else env).items()}      # (Windows' names: any case)
    p = os.path.normcase(os.path.normpath(str(path)))

    def under(*parts) -> bool:
        base = os.path.join(*parts) if all(parts) else ""
        return bool(base) and p.startswith(os.path.normcase(os.path.normpath(base)) + os.sep)
    if "\\steamapps\\common\\" in p.replace("/", "\\"):
        return "Steam"
    if under(env.get("APPDATA"), "EmuDeck"):
        return "EmuDeck"
    if under(env.get("PROGRAMFILES")) or under(env.get("PROGRAMFILES(X86)")) or under(env.get("PROGRAMW6432")):
        return "Program Files"
    if under(env.get("LOCALAPPDATA"), "Programs") or under(env.get("LOCALAPPDATA")) or under(env.get("APPDATA")):
        return "installed for this user"
    for kind in ("Downloads", "Desktop", "Documents"):
        if under(env.get("USERPROFILE"), kind):
            return kind
    if under(env.get("USERPROFILE")):
        return "the user's folder"
    return "a folder of its own"


def version_of(path) -> str:
    """A program's own version (its file version resource, read as Explorer's Properties shows it); "" = it says none, or not Windows."""
    if os.name != "nt":
        return ""
    import ctypes
    from ctypes import wintypes
    try:
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(str(path), None)
        if not size or size > 1 << 22:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(str(path), 0, size, buf):
            return ""
        ptr, n = ctypes.c_void_p(), wintypes.UINT()
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(n)) or n.value < 52:
            return ""
        fixed = ctypes.string_at(ptr.value, 52)
        if int.from_bytes(fixed[0:4], "little") != 0xFEEF04BD:
            return ""
        ms, ls = int.from_bytes(fixed[8:12], "little"), int.from_bytes(fixed[12:16], "little")
        parts = [ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF]
        while len(parts) > 2 and parts[-1] == 0:
            parts.pop()
        return ".".join(str(x) for x in parts) if any(parts) else ""
    except (OSError, AttributeError, ValueError):
        return ""


def _emulators(data_dir) -> list:
    """Lines: the emulators the search found (kind of place, version), then the ones the user chose in emulators.json (by name only)."""
    from . import emulator_list, emulator_places
    out = []
    ix = emulator_places._index[0]
    if ix is None:
        out.append("  the search for emulators is off on this PC" if not emulator_places.allowed() else "  not looked for yet")
    else:
        found = {k: list(v) for k, v in list(ix.found.items())}
        names = {e.id: e.name for e in emulator_list.EMULATORS} if hasattr(emulator_list, "EMULATORS") else {}
        for eid in sorted(found, key=lambda k: names.get(k, k).casefold()):
            for p in found[eid][:3]:
                v = version_of(p)
                out.append(f"  {names.get(eid, eid)}{' ' + v if v else ''}: {place_kind(p)}")
        if not found:
            out.append("  none found")
        if not ix.done:
            out.append("  (the search was still going on)")
    try:
        import json
        chosen = json.loads((Path(data_dir) / "emulators.json").read_text(encoding="utf-8-sig")).get("emulators") or {}
    except (OSError, ValueError, AttributeError):
        chosen = {}
    for name in sorted(chosen) if isinstance(chosen, dict) else []:
        out.append(f"  {name}: the user's choice")
    return out


# -- the report --------------------------------------------------------------------------------------------------------------------------------------

GAMES = "scan-report-games.json"   # the last report's games ("System: name", as safe as the report's lines): what is new or gone since
MOST_CHANGES = 50                  # lines of new / gone games; the rest as a count


def text(library: dict, seconds: float, data_dir, version: str | None = None, when: float | None = None, before: list | None = None,
         games_out: list | None = None) -> str:
    """The report. `before`: the last report's games (None = there was none); `games_out`: given a list, this report's games are put in it."""
    from .. import __version__
    from . import rom_places
    people = _people()
    seen = rom_places.SEEN
    lines = [f"CartShelf {version or __version__} - scan report", time.strftime("%Y-%m-%d %H:%M", time.localtime(when)),
             f"The scan took {seconds:.1f} s.", ""]
    total = sum(len(v) for v in library.values())
    lines.append(f"Games: {total} on {sum(1 for v in library.values() if v)} shelves")
    since = len(lines)                                     # (the "Since the last scan" lines go here, once every game is known)
    found = []
    looked = [0]
    for sid in sorted(library, key=lambda k: (library[k][0].system.name if library[k] else k).casefold()):
        games = library[sid]
        if not games:
            continue
        lines += ["", f"{games[0].system.name} ({sid}): {len(games)}"]
        for g in sorted(games, key=lambda g: _shown_name(g).casefold()):
            name = _shown_name(g)
            p = Path(getattr(g, "path", "") or "")
            if not getattr(g, "uri", "") and p.suffix.lower() in (".zip", ".rar", ".7z"):
                held = _inside(p, looked)
                name = f"{name} > {held}" if held else name
            lines.append(f"  {name}")
            found.append(_safe(f"{games[0].system.name}: {name}", people))
    lines[since:since] = _changes(before, found)
    if games_out is not None:
        games_out[:] = found
    lines += ["", f"Not sure: {len(seen.get('unsure') or [])} (on no shelf: say what they are in Games & Library > ROM folder > More folders > Not sure)"]
    for entry in seen.get("unsure") or []:
        p, why = Path(entry[0]), entry[3]
        lines.append(f"  {p.name}: {why}")
    lines += ["", "Left out:",
              f"  not games (installers, films ...): {seen.get('not_games', 0)}",
              f"  not opened (links, hidden, only in the cloud): {seen.get('away', 0)}",
              f"  folders it may not look into: {seen.get('denied', 0)}",
              f"  time cap reached ({rom_places.MOST_S:.0f} s), the rest next time: {'yes' if seen.get('late') else 'no'}"]
    rules = seen.get("rules") or {}
    lines += ["", "Folder-name rules that matched (the rule, how many folders):"]
    lines += [f"  {rule}: {n}" for rule, n in sorted(rules.items())] or ["  none"]
    lines += ["", "Emulators:"] + _emulators(data_dir)
    return "\n".join(_safe(line, people) for line in lines) + "\n"


def _changes(before: list | None, now: list) -> list:
    """The report's "Since the last scan" lines."""
    if before is None:
        return ["", "Since the last scan: this is the first report."]
    old, new = set(before), set(now)
    added, gone = [g for g in now if g not in old], sorted(old - new, key=str.casefold)
    if not added and not gone:
        return ["", "Since the last scan: nothing new, nothing gone."]
    out = ["", f"Since the last scan: {len(added)} new, {len(gone)} gone"]
    for sign, games in (("+", added), ("-", gone)):
        out += [f"  {sign} {g}" for g in games[:MOST_CHANGES]]
        if len(games) > MOST_CHANGES:
            out.append(f"  {sign} ... and {len(games) - MOST_CHANGES} more")
    return out


def _before(folder: Path) -> list | None:
    import json
    try:
        got = json.loads((folder / GAMES).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return [g for g in got if isinstance(g, str)] if isinstance(got, list) else None


def settle(timeout: float = 5.0) -> None:
    """Wait for the scan report's and the report zip's own threads ("scan-report", "report-zip") to finish: a test removing its temporary data
    folder, or anything else that must not have them writing into it any more."""
    import threading
    for t in threading.enumerate():
        if t.name in ("scan-report", "report-zip") and t is not threading.current_thread():
            t.join(timeout)


def write(data_dir, library: dict, seconds: float) -> Path | None:
    """Write it, keeping the last KEEP. Never raises: a report that can't be written is only logged."""
    import json
    from .. import safe_fs
    try:
        folder = Path(data_dir)
        games = []
        body = text(library, seconds, data_dir, before=_before(folder), games_out=games)
        folder.mkdir(parents=True, exist_ok=True)
        names = [folder / NAME] + [folder / f"scan-report-{k}.txt" for k in range(1, KEEP)]
        for k in range(len(names) - 1, 0, -1):
            if names[k - 1].exists():
                safe_fs.replace(names[k - 1], names[k])
        part = folder / (NAME + ".part")
        part.write_text(body, encoding="utf-8", newline="\r\n")
        safe_fs.replace(part, names[0])
        part = folder / (GAMES + ".part")
        part.write_text(json.dumps(games, ensure_ascii=False), encoding="utf-8")
        safe_fs.replace(part, folder / GAMES)
        return names[0]
    except Exception:                                   # noqa: BLE001 - the report is never worth a failed scan
        log.exception("scan report not written")
        return None
