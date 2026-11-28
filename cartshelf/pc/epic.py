"""Installed Epic Games Store games, read from the launcher's own files; no sign-in
(PC/Lite split step 6, 2026-11-22). Two launcher layouts are read; both checked on the owner's PC.

NEW per-user launcher (this PC): registry HKCU\\Software\\Epic Games\\EpicGamesLauncher\\AppDataPath
(e.g. %LOCALAPPDATA%\\com.epicgames.eglv2). Its installations.jsonl: line 1 a header, then one JSON
line per write: installationId, complete, dir, namespace, itemId, artifactId (= AppName). Each game
shows up more than once (incomplete, then complete): the LAST line per installationId wins and only
complete ones count. Names are not in that file: they come from the Windows Uninstall entries whose
UninstallString holds com.epicgames.launcher://apps/<namespace>:<itemId>:<AppName>?action=uninstall
(DisplayName); fallback the folder name.
OLD launcher: C:\\ProgramData\\Epic\\EpicGamesLauncher\\Data\\Manifests\\*.item (JSON: DisplayName,
AppName, CatalogNamespace, CatalogItemId, InstallLocation, bIsIncompleteInstall).
Launch: com.epicgames.launcher://apps/<namespace>%3A<itemId>%3A<AppName>?action=launch&silent=true
(old manifests without ids: <AppName> alone).

NEVER read anything else in the launcher's folder (auth, device.json, api.json, settings, the web
cache, logs): they hold logins / tokens. Art: none (Epic's covers only live in its web cache), so
the shelf prints our own title label on the Deck-style shell.
Mac (old layout): ~/Library/Application Support/Epic/EpicGamesLauncher/Data/Manifests. Linux: no
official launcher (Heroic / Legendary: later).
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

from ..library import LinkGame
from ..systems import PC_SYSTEMS

log = logging.getLogger(__name__)

SYSTEM = next(s for s in PC_SYSTEMS if s.id == "epic")
INSTALLS = "installations.jsonl"   # the ONLY file read in the new launcher's data folder
URI_IDS = re.compile(r"com\.epicgames\.launcher://apps/([^?\s\"]+)\?action=uninstall", re.I)


def launch_uri(app_name: str, namespace: str = "", item_id: str = "") -> str:
    ident = ":".join((namespace, item_id, app_name)) if namespace and item_id else app_name
    return f"com.epicgames.launcher://apps/{quote(ident, safe='')}?action=launch&silent=true"


def _norm(p) -> str:
    return os.path.normcase(os.path.normpath(str(p))) if p else ""


# -- the registry (Windows) -----------------------------------------------------------------------

def _app_data_path():
    try:
        import winreg
    except ImportError:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Epic Games\EpicGamesLauncher") as k:
            value, _ = winreg.QueryValueEx(k, "AppDataPath")
        return Path(value) if value else None
    except OSError:
        return None


def uninstall_names() -> dict:
    """{normalised install folder: DisplayName} from the Windows Uninstall entries Epic writes."""
    try:
        import winreg
    except ImportError:
        return {}
    names = {}
    roots = ((winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"))
    for hive, path in roots:
        try:
            parent = winreg.OpenKey(hive, path)
        except OSError:
            continue
        with parent:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(parent, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(parent, sub) as k:
                        vals = {}
                        for name in ("UninstallString", "DisplayName", "InstallLocation"):
                            try:
                                vals[name] = winreg.QueryValueEx(k, name)[0]
                            except OSError:
                                vals[name] = ""
                except OSError:
                    continue
                if URI_IDS.search(str(vals["UninstallString"])) and vals["InstallLocation"]:
                    names[_norm(vals["InstallLocation"])] = vals["DisplayName"]
    return names


# -- the two layouts ------------------------------------------------------------------------------

def read_installations(app_data: Path) -> list:
    """[{dir, namespace, item_id, app_name}] from the new launcher's installations.jsonl."""
    path = Path(app_data) / INSTALLS
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    latest = {}
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("installationId"):
            latest[entry["installationId"]] = entry   # later lines win
    out = []
    for e in latest.values():
        if e.get("complete") and e.get("artifactId") and e.get("dir"):
            out.append({"dir": Path(e["dir"]), "namespace": e.get("namespace", ""),
                        "item_id": e.get("itemId", ""), "app_name": e["artifactId"], "name": None})
    return out


def read_manifests(folder: Path) -> list:
    """The same from the old launcher's Manifests/*.item files."""
    out = []
    for item in sorted(Path(folder).glob("*.item")):
        try:
            m = json.loads(item.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError) as exc:
            log.warning("epic manifest %s unreadable: %s", item.name, exc)
            continue
        if m.get("bIsIncompleteInstall") or not m.get("AppName"):
            continue
        out.append({"dir": Path(m.get("InstallLocation", "")), "namespace": m.get("CatalogNamespace", ""),
                    "item_id": m.get("CatalogItemId", ""), "app_name": m["AppName"],
                    "name": m.get("DisplayName")})
    return out


def launcher_installed() -> bool:
    """The Epic Games Launcher is on this PC (new per-user one or the old one), games or not."""
    data = _app_data_path()
    if data is not None and Path(data).is_dir():
        return True
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    exes = (Path(local) / "Epic Games" / "Launcher" / "EpicGamesLauncher.exe",
            Path(pf86) / "Epic Games" / "Launcher" / "Portal" / "Binaries" / "Win64" / "EpicGamesLauncher.exe")
    return any(p.is_file() for p in exes) or any(Path(f).is_dir() for f in manifest_folders())


def manifest_folders(platform: str | None = None, home: Path | None = None) -> list:
    platform = platform or sys.platform
    home = home or Path.home()
    if platform.startswith("win"):
        pd = os.environ.get("ProgramData", r"C:\ProgramData")
        return [Path(pd) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"]
    if platform == "darwin":
        return [home / "Library" / "Application Support" / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"]
    return []


def installed(app_data: Path | None = None, manifests: list | None = None, names: dict | None = None) -> list:
    """Every installed Epic game from both layouts, one per install folder, by name."""
    app_data = app_data if app_data is not None else _app_data_path()
    found = read_installations(app_data) if app_data else []
    for folder in (manifests if manifests is not None else manifest_folders()):
        found += read_manifests(folder)
    names = names if names is not None else uninstall_names()
    games = {}
    for g in found:
        key = _norm(g["dir"]) or g["app_name"]
        if key in games:
            continue
        g["name"] = g["name"] or names.get(_norm(g["dir"])) or g["dir"].name or g["app_name"]
        games[key] = g
    return sorted(games.values(), key=lambda g: g["name"].casefold())


def games(**kw) -> dict:
    """library.scan source: {"epic": [LinkGame]} (empty when Epic isn't installed)."""
    out = [LinkGame(SYSTEM, g["dir"], g["name"], None, f"epic:{g['app_name']}", "label", (),
                    uri=launch_uri(g["app_name"], g["namespace"], g["item_id"]))
           for g in installed(**kw)]
    if out:
        log.info("epic: %d games", len(out))
    return {"epic": out} if out else {}
