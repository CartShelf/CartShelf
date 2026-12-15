"""The problem finder: reads Scan results (and, if given, DAT matches) and lists Problems.

Nothing here touches a file except reading gamelist.xml / knulli.conf / the bios folder listing and
CartShelf's own art lookup (cartshelf.library, read-only). Suggested fixes are only suggestions:
importer.py turns the ones the owner ticks into a plan, shown before anything is done.
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from cartshelf.systems import BY_ID

from . import identify, names

SEVERITY = ("fix", "check", "info")
KINDS = {
    "wrong-folder": "In the wrong system folder",
    "zip-and-plain": "Same game zipped and unzipped",
    "same-file": "Same game twice",
    "versions": "Several versions of one game",
    "format": "Format the emulator may not open",
    "archive": "Archive problem",
    "not-shown": "CartShelf won't show it",
    "multi-disc": "Multi-disc game without an .m3u",
    "missing-parts": "Missing tracks or discs",
    "bios": "BIOS missing",
    "names": "Name may not match art",
    "gamelist": "Game list out of step",
    "no-art": "No art yet",
    "unknown": "System not recognised",
    "other-system": "System CartShelf doesn't show",
    "dat": "DAT check",
    "already-have": "Already in the library",
    "new": "New game to import",
}
ARCHIVE_QUIRKS = {
    "psp": ("fix", "PPSSPP may not open a .zip / .7z: unpack it to .iso or .cso (Import can unzip a .zip)."),
    "nds": ("check", "Standalone DraStic may not open archives: unzipped .nds is safest (Import can unzip)."),
    "dreamcast": ("check", "Flycast may not open archives: keep .gdi / .chd / .cdi unpacked."),
}
DISC_SYSTEMS = {"psx", "pcenginecd", "segacd", "dreamcast", "c64", "psp"}
# BIOS Knulli's emulators look for in bios\ (file names as Batocera / Knulli use them).
# need: "fix" = games won't start without it, "check" = most games run, some need it.
BIOS = {
    "psx": ("check", "PS1 BIOS (any one): HLE BIOS is used without it; some games need the real one",
            [["scph5501.bin", "scph5500.bin", "scph5502.bin", "scph1001.bin", "scph7001.bin", "scph101.bin",
              "psxonpsp660.bin"]]),
    "dreamcast": ("fix", "Dreamcast BIOS for Flycast", [["dc/dc_boot.bin", "dc_boot.bin"], ["dc/dc_flash.bin", "dc_flash.bin"]]),
    "pcenginecd": ("fix", "PC Engine CD System Card", [["syscard3.pce"]]),
    # names and "required per region" from libretro's Genesis Plus GX docs (docs.libretro.com, read 2026-11-22).
    # Names only: the docs' US md5 differs between its Genesis Plus GX and PicoDrive pages ("not locked to any revision").
    "segacd": ("fix", "Sega CD / Mega-CD BIOS: each game needs its own region's, bios_CD_U.bin (US), bios_CD_E.bin "
               "(Europe) or bios_CD_J.bin (Japan). This only checks that one is there, not which regions your games "
               "need", [["bios_CD_U.bin", "bios_CD_E.bin", "bios_CD_J.bin"]]),
    "pico8": ("fix", "PICO-8 (official, from Lexaloffle) in bios\\pico-8", [["pico-8/pico8_64", "pico-8/pico8", "pico-8/pico8_dyn"]]),
    "gba": ("info", "GBA BIOS (optional: emulators use their own)", [["gba_bios.bin"]]),
}
FDS_BIOS = ("fix", "Famicom Disk System BIOS for .fds games", [["disksys.rom"]])


@dataclass
class Problem:
    kind: str
    severity: str
    system: str
    title: str
    detail: str = ""
    paths: list = field(default_factory=list)       # files it's about
    extra: list = field(default_factory=list)       # files suggested for to-remove (owner ticks)
    move_to: str = ""                               # suggested system folder (wrong-folder)
    m3u: dict = field(default_factory=dict)         # {"name": ..., "discs": [...], "folder": ...}

    @property
    def label(self) -> str:
        return KINDS.get(self.kind, self.kind)


@dataclass
class Result:
    problems: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)       # system -> games (library)
    source_counts: dict = field(default_factory=dict)
    no_art: list = field(default_factory=list)       # (system, rel) for the scrape helper
    notes: list = field(default_factory=list)

    def by_severity(self):
        return sorted(self.problems, key=lambda p: (SEVERITY.index(p.severity), p.kind, p.system, p.title.casefold()))


def _knulli_conf(base: str) -> str:
    """knulli.conf then batocera.conf (both, joined: per-game overrides may sit in either)."""
    out = []
    for p in (Path(base) / "system" / "knulli.conf", Path(base) / "system" / "batocera.conf"):
        try:
            out.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return "\n".join(out)


def _per_game_emulator(conf: str, system: str, filename: str) -> str:
    m = re.search(r'^\s*' + re.escape(system) + r'\["' + re.escape(filename) + r'"\]\.emulator\s*=\s*(\S+)', conf, re.M)
    return m.group(1).strip() if m else ""


def _system_emulator(conf: str, system: str) -> str:
    m = re.search(r'^\s*' + re.escape(system) + r'\.emulator\s*=\s*(\S+)', conf, re.M)
    return m.group(1).strip() if m else ""


# Owner's duplicate rule (2026-11-21, via the manager): "zip when it runs zipped". Keep the archive wherever
# the emulator opens it (RetroArch / libretro cores do); keep the unzipped file only where the emulator
# needs it. Knulli's default emulator per system where that default is a standalone that can't open
# archives (other systems default to a libretro core):
DEFAULT_STANDALONE = {"nds": "drastic", "psp": "PPSSPP", "dreamcast": "Flycast"}
# standalone emulators (knulli.conf <sys>.emulator / <sys>["<file>"].emulator values) that can't open .zip / .7z
NO_ARCHIVES = ("mupen64plus", "drastic", "advanced_drastic", "ppsspp", "flycast", "pico8", "lexaloffle",
               "melonds", "dolphin", "duckstation", "pcsx2", "redream")


def _standalone(emu: str) -> bool:
    return bool(emu) and emu != "libretro" and any(emu.lower().startswith(n) for n in NO_ARCHIVES)


def needs_unzipped(conf: str, system: str, filenames) -> str:
    """Why this game must stay unzipped ("" = its emulator runs archives fine). filenames: the zip's and the
    plain file's names (a per-game override uses whichever name the game had when it was set)."""
    for name in filenames:
        emu = _per_game_emulator(conf, system, name)
        if _standalone(emu):
            return f"emulator needs unzipped (standalone {emu} is set for this game in knulli.conf)"
        if emu == "libretro":
            return ""
    emu = _system_emulator(conf, system)
    if _standalone(emu):
        return f"emulator needs unzipped (standalone {emu} is set for {identify.system_name(system)} in knulli.conf)"
    if emu == "libretro":
        return ""
    if system in DEFAULT_STANDALONE:
        return f"emulator needs unzipped ({DEFAULT_STANDALONE[system]}, standalone, can't open archives)"
    return ""


def _bios_listing(base: str) -> set:
    found = set()
    top = Path(base) / "bios"
    for dirpath, dirs, files in os.walk(top):
        rel = os.path.relpath(dirpath, top).replace("\\", "/")
        rel = "" if rel == "." else rel + "/"
        if rel.count("/") > 1:
            dirs[:] = []
        for f in files:
            found.add((rel + f).casefold())
        if rel == "" or rel.count("/") <= 1:
            for d in dirs:
                found.add((rel + d).casefold())
    return found


def _damaged(e) -> str:
    if not e.archive:           # named .zip / .7z but no archive start at all (scan.identify_file says why)
        return f"{e.archive_error[0].upper()}{e.archive_error[1:]}. Get a fresh copy yourself."
    return (f"{e.archive_error}. It starts like a .{e.archive or e.ext.lstrip('.')} but can't be opened: probably "
            "damaged or an incomplete download. Get a fresh copy yourself.")


def _quirks(e, conf: str, out: list) -> None:
    sysid, fname = e.system, os.path.basename(e.path)
    real = e.archive
    if real and e.ext in identify.ARCHIVES and "." + real != e.ext:
        out.append(Problem("archive", "fix", sysid, fname, f"Named {e.ext} but it is really a .{real}.", [e.path]))
    elif e.ext in identify.ARCHIVES and not real:
        out.append(Problem("archive", "fix", sysid, fname, "Named like an archive but isn't one (damaged?).", [e.path]))
    if e.archive_error:
        soft = "7-Zip not installed" in e.archive_error
        out.append(Problem("archive", "check" if soft else "fix", sysid, fname,
                           e.archive_error if soft else _damaged(e), [e.path]))
    if not real:
        return
    if len([m for m in e.members if identify.ext_of(m[0]) not in identify.NOT_GAMES]) > 1 and sysid not in DISC_SYSTEMS:
        out.append(Problem("archive", "check", sysid, fname,
                           f"{len(e.members)} files inside: the emulator opens only one ({e.inner}).", [e.path]))
    if sysid in ARCHIVE_QUIRKS:
        sev, text = ARCHIVE_QUIRKS[sysid]
        out.append(Problem("format", sev, sysid, fname, text, [e.path]))
    elif sysid == "n64":
        if needs_unzipped(conf, "n64", (fname,)):
            out.append(Problem("format", "fix", sysid, fname, "knulli.conf starts this with standalone mupen64plus, "
                               "which can't open a .zip: unzip it to .z64 (and rename the knulli.conf keys).", [e.path]))
        else:
            out.append(Problem("format", "info", sysid, fname, "Fine on parallel_n64 (Knulli's default). If you ever "
                               "pick standalone mupen64plus for it, it must be unzipped.", [e.path]))
    elif sysid == "psx" and real == "7z":
        out.append(Problem("format", "info", sysid, fname, "Unpacked before every start, so it starts slowly. "
                           "A .chd starts at once (convert with chdman yourself if you like).", [e.path]))


def _gamelists(scan, out: list) -> None:
    by_folder = defaultdict(list)
    for e in scan.games():
        by_folder[os.path.dirname(e.path)].append(e)
    roms = Path(scan.roms)
    for d in sorted(p for p in roms.iterdir() if p.is_dir()) if roms.is_dir() else []:
        gl = d / "gamelist.xml"
        if not gl.is_file():
            continue
        try:
            root = ET.parse(gl).getroot()
        except (ET.ParseError, OSError) as exc:
            out.append(Problem("gamelist", "fix", d.name, f"{d.name}/gamelist.xml", f"Can't be read: {exc}", [str(gl)]))
            continue
        listed, stale = set(), []
        for node in root.iter("game"):
            rel = (node.findtext("path") or "").strip()
            if not rel:
                continue
            full = os.path.normcase(os.path.normpath(d / rel))
            listed.add(full)
            if not os.path.exists(full):
                stale.append(rel)
        sid = identify.FOLDER_ALIASES.get(d.name.lower(), d.name)
        if stale:
            out.append(Problem("gamelist", "info", sid, f"{d.name}: {len(stale)} entries for missing files",
                               "gamelist.xml lists files that aren't there (EmulationStation tidies this when "
                               "it rescans; CartShelf ignores them): " + "; ".join(stale[:8]) + (" ..." if len(stale) > 8 else ""),
                               [str(gl)]))
        unlisted = [e for e in scan.games() if os.path.dirname(e.path) == str(d)
                    and os.path.normcase(os.path.normpath(e.path)) not in listed and not e.in_m3u]
        if unlisted and listed:
            out.append(Problem("gamelist", "info", sid, f"{d.name}: {len(unlisted)} games not in gamelist.xml",
                               "They show with their file name until scraped: " +
                               "; ".join(os.path.basename(e.path) for e in unlisted[:8]) + (" ..." if len(unlisted) > 8 else ""),
                               [e.path for e in unlisted]))


def _no_art(scan, res: Result) -> None:
    from cartshelf import library
    base = Path(scan.base)
    from cartshelf.profiles import card_data
    data = card_data(base)                 # system/cartshelf, or a card's system/retroshelf not moved yet
    labels = data / "labels"
    if not data.is_dir():
        res.notes.append("CartShelf's own art folder (system\\cartshelf) isn't in this library: only "
                         "gamelist.xml and Skraper's media folders were checked for art.")
    listing = library.Listing()
    for sid in sorted({e.system for e in scan.games() if e.system in BY_ID and e.system != "ports"}):
        try:
            games = library.scan_system(BY_ID[sid], Path(scan.roms), labels, listing)
        except OSError:
            continue
        missing = [g for g in games if not g.choices]
        for g in missing:
            res.no_art.append((sid, os.path.relpath(g.path, scan.roms).replace("\\", "/")))
        if missing:
            res.problems.append(Problem("no-art", "info", sid, f"{BY_ID[sid].short}: {len(missing)} of {len(games)} without art",
                                        "Send these to the Scrape Helper (Save scrape list): " +
                                        "; ".join(g.title for g in missing[:8]) + (" ..." if len(missing) > 8 else ""),
                                        [str(g.path) for g in missing]))


def _bios(scan, res: Result) -> None:
    have_dir = (Path(scan.base) / "bios").is_dir()
    found = _bios_listing(scan.base) if have_dir else set()
    systems = {e.system for e in scan.games()}
    needs = dict((s, BIOS[s]) for s in systems if s in BIOS)
    if any(e.ext == ".fds" or (e.inner and e.inner.lower().endswith(".fds")) for e in scan.games()):
        needs["nes"] = FDS_BIOS
    for sid, (sev, what, groups) in sorted(needs.items()):
        lacking = [g for g in groups if not any(n.casefold() in found for n in g)]
        if lacking:
            want = "; ".join(" or ".join(g) for g in lacking)
            res.problems.append(Problem("bios", sev, sid, f"{identify.system_name(sid)}: {what}",
                                        (f"Not found in {Path(scan.base) / 'bios'}: {want}. " if have_dir else
                                         f"No bios folder beside roms. Wanted: {want}. ") +
                                        "Put your own copy there (ROM Tools never downloads BIOS files).", []))


def _same(a, b) -> bool:
    if a.crc and b.crc:
        return a.crc == b.crc
    return False


def analyse(lib=None, src=None, dats=None, hashes: dict | None = None) -> Result:
    """lib / src: scan.Scan (either may be None). hashes: path -> {"crc", "sha1", ...}."""
    res = Result()
    hashes = hashes or {}
    P = res.problems
    if lib is not None:
        conf = _knulli_conf(lib.base)
        games = lib.games()
        for e in games:
            res.counts[e.system or "?"] = res.counts.get(e.system or "?", 0) + 1
        groups = defaultdict(list)
        for e in games:
            fname = os.path.basename(e.path)
            n = e.name
            sysdef = BY_ID.get(e.system)
            fsys = e.folder_sys
            # --- system
            if not e.system:
                if e.archive_error:
                    P.append(Problem("archive", "fix", fsys or "?", fname, _damaged(e), [e.path]))
                elif e.other:
                    P.append(Problem("other-system", "info", fsys or "?", fname, f"Looks like a {e.other} game.", [e.path]))
                else:
                    maybe = ", ".join(identify.system_name(s) for s in e.maybe)
                    P.append(Problem("unknown", "check", fsys or "?", fname,
                                     f"Could be {maybe}." if maybe else "Not a file type we know.", [e.path]))
                continue
            if fsys and e.system != fsys and not (e.system == "ports" and fsys == "n64"):
                accepts = BY_ID.get(fsys) and e.ext in BY_ID[fsys].extensions and e.how != "header"
                if not accepts:
                    P.append(Problem("wrong-folder", "fix", fsys, fname,
                                     f"This is a {identify.system_name(e.system)} game ({e.seen or e.ext + ' file'}) "
                                     f"in {e.folder_name}/. Knulli starts it with the {identify.system_name(fsys)} emulator, which fails.",
                                     [e.path], move_to=e.system))
            elif (fsys and sysdef and e.ext not in sysdef.extensions and not e.archive
                  and not (e.ext == ".p8.png" and ".png" in sysdef.extensions)):
                note = " It needs a .cue file." if e.ext == ".bin" and e.system in DISC_SYSTEMS else ""
                P.append(Problem("not-shown", "fix" if note else "check", e.system, fname,
                                 f"{e.ext} isn't one of {sysdef.short}'s file types, so CartShelf / Knulli won't list it.{note}",
                                 [e.path]))
            if e.folder_name and sysdef and e.folder_name.casefold() not in {sysdef.id, *sysdef.folders} and fsys == e.system:
                P.append(Problem("not-shown", "fix", e.system, f"{e.folder_name}/", f"Knulli reads roms/{sysdef.id}, not roms/{e.folder_name}.",
                                 [e.path]))
            # --- formats, archives, parts
            _quirks(e, conf, P)
            if e.missing:
                P.append(Problem("missing-parts", "fix", e.system, fname, "Missing: " + "; ".join(e.missing), [e.path]))
            for msg in names.name_problems(n.stem, e.system):
                P.append(Problem("names", "info", e.system, fname, msg[0].upper() + msg[1:] + ".", [e.path]))
            if e.system != "ports":
                groups[(e.system, n.group_key, n.disc)].append(e)
        # wrong-folder copies that already exist in the right folder -> duplicates
        _duplicates(groups, P, hashes, conf)
        _multidisc(games, P)
        for folder, count in sorted(lib.others.items()):
            P.append(Problem("other-system", "info", folder, f"{folder}/ ({count} files)",
                             "CartShelf doesn't show this system (Knulli may still run it).", []))
        _gamelists(lib, P)
        _bios(lib, res)
        try:
            _no_art(lib, res)
        except Exception as exc:   # the art check is a bonus: never let it stop the report
            res.notes.append(f"Art check skipped: {exc}")
    if src is not None:
        _source(src, lib, P, res)
    if dats:
        _dat_checks([e for s in (lib, src) if s for e in s.games()], dats, hashes, P)
    return res


def _duplicates(groups, P, hashes, conf: str = "") -> None:
    for (sid, key, disc), items in groups.items():
        if len(items) < 2:
            continue
        # zipped + unzipped: an archive whose inner file is one of the plain files
        plain = {os.path.basename(e.path).casefold(): e for e in items if not e.archive}
        used = set()
        for a in [e for e in items if e.archive]:
            twin = plain.get(os.path.basename(a.inner).casefold()) or next(
                (p for p in plain.values() if p.stem.casefold() == a.stem.casefold()), None)
            if twin is None:
                continue
            same = (not twin.crc or not a.crc or twin.crc == a.crc)
            why = needs_unzipped(conf, sid, (os.path.basename(a.path), os.path.basename(twin.path)))
            keep, extra = (twin, a) if why else (a, twin)
            reason = why or "the emulator runs it zipped"
            P.append(Problem("zip-and-plain", "fix" if same else "check", sid, a.stem,
                             (f"Keep {os.path.basename(keep.path)}: {reason}. Move {os.path.basename(extra.path)} "
                              f"to to-remove.")
                             if same else "Same name but different contents (CRC differs): check before removing either.",
                             [twin.path, a.path], [extra.path] if same else []))
            used |= {twin.path, a.path}
        # same game in two system folders (one of them wrong): keep the one in the right folder
        rest = [e for e in items if e.path not in used]
        by_name = defaultdict(list)
        for e in rest:
            by_name[(e.stem.casefold(), e.size)].append(e)
        for (stem, size), same in by_name.items():
            if len(same) < 2:
                continue
            right = [e for e in same if e.folder_sys == e.system] or same[:1]
            wrong = [e for e in same if e not in right[:1]]
            P.append(Problem("same-file", "fix", sid, same[0].stem,
                             "The same file is in " + " and ".join(f"{e.folder_name or '?'}/" for e in same) +
                             f". Suggested: keep {right[0].folder_name}/, move the other to to-remove.",
                             [e.path for e in same], [e.path for e in wrong]))
            used |= {e.path for e in same}
        # several regions / revisions
        rest = [e for e in items if e.path not in used]
        versions = {}
        for e in rest:
            versions.setdefault(e.name.version or e.ext, e)
        if len(versions) > 1:
            ranked = sorted(versions.values(), key=lambda e: e.name.rank())
            P.append(Problem("versions", "info", sid, ranked[0].name.title,
                             f"{len(versions)} versions: " + "; ".join(os.path.basename(e.path) for e in ranked) +
                             f". If you only want one: keep {os.path.basename(ranked[0].path)}.",
                             [e.path for e in ranked], [e.path for e in ranked[1:]]))


def _multidisc(games, P) -> None:
    sets = defaultdict(list)
    for e in games:
        n = e.name
        if n.disc and not e.in_m3u and e.system in DISC_SYSTEMS and e.ext != ".m3u":
            ver = names.parse(re.sub(r"\s*\((?:disc|disk|cd)\s*\d+[^)]*\)", "", n.stem, flags=re.I)).version
            sets[(os.path.dirname(e.path), e.system, n.group_key, ver)].append(e)
    for (folder, sid, key, ver), discs in sets.items():
        if len(discs) < 2:
            continue
        discs.sort(key=lambda e: e.name.disc)
        stem = re.sub(r"\s*\((?:disc|disk|cd)\s*\d+[^)]*\)", "", discs[0].stem, flags=re.I).strip()
        listing = [os.path.basename(e.path) for e in discs]
        P.append(Problem("multi-disc", "check", sid, stem,
                         f"{len(discs)} discs show as {len(discs)} games. An .m3u makes them one game "
                         f"(disc swap in the emulator's menu): {stem}.m3u listing " + ", ".join(listing) + ".",
                         [e.path for e in discs], m3u={"name": stem + ".m3u", "discs": listing, "folder": folder}))


def _source(src, lib, P, res) -> None:
    have = defaultdict(list)
    crcs = {}
    if lib is not None:
        for e in lib.games():
            have[(e.system, e.name.group_key, e.name.disc)].append(e)
            if e.crc:
                crcs[e.crc] = e
    for e in src.games():
        res.source_counts[e.system or "?"] = res.source_counts.get(e.system or "?", 0) + 1
        fname = os.path.basename(e.path)
        if not e.system:
            if e.archive_error:
                P.append(Problem("archive", "fix", e.folder_sys or "?", fname, _damaged(e), [e.path]))
            elif e.other:
                P.append(Problem("other-system", "info", "?", fname, f"Looks like a {e.other} game: CartShelf doesn't show it.", [e.path]))
            else:
                maybe = ", ".join(identify.system_name(s) for s in e.maybe)
                P.append(Problem("unknown", "check", "?", fname, f"Could be {maybe}." if maybe else "Not a file type we know.", [e.path]))
            continue
        twin = crcs.get(e.crc) if e.crc else None
        same = [x for x in have.get((e.system, e.name.group_key, e.name.disc), [])]
        exact = twin or next((x for x in same if x.name.version == e.name.version), None)
        if exact is not None:
            P.append(Problem("already-have", "info", e.system, fname,
                             f"The library already has {os.path.relpath(exact.path, lib.roms) if lib else exact.path}.", [e.path]))
            continue
        note = ""
        if same:
            note = " (the library has another version: " + ", ".join(os.path.basename(x.path) for x in same[:3]) + ")"
        sysdef = BY_ID.get(e.system)
        P.append(Problem("new", "info", e.system, fname,
                         f"{identify.system_name(e.system)} ({e.seen or e.how}) -> roms/{sysdef.id if sysdef else e.system}/{note}",
                         [e.path], move_to=e.system))
        if e.missing:
            P.append(Problem("missing-parts", "fix", e.system, fname, "Missing: " + "; ".join(e.missing), [e.path]))
        _quirks(e, "", P)
    _multidisc(src.games(), P)


def _dat_checks(entries, dats, hashes, P) -> None:
    for e in entries:
        if not e.system or e.ext in (".cue", ".gdi", ".m3u"):
            continue
        h = hashes.get(e.path) or {}
        crc = h.get("crc") or e.crc
        if not crc:
            continue
        size = next((m[1] for m in e.members if m[0] == e.inner), e.size) if e.archive else e.size
        m = dats.find(crc, size, h.get("sha1", ""))
        fname = os.path.basename(e.path)
        if m is None:
            P.append(Problem("dat", "info", e.system, fname, "Not in your DAT files (a hack, homebrew, bad dump, "
                             "or a system whose DAT you don't have).", [e.path]))
        elif os.path.splitext(m.rom)[0].casefold() != e.stem.casefold():
            P.append(Problem("dat", "info", e.system, fname, f"{m.dat} calls it \"{m.game}\". Renaming to that "
                             "helps art and name matching (rename it yourself; ROM Tools never renames).", [e.path]))
