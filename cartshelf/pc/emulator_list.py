"""The emulators CartShelf knows on Windows (owner, 2026-11-25: "he downloads his emulators individually ... recognize all popular emulators").

One line each: name, the file names its program goes by (* = any), what must lie beside it (for a name others use too), and how it starts a game of
which system. Names, find rules and commands are ES-DE's (MIT licence, CREDITS.md); a command is only here when the emulator's own documentation or
source says so too (read 2026-11-25). NAMED: found and named, not started: not looked up yet.

Nothing here is shipped, downloaded or linked; only the user's own programs are looked for, by name, and started with the user's own files.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Emulator:
    id: str                    # as in a command: %EMULATOR_<id>%
    name: str
    exes: tuple                # lower case, * allowed
    needs: tuple = ()          # names that lie beside the program
    plays: dict = field(default_factory=dict)      # system id -> its arguments; {} = NAMED


def _all(args: str, *systems) -> dict:
    return {s: args for s in systems}


_ARES = {"nes": "Famicom", "snes": "Super Famicom", "n64": "Nintendo 64", "megadrive": "Mega Drive", "mastersystem": "Master System", "gamegear": "Game Gear",
         "gb": "Game Boy", "gbc": "Game Boy Color", "gba": "Game Boy Advance", "pcengine": "PC Engine", "pcenginecd": "PC Engine CD", "segacd": "Mega CD",
         "psx": "PlayStation", "atari2600": "Atari 2600", "sega32x": "Mega 32X",
         "ngpc": "Neo Geo Pocket Color", "wswanc": "WonderSwan Color"}
_MEDNAFEN = {"nes": "nes", "snes": "snes", "gb": "gb", "gbc": "gb", "gba": "gba", "mastersystem": "sms", "gamegear": "gg", "megadrive": "md", "pcengine": "pce",
             "pcenginecd": "pce", "psx": "psx", "saturn": "ss", "ngpc": "ngp", "lynx": "lynx", "wswanc": "wswan", "virtualboy": "vb"}

# the order is the order they are tried in, when a system has several. The owner's order of work (2026-11-25): Nintendo, PlayStation, the rest.
NINTENDO = (
    Emulator("DOLPHIN", "Dolphin", ("dolphin.exe",), ("Sys",), _all("-b -e %ROM%", "gc", "wii")),           # (KDE's file manager is a dolphin.exe too)
    Emulator("CEMU", "Cemu", ("cemu.exe",), (), {"wiiu": "-f -g %ROM%"}),
    Emulator("RYUJINX", "Ryujinx", ("ryujinx.exe", "ryujinx.ava.exe"), (), {"switch": "%ROM%"}),      # (as shipped before; its own documentation not found)
    Emulator("EDEN", "Eden", ("eden.exe",), (), {"switch": "-f -g %ROM%"}),      # (as shipped before; its own documentation not found)
    Emulator("AZAHAR", "Azahar", ("azahar.exe", "azahar-gui.exe"), (), {"n3ds": "%ROM%"}),
    Emulator("LIME3DS", "Lime3DS", ("lime3ds.exe", "lime3ds-gui.exe", "lime-qt.exe"), (), {"n3ds": "%ROM%"}),      # (as shipped before; its own documentation not found)
    Emulator("CITRA", "Citra", ("citra-qt.exe",), (), {"n3ds": "%ROM%"}),      # (as shipped before; its own documentation not found)
    Emulator("MGBA", "mGBA", ("mgba.exe",), (), _all("-f %ROM%", "gba", "gb", "gbc")),
    Emulator("SAMEBOY", "SameBoy", ("sameboy.exe",), (), _all("-f %ROM%", "gb", "gbc")),
    Emulator("GEARBOY", "Gearboy", ("gearboy.exe",), (), _all("%ROM%", "gb", "gbc")),
    Emulator("SNES9X", "Snes9x", ("snes9x*.exe",), (), {"snes": "%ROM%"}),
    Emulator("BSNES", "bsnes", ("bsnes.exe",), (), {"snes": "--fullscreen %ROM%"}),
    Emulator("MESEN", "Mesen", ("mesen.exe",), (), _all("--fullscreen %ROM%", "nes", "snes", "gb", "gbc", "gba", "mastersystem", "gamegear", "pcengine", "pcenginecd",
                                                                     "wswanc")),
    Emulator("MELONDS", "melonDS", ("melonds.exe",), (), {"nds": "-f %ROM%"}),
    Emulator("DESMUME", "DeSmuME", ("desmume*.exe",), (), {"nds": "%ROM%"}),
    Emulator("ROSALIES-MUPEN-GUI", "Rosalie's Mupen GUI", ("rmg.exe",), (), {"n64": "--nogui -q %ROM%"}),
    Emulator("PROJECT64", "Project64", ("project64.exe",), (), {"n64": "%ROM%"}),
    Emulator("GOPHER64", "Gopher64", ("gopher64*.exe",), (), {"n64": "%ROM%"}),
    # found and named only
    Emulator("VBA-M", "VBA-M", ("visualboyadvance-m*.exe",)),
    Emulator("SIMPLE64", "simple64", ("simple64-gui.exe",)),
    Emulator("MUPEN64PLUS", "Mupen64Plus", ("mupen64plus-ui-console.exe",)),
    Emulator("PARALLEL-LAUNCHER", "Parallel Launcher", ("parallel-launcher.exe",)),
    Emulator("PUNES", "puNES", ("punes*.exe",)),
    Emulator("NESTOPIA", "Nestopia", ("nestopia.exe",)),
    Emulator("NOODS", "NooDS", ("noods.exe",)),
    Emulator("SKYEMU", "SkyEmu", ("skyemu.exe",)),
    Emulator("PANDA3DS", "Panda3DS", ("alber.exe",)),
    Emulator("PRIMEHACK", "PrimeHack", ("primehack.exe",)),
)
PLAYSTATION = (
    Emulator("DUCKSTATION", "DuckStation", ("duckstation-qt*.exe",), (), {"psx": "-batch %ROM%"}),
    Emulator("PCSX2", "PCSX2", ("pcsx2-qt*.exe",), (), {"ps2": "-batch %ROM%"}),
    Emulator("PPSSPP", "PPSSPP", ("ppssppwindows*.exe",), (), {"psp": "%ROM%"}),
    Emulator("RPCS3", "RPCS3", ("rpcs3.exe",), (), {"ps3": "--no-gui %ROM%"}),
)
REST = (
    Emulator("XEMU", "xemu", ("xemu.exe",), (), {"xbox": "%STARTDIR%=%EMUDIR% -dvd_path %ROM%"}),
    Emulator("FLYCAST", "Flycast", ("flycast.exe",), (), {"dreamcast": "%ROM%"}),
    Emulator("REDREAM", "Redream", ("redream.exe",), (), {"dreamcast": "%ROM%"}),
    Emulator("BLASTEM", "BlastEm", ("blastem.exe",), (), {"megadrive": "-m gen %ROM%", "mastersystem": "-m sms %ROM%", "gamegear": "-m gg %ROM%"}),
    Emulator("STELLA", "Stella", ("stella.exe",), (), {"atari2600": "%ROM%"}),      # (Stella's own docs: a ROM on the command line)
    # DOS (group 4): started in the game's folder with the game (a folder is mounted as C:), as ES-DE and their own docs do
    Emulator("DOSBOX-STAGING", "DOSBox Staging", ("dosbox.exe",), (), {"dos": "%STARTDIR%=%GAMEDIR% %ROM%"}),
    Emulator("DOSBOX-X", "DOSBox-X", ("dosbox-x.exe",), (), {"dos": "%STARTDIR%=%GAMEDIR% %ROM%"}),
    Emulator("GEARGRAFX", "Geargrafx", ("geargrafx.exe",), (), _all("%ROM%", "pcengine", "pcenginecd")),
    Emulator("VICE-X64SC", "VICE x64sc", ("x64sc.exe",), (), {"c64": "%ROM%"}),
    Emulator("ARES", "ares", ("ares.exe",), (), {s: f'--fullscreen --system "{n}" %ROM%' for s, n in _ARES.items()}),
    Emulator("MEDNAFEN", "Mednafen", ("mednafen.exe",), (), {s: f"-force_module {n} %ROM%" for s, n in _MEDNAFEN.items()}),
    Emulator("BIZHAWK", "BizHawk", ("emuhawk.exe",), (), _all("--fullscreen %ROM%", "nes", "snes", "gb", "gbc", "gba", "n64", "megadrive", "mastersystem", "gamegear", "pcengine")),
    # found and named only
    Emulator("JGENESIS", "jgenesis", ("jgenesis-cli.exe", "jgenesis-gui.exe")),
    Emulator("EMULICIOUS", "Emulicious", ("emulicious.exe",)),
    Emulator("DEMUL", "Demul", ("demul.exe",)),
    # arcade (group 2): found and named here; they start a set by its NAME, not a file, so their commands are in
    # emulators.DEFAULT_SYSTEMS (fbneo / mame)
    Emulator("MAME", "MAME", ("mame.exe",)),
    Emulator("FINALBURN-NEO", "FinalBurn Neo", ("fbneo64.exe", "fbneo.exe")),
    Emulator("SCUMMVM", "ScummVM", ("scummvm.exe",)),      # (its command: emulators.DEFAULT_SYSTEMS, a game's short name)
    Emulator("CXBX-RELOADED", "Cxbx-Reloaded", ("cxbx.exe",)),
)
EMULATORS = (
    Emulator("RETROARCH", "RetroArch", ("retroarch.exe",)),                      # (its commands need a core: emulators.DEFAULT_SYSTEMS)
    *NINTENDO, *PLAYSTATION, *REST,
)
BY_ID = {e.id: e for e in EMULATORS}


def label(e: Emulator) -> str:
    """As in ES-DE's own list, so a choice saved there or here means the same."""
    return f"{e.name} (Standalone)" if e.id != "VICE-X64SC" else "VICE x64sc Accurate (Standalone)"


def command(e: Emulator, system: str) -> str:
    args = e.plays[system]
    if args.startswith("%STARTDIR%"):                        # the folder comes before the program
        first, _, args = args.partition(" ")
        return f"{first} %EMULATOR_{e.id}% {args}"
    return f"%EMULATOR_{e.id}% {args}"


def by_program(name: str) -> list:
    """The emulators a program of this file name may be."""
    from fnmatch import fnmatchcase
    low = name.lower()
    if any(w in low for w in ("setup", "install", "unins")):          # what puts it there or takes it away is no emulator
        return []
    return [e for e in EMULATORS if any(fnmatchcase(low, p) for p in e.exes)]
