"""Installed Steam games, read from Steam's own files; no sign-in (PC/Lite split step 4, 2026-11-22).

Where Steam is: Windows registry HKCU\\Software\\Valve\\Steam\\SteamPath (fallback HKLM
WOW6432Node ...\\InstallPath); Mac ~/Library/Application Support/Steam; Linux ~/.local/share/Steam,
~/.steam/steam or the Flatpak folder.
Libraries: <steam>/steamapps/libraryfolders.vdf ("path" of each entry; Valve KeyValues text).
Games: <library>/steamapps/appmanifest_<appid>.acf: appid, name, StateFlags (bit 4 = fully
installed), installdir, LastPlayed. Read as UTF-8 (names with curly quotes broke under the
Windows code page). Tools (redistributables, SteamVR, Proton, runtimes) are skipped.
Launch: steam://rungameid/<appid>, opened by launcher.open_uri.
Cover: <steam>/appcache/librarycache/<appid>/library_600x900.jpg (newer Steam keeps some in a
hashed subfolder), else the capsule, else the wide header; none = our printed title label.
Wide art (2026-11-22, "art for every label shape"): header / library_header (with the title), else library_hero, as a "shape"
choice so a Steam game put on a wide cart (SNES / GBA / Master System) gets it (shapes.best_choice). Read from Steam's
own cache at runtime only; nothing is copied.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from .. import safe_fs
from ..library import LinkGame
from ..systems import PC_SYSTEMS
from . import steam_trailers

log = logging.getLogger(__name__)

SYSTEM = next(s for s in PC_SYSTEMS if s.id == "steam")
INSTALLED = 4   # StateFlags bit: fully installed
TOOL_IDS = {"228980", "250820", "1070560", "1391110", "1628350", "1493710", "2180100", "961940",
            "1054830", "1113280", "1245040", "1420170", "1580130", "1887720", "2348590", "2805730"}
TOOL_PREFIXES = ("steamworks common", "steam linux runtime", "proton ", "steamvr")
COVER_NAMES = ("library_600x900", "library_capsule", "header", "library_header")
WIDE_NAMES = ("header", "library_header", "library_hero")   # the header carries the title; the hero has none
HERO_NAMES, LOGO_NAMES = ("library_hero",), ("logo",)       # "logo over background" (art.shape_pick, label_fit.compose)


# -- Valve KeyValues ("VDF") --------------------------------------------------------------------

def parse_vdf(text: str) -> dict:
    """Valve's KeyValues text as nested dicts: "key" "value" and "key" { ... }. Unquoted words,
    // comments and the \\\\ \\" \\n escapes are handled; a later duplicate key wins."""
    tokens = _tokens(text)
    root: dict = {}
    stack = [root]
    key = None
    for tok, quoted in tokens:
        if not quoted and tok == "{":
            child: dict = {}
            stack[-1][key if key is not None else ""] = child
            stack.append(child)
            key = None
        elif not quoted and tok == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif key is None:
            key = tok
        else:
            stack[-1][key] = tok
            key = None
    return root


def _tokens(text: str):
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j + 1
        elif c in "{}":
            yield c, False
            i += 1
        elif c == '"':
            out = []
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    out.append({"n": "\n", "t": "\t"}.get(nxt, nxt))
                    i += 2
                else:
                    out.append(text[i])
                    i += 1
            i += 1
            yield "".join(out), True
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '{}"':
                j += 1
            yield text[i:j], True
            i = j


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


# -- finding Steam --------------------------------------------------------------------------------

def _registry_root():
    try:
        import winreg
    except ImportError:
        return None
    for hive, key, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(hive, key) as k:
                value, _ = winreg.QueryValueEx(k, name)
            if value:
                return Path(value)
        except OSError:
            continue
    return None


def candidates(platform: str | None = None, home: Path | None = None) -> list:
    """Where Steam may be on this platform, best first (registry on Windows)."""
    platform = platform or sys.platform
    home = home or Path.home()
    if platform.startswith("win"):
        found = _registry_root()
        pf = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        return ([found] if found else []) + [Path(pf) / "Steam"]
    if platform == "darwin":
        return [home / "Library" / "Application Support" / "Steam"]
    return [home / ".local" / "share" / "Steam", home / ".steam" / "steam",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam"]


def find_root(platform: str | None = None, home: Path | None = None) -> Path | None:
    for root in candidates(platform, home):
        if (root / "steamapps").is_dir():
            return root
    return None


def library_paths(root: Path) -> list:
    """Every Steam library folder, Steam's own folder first, no duplicates."""
    paths = [root]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    try:
        data = parse_vdf(_read(vdf))
    except OSError:
        data = {}
    folders = data.get("libraryfolders") or data.get("LibraryFolders") or {}
    for entry in folders.values():
        p = entry.get("path") if isinstance(entry, dict) else (entry if isinstance(entry, str) else None)
        if p and safe_fs.exists(p):
            paths.append(Path(p))
    out, seen = [], set()
    for p in paths:
        k = os.path.normcase(os.path.normpath(str(p)))
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


# -- games ----------------------------------------------------------------------------------------

def _is_tool(appid: str, name: str) -> bool:
    return appid in TOOL_IDS or name.casefold().startswith(TOOL_PREFIXES)


def installed(root: Path) -> list:
    """[{appid, name, dir, last_played}] of fully installed games (tools skipped), by name."""
    games = {}
    for lib in library_paths(root):
        for acf in sorted((lib / "steamapps").glob("appmanifest_*.acf")):
            try:
                state = parse_vdf(_read(acf)).get("AppState", {})
            except OSError as exc:
                log.warning("steam manifest %s unreadable: %s", acf.name, exc)
                continue
            appid, name = str(state.get("appid", "")), state.get("name", "")
            try:
                flags = int(state.get("StateFlags", "0"))
            except ValueError:
                flags = 0
            if not appid or not name or not flags & INSTALLED or _is_tool(appid, name):
                continue
            try:
                played = int(state.get("LastPlayed", "0"))
            except ValueError:
                played = 0
            games[appid] = {"appid": appid, "name": name, "last_played": played,
                            "dir": lib / "steamapps" / "common" / state.get("installdir", "")}
    return sorted(games.values(), key=lambda g: g["name"].casefold())


def cover(root: Path, appid: str) -> Path | None:
    """The best picture Steam keeps for this game in its own cache, or None."""
    return _first(root, appid, COVER_NAMES, "library_600x900")


def wide(root: Path, appid: str) -> Path | None:
    """Steam's wide picture of this game (the header with its title, else the hero), or None."""
    return _first(root, appid, WIDE_NAMES, "header")


def hero(root: Path, appid: str) -> Path | None:
    """Steam's background art for this game (no title on it), or None."""
    return _first(root, appid, HERO_NAMES, "library_hero")


def logo(root: Path, appid: str) -> Path | None:
    """Steam's transparent logo for this game, or None."""
    return _first(root, appid, LOGO_NAMES, "logo", exts=(".png",))


def _first(root: Path, appid: str, names, flat_name: str, exts=(".jpg", ".png")) -> Path | None:
    folder = root / "appcache" / "librarycache" / appid
    if not folder.is_dir():
        flat = root / "appcache" / "librarycache" / f"{appid}_{flat_name}{exts[0]}"   # older Steam
        return flat if flat.is_file() else None
    for stem in names:
        for ext in exts:
            direct = folder / (stem + ext)
            if direct.is_file():
                return direct
        nested = sorted(folder.glob(f"*/{stem}.*"))
        if nested:
            return nested[0]
    return None


def games(root: Path | None = None) -> dict:
    """library.scan source: {"steam": [LinkGame]} (empty when Steam isn't installed)."""
    root = root or find_root()
    if root is None:
        return {}
    out = []
    for g in installed(root):
        art = cover(root, g["appid"])
        broad = wide(root, g["appid"])
        choices = ((("art", art),) if art else ()) + ((("shape", broad),) if broad and broad != art else ())
        back, mark = hero(root, g["appid"]), logo(root, g["appid"])
        if back and mark:          # both, or neither: compose needs the pair (never a label on their own)
            choices += (("hero", back), ("logoart", mark))
        out.append(LinkGame(SYSTEM, g["dir"], g["name"], art, f"steam:{g['appid']}",
                            "art", choices,
                            video=steam_trailers.source_for(g["appid"]),
                            uri=f"steam://rungameid/{g['appid']}"))
    log.info("steam: %d games in %s", len(out), root)
    return {"steam": out}
