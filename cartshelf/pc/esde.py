"""The user's ES-DE setup, read live and never written (PC/Lite split step 12, 2026-11-22).

So someone coming from ES-DE (or EmuDeck, which installs it) keeps their emulators, their per-system and
per-game emulator choices, their ROM folder and their downloaded art.

Where (checked on the owner's PC: EmuDeck's portable copy):
  program  <ES-DE.exe folder> = %ESPATH%: %APPDATA%\\EmuDeck\\EmulationStation-DE, else
           %LOCALAPPDATA%\\Programs\\ES-DE, %PROGRAMFILES%\\ES-DE; Linux/Mac: ~/Applications, /Applications
  data     <ESPATH>\\ES-DE when it exists (portable), else ~/ES-DE
Read:
  data/settings/es_settings.xml   ONLY the ROMDirectory and MediaDirectory lines (the file can hold
                                  scraper log-ins: nothing else is read, kept or logged)
  <ESPATH>/resources/systems/<os>/es_systems.xml + es_find_rules.xml, then data/custom_systems/ (a custom
                                  system replaces the bundled one of the same name, as in ES-DE)
  data/gamelists/<system>/gamelist.xml   <alternativeEmulator><label> (the system's choice) and each
                                  game's <altemulator> (that game's choice)
Media (used by step 13): <MediaDirectory>/<system>/<covers|box2dfront|...>/<rom name>.<png|jpg>.
"""
from __future__ import annotations

import logging
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from . import emulators
from .emulators import Table

log = logging.getLogger(__name__)

SETTING = re.compile(r'<string\s+name="(ROMDirectory|MediaDirectory)"\s+value="([^"]*)"')


@dataclass
class Install:
    es_path: Path | None     # the folder ES-DE.exe is in (%ESPATH%)
    data: Path               # its data folder (settings, gamelists, custom_systems)

    @property
    def os_name(self) -> str:
        return "windows" if sys.platform.startswith("win") else ("macos" if sys.platform == "darwin" else "linux")


def _program_dirs() -> list:
    env = os.environ
    out = []
    if env.get("APPDATA"):
        out.append(Path(env["APPDATA"]) / "EmuDeck" / "EmulationStation-DE")
    if env.get("LOCALAPPDATA"):
        out.append(Path(env["LOCALAPPDATA"]) / "Programs" / "ES-DE")
    out.append(Path(env.get("ProgramFiles", r"C:\Program Files")) / "ES-DE")
    return out


def find(program_dirs: list | None = None, home: Path | None = None) -> Install | None:
    """The user's ES-DE, or None."""
    home = home or Path.home()
    for d in (program_dirs if program_dirs is not None else _program_dirs()):
        if (d / "ES-DE.exe").is_file() or (d / "resources" / "systems").is_dir():
            data = d / "ES-DE" if (d / "ES-DE").is_dir() else home / "ES-DE"
            if data.is_dir():
                return Install(d, data)
    if (home / "ES-DE" / "settings").is_dir():
        return Install(None, home / "ES-DE")
    return None


def _expand(value: str, inst: Install) -> Path | None:
    if not value:
        return None
    value = value.replace("%ESPATH%", str(inst.es_path or ""))
    if value.startswith("~"):
        value = str(Path.home()) + value[1:]
    return Path(os.path.normpath(value))


def folders(inst: Install) -> tuple:
    """(ROM folder, media folder) from es_settings.xml, reading only those two lines."""
    found = {}
    try:
        with open(inst.data / "settings" / "es_settings.xml", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = SETTING.search(line)
                if m:
                    found[m.group(1)] = m.group(2)
    except OSError:
        pass
    roms = _expand(found.get("ROMDirectory", ""), inst) or Path.home() / "ROMs"
    media = _expand(found.get("MediaDirectory", ""), inst) or inst.data / "downloaded_media"
    return roms, media


_DECL = re.compile(r"<\?xml[^>]*\?>")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_AMP = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")


def _parse(path: Path):
    """ES-DE's files as ES-DE (pugixml) reads them: gamelists have two top-level elements
    (<alternativeEmulator> then <gameList>) and comments may hold "--" (checked on the owner's PC),
    which strict XML refuses. So: declaration and comments dropped, bare & escaped, everything wrapped
    in one <root>; the real top-level elements are its children."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    except OSError as exc:
        log.warning("ES-DE file %s unreadable: %s", path.name, exc)
        return None
    text = _AMP.sub("&amp;", _COMMENT.sub("", _DECL.sub("", text)))
    try:
        root = ET.fromstring(f"<root>{text}</root>")
    except ET.ParseError as exc:
        log.warning("ES-DE file %s unreadable: %s", path.name, exc)
        return None
    kids = list(root)
    # one real top-level element (es_systems / find rules): hand that back, as ET.parse would
    return kids[0] if len(kids) == 1 and kids[0].tag in ("systemList", "ruleList") else root


def _find_rules(root, table: Table) -> None:
    if root is None:
        return
    for kind, store in (("emulator", table.find), ("core", table.cores)):
        for emu in root.findall(kind):
            name = (emu.get("name") or "").upper()
            rules = []
            for rule in emu.findall("rule"):
                rtype = rule.get("type", "")
                for entry in rule.findall("entry"):
                    text = (entry.text or "").strip()
                    if not text:
                        continue
                    if rtype in ("staticpath", "corepath"):
                        rules.append(text)
                    elif rtype == "systempath":
                        rules.append("path:" + text)
                    elif rtype == "winregistrypath":
                        # just the program's name ("retroarch.exe"): ES-DE looks it up under App Paths
                        # (checked in ES-DE's es_find_rules_installer.xml, 2026-11-22)
                        rules += emulators.app_paths_rules(text)
                    elif rtype == "winregistryvalue":
                        # "SOFTWARE\PCSX2\Install_Dir|\pcsx2.exe": key\value name, no hive, then what to
                        # add to the folder stored there
                        rules += emulators.registry_value_rules(text)
            if name and rules:
                store[name] = rules + [r for r in store.get(name, []) if r not in rules]


def _systems(root, table: Table, replace: bool) -> None:
    if root is None:
        return
    for s in root.findall("system"):
        sid = (s.findtext("name") or "").strip()
        cmds = [((c.get("label") or f"Command {i + 1}").strip(), " ".join((c.text or "").split()))
                for i, c in enumerate(s.findall("command")) if (c.text or "").strip()]
        if not sid or not cmds:
            continue
        if replace or sid not in table.systems:
            table.systems[sid] = cmds
        exts = tuple(sorted({e.lower() for e in (s.findtext("extension") or "").split()}))
        if exts:
            table.extensions[sid] = exts


def _choices(inst: Install, roms: Path, table: Table) -> None:
    lists = inst.data / "gamelists"
    if not lists.is_dir():
        return
    for gl in sorted(lists.glob("*/gamelist.xml")):
        sid = gl.parent.name
        root = _parse(gl)
        if root is None:
            continue
        label = (root.findtext("alternativeEmulator/label") or "").strip()
        if label:
            table.defaults[sid] = label
        for game in root.iter("game"):
            alt = (game.findtext("altemulator") or "").strip()
            rel = (game.findtext("path") or "").strip()
            if alt and rel:
                rom = os.path.normpath(str(roms / sid / rel[2:] if rel.startswith("./") else rel))
                table.games[rom] = alt


def table(inst: Install) -> Table:
    """Everything this ES-DE knows about emulators, as an emulators.Table to lay over the defaults."""
    t = Table(es_path=str(inst.es_path) if inst.es_path else None)
    if inst.es_path is not None:
        bundled = inst.es_path / "resources" / "systems" / inst.os_name
        _find_rules(_parse(bundled / "es_find_rules.xml"), t)
        _systems(_parse(bundled / "es_systems.xml"), t, replace=True)
    custom = inst.data / "custom_systems"
    _find_rules(_parse(custom / "es_find_rules.xml"), t)
    _systems(_parse(custom / "es_systems.xml"), t, replace=True)
    roms, _ = folders(inst)
    _choices(inst, roms, t)
    log.info("ES-DE: %d systems, %d emulators, %d system choices, %d game choices",
             len(t.systems), len(t.find), len(t.defaults), len(t.games))
    return t
