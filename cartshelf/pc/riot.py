"""Riot Games' games on the PC (owner, 2026-11-25). Read only, and only these:
  C:\\ProgramData\\Riot Games\\RiotClientInstalls.json: where the Riot Client is ("rc_live", "rc_default")
  C:\\ProgramData\\Riot Games\\Metadata\\<product>.<patchline>\\<product>.<patchline>.product_settings.yaml: two lines of it, "product_install_full_path"
  and "shortcut_name", found by their name (no YAML library; nothing else of the file is kept)
Nothing else of Riot's is opened: no .db, no machine.cfg, nothing in AppData, no process, no window, no anti-cheat. Started as the game's own Start-menu
shortcut starts it: RiotClientServices.exe (from RiotClientInstalls.json, looked up again at each start) --launch-product=<product>
--launch-patchline=<patchline>, handed to Windows' "open" (ShellExecute: no process handle is kept, nothing is waited for). The shortcut itself is never
opened (UI's review, 2026-11-25: one of the same name could point anywhere); that it is there is only the sign the game is installed. The client signs in,
updates and starts the game with its anti-cheat; CartShelf doesn't skip, hide or close any of it. No play time: no process is watched, as for Steam and Epic.
Riot Games and its game names are trademarks of Riot Games, Inc.; CartShelf isn't made or endorsed by Riot Games.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from ..library import LinkGame
from ..systems import PC_SYSTEMS

log = logging.getLogger(__name__)

SYSTEM = next(s for s in PC_SYSTEMS if s.id == "riot")
KEY = re.compile(r'^\s*(product_install_full_path|shortcut_name)\s*:\s*"?(.*?)"?\s*$')
FOLDER = re.compile(r"^([a-z0-9_]+)\.([a-z0-9_]+)$", re.I)
BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]|^\.|\.\.|[. ]$')       # a shortcut's name: one file name, not a path (review, 2026-11-25)


def plain_name(name: str) -> str:
    """The name, if it is a plain file name ("VALORANT"); "" if it would reach another folder or isn't a name Windows keeps."""
    return "" if not name or len(name) > 120 or BAD_NAME.search(name) else name


def base() -> Path:
    return Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Riot Games"


def client(root: Path | None = None) -> Path | None:
    """RiotClientServices.exe, from RiotClientInstalls.json; None = no Riot Client."""
    root = root or base()
    try:
        data = json.loads((root / "RiotClientInstalls.json").read_text(encoding="utf-8-sig", errors="replace"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    for key in ("rc_live", "rc_default"):
        value = data.get(key)
        if isinstance(value, str) and os.path.basename(value.replace("/", os.sep)).lower() == EXE.lower():   # (only the client: UI's review)
            p = Path(value)
            try:
                if p.is_file():
                    return p
            except OSError:
                continue
    return None


def _settings(yaml: Path) -> dict:
    """Only the two lines."""
    out = {}
    try:
        with open(yaml, encoding="utf-8", errors="replace") as f:
            for line in f.read(1 << 18).splitlines():
                m = KEY.match(line)
                if m and m.group(1) not in out:
                    out[m.group(1)] = m.group(2).strip()
    except OSError:
        return {}
    return out


def installed(root: Path | None = None) -> list:
    """[{product, patchline, name, dir}] of the games whose settings name an install folder that is there."""
    root = root or base()
    out = []
    try:
        folders = sorted(p for p in (root / "Metadata").iterdir() if p.is_dir())
    except OSError:
        return []
    for folder in folders:
        m = FOLDER.match(folder.name)
        if not m:
            continue
        got = _settings(folder / f"{folder.name}.product_settings.yaml")
        where = got.get("product_install_full_path", "")
        if not where:
            continue                                     # (the client itself has no such file: not a game)
        try:
            there = Path(where).is_dir()
        except OSError:
            there = False
        if not there:
            continue
        name = got.get("shortcut_name", "")
        name = plain_name(name[:-4] if name.lower().endswith(".lnk") else name)
        out.append({"product": m.group(1).lower(), "patchline": m.group(2).lower(), "name": name or m.group(1).replace("_", " ").title(), "dir": Path(where)})
    return out


def launcher_installed() -> bool:
    return client() is not None


EXE = "RiotClientServices.exe"
SCHEME = "riot:"           # a game's uri: riot:<product>.<patchline> (no registered scheme: only start() below opens it)


def shortcut(name: str) -> Path | None:
    """The game's own Start-menu shortcut (Riot's installer makes one): only the sign that the game is installed. Never opened."""
    if not plain_name(name):
        return None                                      # (never a path: "..\..\x" would find any .lnk on the disk)
    menu = r"Microsoft\Windows\Start Menu\Programs"
    for env in ("ProgramData", "APPDATA"):
        root = os.environ.get(env)
        if not root:
            continue
        top = Path(root) / menu
        for p in (top / "Riot Games" / f"{name}.lnk", top / f"{name}.lnk"):
            try:
                if p.is_file() and _inside(p, top):
                    return p
            except OSError:
                continue
    return None


def _inside(p: Path, top: Path) -> bool:
    """p, resolved (links and junctions followed), still in the Start Menu folder `top` itself or its Riot Games folder: no way out."""
    try:
        got, home = os.path.normcase(str(p.resolve(strict=True).parent)), os.path.normcase(str(top.resolve(strict=True)))
    except (OSError, RuntimeError):
        return False
    return got in (home, os.path.join(home, os.path.normcase("Riot Games")))


def games() -> dict:
    """{"riot": [LinkGame]}; {} without the client. A game without its Start-menu shortcut isn't listed (said once in the log)."""
    if client() is None:
        return {}
    out = []
    for g in installed():
        lnk = shortcut(g["name"])
        if lnk is None:
            log.info("riot: %s has no Start-menu shortcut: not listed", g["product"])
            continue
        ident = f"{g['product']}.{g['patchline']}"
        out.append(LinkGame(SYSTEM, g["dir"], g["name"], None, f"riot:{ident}", uri=SCHEME + ident))
    return {"riot": out} if out else {}


def command(uri: str) -> tuple | None:
    """(RiotClientServices.exe, its arguments) for a riot: uri; None = not one, a name that isn't letters / digits / _, or no Riot Client now."""
    if not uri.lower().startswith(SCHEME):
        return None
    m = FOLDER.fullmatch(uri[len(SCHEME):])          # (fullmatch: not even a line end after it)
    exe = client() if m else None
    if exe is None:
        return None
    return exe, f"--launch-product={m.group(1).lower()} --launch-patchline={m.group(2).lower()}"


def start(uri: str, startfile=None) -> tuple:
    """Start a Riot game: (ok, message) as launcher.open_uri."""
    got = command(uri)
    if got is None:
        return False, "Couldn't start it: is the Riot Client still installed?"
    exe, args = got
    try:
        (startfile or os.startfile)(str(exe), "open", args, str(exe.parent))   # noqa: S606 - the Riot Client's own launch, as its shortcut does
    except (OSError, AttributeError, TypeError) as exc:
        log.warning("riot: not started: %s", exc)
        return False, "Couldn't start the Riot Client: is it still installed?"
    return True, ""
