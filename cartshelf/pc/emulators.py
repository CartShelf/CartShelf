"""Emulators on the PC build: which program starts a ROM, ES-DE style (PC/Lite split step 10, 2026-11-22).

One table, three layers (later wins):
  1. CartShelf's own small defaults below (PS2, GameCube, Wii, Wii U, PS3, Switch, Xbox standalone emulators,
     RetroArch cores for the older systems; then every emulator of emulator_list.py, found by rule or by emulator_places.py);
  2. the user's ES-DE setup, read live and never written (pc/esde.py, step 12);
  3. the user's own <data_dir>/emulators.json (step 14 adds per-game choices there).

Commands use ES-DE's own syntax, so ours and imported ones share one expander:
  "%EMULATOR_PCSX2% -batch %ROM%", "%EMULATOR_RETROARCH% -L %CORE_RETROARCH%\\mgba_libretro.dll %ROM%",
  "%STARTDIR%=%EMUDIR% %EMULATOR_XEMU% -dvd_path %ROM%".
The command is built as an argument list (no shell). A token we don't support yet (%INJECT%, %EMULATOR_OS-SHELL%
shortcuts, ...) makes that command "not supported yet" and the next one is tried.
Find rules per emulator: a path (env vars like %APPDATA% / %PROGRAMFILES%, %ESPATH% when ES-DE is known,
* wildcards) or "path:<name>" (looked up on the PATH).

LEGAL: CartShelf never ships, downloads or links emulators, BIOS, firmware, keys or ROMs. It only points at the
user's own files; a missing emulator is reported by name ("install Dolphin"), never with a download link.
"""
from __future__ import annotations

import glob
import json
import logging
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

_EMU = r"%APPDATA%\EmuDeck\Emulators"   # EmuDeck for Windows keeps every emulator here

# -- CartShelf's own defaults ----------------------------------------------------------------------

_APP_PATHS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
_HIVES = ("HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE")


def app_paths_rules(exe: str) -> list:
    """ES-DE's winregistrypath: the program's name, registered under App Paths (user, then machine).
    Checked in ES-DE's es_find_rules_installer.xml on the owner's PC (2026-11-22)."""
    return ["reg:" + hive + "\\" + _APP_PATHS + "\\" + exe + "||" for hive in _HIVES]


def registry_value_rules(entry: str) -> list:
    """ES-DE's winregistryvalue, "SOFTWARE\\PCSX2\\Install_Dir|\\pcsx2.exe": a key and value name (no hive),
    then what to add to the folder stored there."""
    keyvalue, _, suffix = entry.partition("|")
    key, _, value = keyvalue.rpartition("\\")
    return ["reg:" + hive + "\\" + key + "|" + value + "|" + suffix for hive in _HIVES]


# Where each program may be, best first: EmuDeck's folder (checked on the owner's PC), then exactly the
# rules in ES-DE's own es_find_rules_installer.xml (App Paths, PATH names, fixed folders). Nothing guessed.
DEFAULT_FIND = {
    "RETROARCH": [_EMU + r"\RetroArch\retroarch.exe", *app_paths_rules("retroarch.exe"), "path:retroarch.exe",
                  r"C:\RetroArch-Win64\retroarch.exe", r"C:\RetroArch\retroarch.exe",
                  r"~\AppData\Roaming\RetroArch\retroarch.exe"],
    "PCSX2": [_EMU + r"\PCSX2-Qt\pcsx2-qt*.exe", "path:pcsx2-qt.exe", "path:pcsx2-qtx64.exe",
              "path:pcsx2-qtx64-avx2.exe"],
    "DOLPHIN": [_EMU + r"\Dolphin-x64\Dolphin.exe", "path:Dolphin.exe"],
    "CEMU": [_EMU + r"\cemu\Cemu.exe", "path:Cemu.exe"],
    "RPCS3": [_EMU + r"\RPCS3\rpcs3.exe", "path:rpcs3.exe"],
    "RYUJINX": [_EMU + r"\Ryujinx\Ryujinx.exe", _EMU + r"\Ryujinx\Ryujinx.Ava.exe", "path:Ryujinx.exe",
                "path:Ryujinx.Ava.exe"],
    # EmuDeck's own ES-DE rule says eden-windows-msvc; ES-DE's installer rules say eden
    "EDEN": [_EMU + r"\eden-windows-msvc\eden.exe", _EMU + r"\eden\eden.exe", "path:eden.exe"],
    "XEMU": [_EMU + r"\xemu\xemu.exe", "path:xemu.exe"],
    # Nintendo 3DS (2026-11-22): EmuDeck installs Azahar (Citra / Lime3DS's successor); the others are ES-DE's own rules
    "AZAHAR": [_EMU + r"\azahar\azahar.exe", _EMU + r"\azahar\azahar-gui.exe", "path:azahar.exe"],
    "LIME3DS": [_EMU + r"\lime3ds\lime3ds.exe", _EMU + r"\lime3ds\lime3ds-gui.exe", _EMU + r"\lime-qt\lime-qt.exe",
                "path:lime3ds.exe"],
    "CITRA": [_EMU + r"\Citra\nightly-mingw\citra-qt.exe", _EMU + r"\Citra\canary-mingw\citra-qt.exe",
              "path:citra-qt.exe"],
    # arcade (group 2): ES-DE's installer rules (owner's ES-DE es_find_rules_installer.xml, 2026-11-30)
    "MAME": ["path:mame.exe", r"%ESPATH%\Emulators\mame\mame.exe", r"%ESPATH%\..\Emulators\mame\mame.exe"],
    "FINALBURN-NEO": ["path:fbneo64.exe", "path:fbneo.exe", r"%ESPATH%\Emulators\fbneo\fbneo64.exe",
                      r"%ESPATH%\Emulators\fbneo\fbneo.exe", r"%ESPATH%\..\Emulators\fbneo\fbneo64.exe",
                      r"%ESPATH%\..\Emulators\fbneo\fbneo.exe"],
    # ScummVM: EmuDeck's folder (checked on the owner's PC, 2026-11-30), then ES-DE's installer rules
    "SCUMMVM": [_EMU + r"\ScummVM\scummvm.exe", *registry_value_rules(r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\ScummVM_is1\InstallLocation|scummvm.exe"),
                "path:scummvm.exe", r"%ESPATH%\Emulators\scummvm\scummvm.exe", r"%ESPATH%\..\Emulators\scummvm\scummvm.exe"],
}

_RA = r"%EMULATOR_RETROARCH% -L %CORE_RETROARCH%\{}_libretro.dll %ROM%"
_FBNEO = ("FinalBurn Neo (Standalone)", "%STARTDIR%=%EMUDIR% %EMULATOR_FINALBURN-NEO% %BASENAME%")
DEFAULT_SYSTEMS = {
    # the newer consoles, standalone emulators (owner, 2026-11-22: "up to Switch")
    "ps2": [("PCSX2 (Standalone)", "%EMULATOR_PCSX2% -batch %ROM%"), ("LRPS2", _RA.format("pcsx2"))],
    "gc": [("Dolphin (Standalone)", "%EMULATOR_DOLPHIN% -b -e %ROM%"), ("Dolphin", _RA.format("dolphin"))],
    "wii": [("Dolphin (Standalone)", "%EMULATOR_DOLPHIN% -b -e %ROM%"), ("Dolphin", _RA.format("dolphin"))],
    "wiiu": [("Cemu (Standalone)", "%EMULATOR_CEMU% -f -g %ROM%")],
    "ps3": [("RPCS3 (Standalone)", "%EMULATOR_RPCS3% --no-gui %ROM%")],
    "switch": [("Ryujinx (Standalone)", "%EMULATOR_RYUJINX% %ROM%"), ("Eden (Standalone)", "%EMULATOR_EDEN% -f -g %ROM%")],
    "xbox": [("xemu (Standalone)", "%STARTDIR%=%EMUDIR% %EMULATOR_XEMU% -dvd_path %ROM%")],
    "n3ds": [("Azahar (Standalone)", "%EMULATOR_AZAHAR% %ROM%"), ("Lime3DS (Standalone)", "%EMULATOR_LIME3DS% %ROM%"),
             ("Citra (Standalone)", "%EMULATOR_CITRA% %ROM%"), ("Azahar", _RA.format("azahar"))],
    # the handheld's systems, through RetroArch cores
    "nes": [("FCEUmm", _RA.format("fceumm")), ("Nestopia UE", _RA.format("nestopia"))],
    "snes": [("Snes9x - Current", _RA.format("snes9x"))],
    "megadrive": [("Genesis Plus GX", _RA.format("genesis_plus_gx"))],
    "mastersystem": [("Genesis Plus GX", _RA.format("genesis_plus_gx"))],
    # missing-systems group 1 (owner, 2026-11-22): ES-DE's own commands (checked in the owner's ES-DE es_systems.xml)
    "gamegear": [("Genesis Plus GX", _RA.format("genesis_plus_gx")), ("Gearsystem", _RA.format("gearsystem"))],
    "segacd": [("Genesis Plus GX", _RA.format("genesis_plus_gx")), ("PicoDrive", _RA.format("picodrive"))],
    # arcade (group 2): ES-DE's own core commands (owner's ES-DE es_systems.xml, 2026-11-30); MAME 2003-Plus first for
    # mame (what handhelds use; the sets must match the core's MAME version), the standalones from emulator_list.py
    # The standalones start a set by its name (MAME also told where the sets are): ES-DE's commands as they are.
    "fbneo": [("FinalBurn Neo", _RA.format("fbneo")), _FBNEO],
    "mame": [("MAME 2003-Plus", _RA.format("mame2003_plus")), ("MAME - Current", _RA.format("mame")),
             ("FinalBurn Neo", _RA.format("fbneo")),
             ("MAME (Standalone)", r"%STARTDIR%=%EMUDIR% %EMULATOR_MAME% -rompath %GAMEDIR%\;%ROMPATH%\mame %BASENAME%"),
             _FBNEO],
    "atari2600": [("Stella", _RA.format("stella"))],           # (group 2: ES-DE's; Stella / ares standalone from emulator_list)
    # (ES-DE's A7800 command needs %INJECT%: not yet; its MAME one, the a7800 driver with the game as its cart, as it is)
    "atari7800": [("ProSystem", _RA.format("prosystem")),
                  ("MAME (Standalone)", r"%STARTDIR%=%EMUDIR% %EMULATOR_MAME% -rompath %GAMEDIR%\;%ROMPATH%\atari7800 a7800 -cart %ROM%")],
    # (group 2: ES-DE's cores; Mednafen standalone from emulator_list)
    # ScummVM (group 4): ES-DE's commands; the standalone gets the game's short name, started in the game's folder
    "scummvm": [("ScummVM", _RA.format("scummvm")),
                ("ScummVM (Standalone)", "%STARTDIR%=%GAMEDIR% %EMULATOR_SCUMMVM% %BASENAME%")],
    "dos": [("DOSBox-Pure", _RA.format("dosbox_pure"))],     # (group 4: ES-DE's; DOSBox Staging / DOSBox-X from emulator_list)
    "lynx": [("Handy", _RA.format("handy")), ("Beetle Lynx", _RA.format("mednafen_lynx"))],   # (ES-DE's; Mednafen standalone)
    "wswanc": [("Beetle Cygne", _RA.format("mednafen_wswan"))],     # (ES-DE's; Mednafen / ares / Mesen standalone)
    "virtualboy": [("Beetle VB", _RA.format("mednafen_vb"))],       # (ES-DE's; Mednafen standalone)
    "ngpc": [("Beetle NeoPop", _RA.format("mednafen_ngp")), ("RACE", _RA.format("race"))],   # (ES-DE's; Mednafen / ares standalone)
    "sega32x": [("PicoDrive", _RA.format("picodrive"))],             # (group 2: ES-DE's; ares standalone from emulator_list)
    "saturn": [("Beetle Saturn", _RA.format("mednafen_saturn")), ("Kronos", _RA.format("kronos")),
               ("YabaSanshiro", _RA.format("yabasanshiro"))],
    "neogeo": [("FinalBurn Neo", _RA.format("fbneo")), ("Geolith", _RA.format("geolith")),
               ("MAME (Standalone)", r"%STARTDIR%=%EMUDIR% %EMULATOR_MAME% -rompath %GAMEDIR%\;%ROMPATH%\neogeo %BASENAME%"),
               _FBNEO],
    "gb": [("Gambatte", _RA.format("gambatte"))],
    "gbc": [("Gambatte", _RA.format("gambatte"))],
    "gba": [("mGBA", _RA.format("mgba"))],
    "nds": [("melonDS DS", _RA.format("melondsds")), ("melonDS", _RA.format("melonds"))],
    "n64": [("Mupen64Plus-Next", _RA.format("mupen64plus_next"))],
    "psx": [("Beetle PSX HW", _RA.format("mednafen_psx_hw")), ("SwanStation", _RA.format("swanstation"))],
    "pcengine": [("Beetle PCE", _RA.format("mednafen_pce"))],
    "pcenginecd": [("Beetle PCE", _RA.format("mednafen_pce"))],
    "dreamcast": [("Flycast", _RA.format("flycast"))],
    "psp": [("PPSSPP", _RA.format("ppsspp"))],
    "c64": [("VICE x64sc Accurate", _RA.format("vice_x64sc"))],
}

def _with_standalone() -> dict:
    """The above, then every emulator of emulator_list.py that is known to start a game of that system: what was tried first stays first."""
    from . import emulator_list
    out = {k: list(v) for k, v in DEFAULT_SYSTEMS.items()}
    for e in emulator_list.EMULATORS:
        for sid in e.plays:
            have, name = out.setdefault(sid, []), emulator_list.label(e)
            if all(label != name for label, _ in have):
                have.append((name, emulator_list.command(e, sid)))
    return out


DROPPED = {"%HIDEWINDOW%", "%RUNINBACKGROUND%"}   # ES-DE window flags: nothing to do for an argument list
TOKEN = re.compile(r"%[A-Z0-9_\-]+%")


class Unsupported(Exception):
    """A command with a token CartShelf can't fill yet."""


class Missing(Exception):
    """The emulator (or RetroArch core) for a command isn't installed."""


@dataclass
class Launch:
    argv: list
    cwd: str | None
    label: str
    found: tuple | None = None       # (emulator, program) when no rule said where it is: looked for and found (emulator_places.py)


@dataclass
class Table:
    find: dict = field(default_factory=dict)        # EMULATOR NAME -> [rule, ...]
    cores: dict = field(default_factory=dict)       # EMULATOR NAME -> [core folder rule, ...] (ES-DE corepath)
    systems: dict = field(default_factory=dict)     # system id -> [(label, command), ...]
    defaults: dict = field(default_factory=dict)    # system id -> chosen label (ES-DE / user)
    games: dict = field(default_factory=dict)       # game key or rom path -> chosen label
    es_path: str | None = None                      # ES-DE's own folder, for %ESPATH%
    extensions: dict = field(default_factory=dict)  # system id -> (".iso", ...) from ES-DE / the user file

    @classmethod
    def builtin(cls) -> "Table":
        return cls(find={k: list(v) for k, v in DEFAULT_FIND.items()},
                   systems=_with_standalone())

    def merge(self, other: "Table", prepend_commands: bool = True) -> None:
        """Lay `other` over this table: its find rules come first, its commands are tried first
        (ES-DE's and the user's choices beat CartShelf's defaults), its choices win."""
        for name, rules in other.find.items():
            self.find[name] = list(rules) + [r for r in self.find.get(name, []) if r not in rules]
        for name, rules in other.cores.items():
            self.cores[name] = list(rules) + [r for r in self.cores.get(name, []) if r not in rules]
        for sid, cmds in other.systems.items():
            labels = {label for label, _ in cmds}
            rest = [c for c in self.systems.get(sid, []) if c[0] not in labels]
            self.systems[sid] = list(cmds) + rest if prepend_commands else rest + list(cmds)
        self.defaults.update(other.defaults)
        self.games.update(other.games)
        self.extensions.update(other.extensions)
        self.es_path = other.es_path or self.es_path


# -- finding programs ------------------------------------------------------------------------------

def _expand_env(text: str, es_path: str | None) -> str | None:
    if text.startswith("~"):   # ES-DE's rules use ~ for the home folder
        text = str(Path.home()) + text[1:]

    def sub(m):
        name = m.group(0)[1:-1]
        if name == "ESPATH":
            return es_path or "\0"
        if name == "PROGRAMFILES":
            return os.environ.get("ProgramFiles", r"C:\Program Files")
        return os.environ.get(name, "\0")
    out = TOKEN.sub(sub, text)
    return None if "\0" in out else out


def find_exe(rules: list, es_path: str | None = None, which=shutil.which) -> Path | None:
    """The first rule that points at an existing file."""
    for rule in rules:
        if rule.startswith("path:"):
            hit = which(rule[5:])
            if hit:
                return Path(hit)
            continue
        if rule.startswith("reg:"):   # "reg:HIVE\key|value name|suffix" (app_paths_rules / registry_value_rules)
            key, _, rest = rule[4:].partition("|")
            value, _, suffix = rest.partition("|")
            hit = _registry(key, value)
            if hit:
                if suffix:
                    hit = hit.rstrip("\\/") + "\\" + suffix.lstrip("\\/")
                if Path(hit).is_file():
                    return Path(os.path.normpath(hit))
            continue
        path = _expand_env(rule, es_path)
        if path is None:
            continue
        hits = sorted(glob.glob(path)) if any(ch in path for ch in "*?") else ([path] if Path(path).is_file() else [])
        if hits:
            return Path(os.path.normpath(hits[0]))
    return None


def _registry(key: str, value: str) -> str | None:
    """'HKEY_...\\key' + value name ('' = the default value) -> the string there, or None."""
    try:
        import winreg
    except ImportError:
        return None
    hive_name, _, sub = key.partition("\\")
    hive = {"HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
            "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE}.get(hive_name)
    if hive is None:
        return None
    try:
        with winreg.OpenKey(hive, sub) as k:
            got, _ = winreg.QueryValueEx(k, value)
        return str(got).strip('"')
    except OSError:
        return None


class Finder:
    """find_exe with a cache, so a shelf full of games looks each emulator up once."""

    def __init__(self, table: Table, which=shutil.which, places=None):
        from . import emulator_places
        self.table, self.which, self._cache, self.by_place = table, which, {}, set()
        self.places = emulator_places.find if places is None else places       # where else it may be, when no rule says it

    def exe(self, name: str) -> Path | None:
        if name not in self._cache:
            self._cache[name] = find_exe(self.table.find.get(name, []), self.table.es_path, self.which)
        got = self._cache[name]
        if got is None:                       # asked anew each time: the search may still go on, a program may have gone
            got = next(iter(self.places(name)), None)
            (self.by_place.discard if got is None else self.by_place.add)(name)
        return got

    def cores(self, name: str) -> Path | None:
        """RetroArch's cores folder: ES-DE's corepath rule (%EMUPATH% = the exe's folder), else <exe>\\cores."""
        exe = self.exe(name)
        if exe is None:
            return None
        for rule in self.table.cores.get(name, []):
            path = _expand_env(rule.replace("%EMUPATH%", str(exe.parent)), self.table.es_path)
            if path and Path(path).is_dir():
                return Path(path)
        return exe.parent / "cores"


# -- building one command --------------------------------------------------------------------------

def words(command: str) -> list:
    """A command's words: spaces part them, but not within "..." (ES-DE: --system "Game Boy"). A backslash is a backslash; a quote that isn't closed
    goes to the end. An empty "" is a word of its own."""
    out, word, inside, some = [], [], False, False
    for ch in command:
        if ch == '"':
            inside, some = not inside, True
        elif ch.isspace() and not inside:
            if word or some:
                out.append("".join(word))
            word, some = [], False
        else:
            word.append(ch)
    if word or some:
        out.append("".join(word))
    return out


def emulators_in(command: str) -> list:
    return [t[len("%EMULATOR_"):-1] for t in TOKEN.findall(command) if t.startswith("%EMULATOR_")]


def expand(label: str, command: str, rom: Path, finder: Finder, roms_dir: Path | None = None) -> Launch:
    """One ES-DE style command -> the argument list (+ working folder). Raises Missing / Unsupported."""
    if "%EMULATOR_OS-SHELL%" in command or "%INJECT%" in command:
        raise Unsupported(label)
    names = emulators_in(command)
    first = finder.exe(names[0]) if names else None
    cwd, argv = None, []
    for word in words(command):
        if word in DROPPED or word == "%ESCAPESPECIALS%":
            continue
        start = word.startswith("%STARTDIR%=")
        if start:
            word = word[len("%STARTDIR%="):]

        def sub(m):
            tok = m.group(0)
            if tok.startswith("%EMULATOR_"):
                exe = finder.exe(tok[len("%EMULATOR_"):-1])
                if exe is None:
                    raise Missing(tok[len("%EMULATOR_"):-1])
                return str(exe)
            if tok == "%CORE_RETROARCH%":
                cores = finder.cores("RETROARCH")
                if cores is None:
                    raise Missing("RETROARCH")
                return str(cores)
            if tok in ("%ROM%", "%ROMRAW%"):
                return str(rom)
            if tok == "%BASENAME%":
                return rom.stem
            if tok == "%FILENAME%":
                return rom.name
            if tok in ("%GAMEDIR%", "%GAMEDIRRAW%"):
                return str(rom.parent)
            if tok == "%ROMPATH%" and roms_dir is not None:
                return str(roms_dir)
            if tok == "%EMUDIR%" and first is not None:
                return str(first.parent)
            if tok == "%ESPATH%" and finder.table.es_path:
                return finder.table.es_path
            raise Unsupported(f"{label}: {tok}")
        value = TOKEN.sub(sub, word)
        if value.lower().endswith(("_libretro.dll", "_libretro.so", "_libretro.dylib")) and not Path(value).is_file():
            raise Missing(Path(value).name)
        if start:
            cwd = value
        else:
            argv.append(value)
    found = next(((n, finder.exe(n)) for n in names if n in finder.by_place), None)
    return Launch(argv, cwd, label, found)


def resolve(table: Table, system_id: str, rom: Path, finder: Finder, key: str | None = None,
            roms_dir: Path | None = None, choice: str | None = None) -> Launch:
    """The command for this game: the chosen one (this game's, then the system's), else the first
    that works. Raises Missing with the emulator names to install when none does."""
    cmds = table.systems.get(system_id, [])
    if not cmds:
        raise Missing(f"no emulator set for {system_id}")
    wanted = choice or table.games.get(key or "") or table.games.get(str(rom)) or table.defaults.get(system_id)
    order = sorted(cmds, key=lambda c: c[0] != wanted) if wanted else cmds
    missing = []
    for label, command in order:
        try:
            return expand(label, command, rom, finder, roms_dir)
        except Missing as exc:
            missing.append(str(exc))
        except Unsupported as exc:
            log.info("emulator command not supported yet: %s", exc)
    names = list(dict.fromkeys(m for m in missing if not m.endswith((".dll", ".so", ".dylib"))))[:2]      # not a list of all there are
    cores = sorted({m for m in missing if m.endswith((".dll", ".so", ".dylib"))})
    from . import emulator_list
    shown = sorted(emulator_list.BY_ID[n].name if n in emulator_list.BY_ID else n.title() for n in names)
    if cores and missing[0] in cores:          # RetroArch is there: it lacks the core
        shown = []
    what = " or ".join(shown) or ("the RetroArch core " + cores[0] if cores else "an emulator")
    raise Missing(f"Install {what} to play this")


# -- the user's own file ---------------------------------------------------------------------------

def _list(value) -> list:
    """What a person may have written where a list belongs."""
    return list(value) if isinstance(value, (list, tuple)) else [value] if isinstance(value, str) else []


def load_user(path: Path) -> Table:
    """<data_dir>/emulators.json: {"emulators": {NAME: [rules]}, "systems": {id: {"commands": [[label, cmd]],
    "default": label, "extensions": [...]}}, "games": {key: label}}. Missing / broken file = empty table."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return Table()
    except (OSError, ValueError) as exc:
        log.warning("emulators.json unreadable, ignored: %s", exc)
        return Table()
    t = Table()
    part = lambda k: v if isinstance(v := data.get(k) if isinstance(data, dict) else None, dict) else {}     # noqa: E731 - (by hand: anything)
    for name, rules in part("emulators").items():
        t.find[str(name).upper()] = [str(r) for r in (rules if isinstance(rules, list) else [rules])]
    for sid, entry in part("systems").items():
        if not isinstance(entry, dict):
            continue
        cmds = [(str(c[0]), str(c[1])) for c in _list(entry.get("commands")) if isinstance(c, (list, tuple)) and len(c) == 2]
        if cmds:
            t.systems[sid] = cmds
        if entry.get("default"):
            t.defaults[sid] = str(entry["default"])
        if entry.get("extensions"):
            t.extensions[sid] = tuple(str(e).lower() for e in _list(entry["extensions"]))
    t.games.update({str(k): str(v) for k, v in part("games").items()})
    return t
