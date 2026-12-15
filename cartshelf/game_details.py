"""Description, genre, players and developer of ONE game, from the gamelist.xml the user already has (ES-DE gap #4,
owner's pick B, 2026-11-28). Read only when Info opens: the library scan and its cache are untouched. Read-only,
nothing is downloaded or written.

Which file: the same the scan uses (library._scan_folder): a gamelist.xml in the game's folder or above it (Knulli's own,
paths relative to that folder); where a folder has none with games, on the PC ES-DE's (library.EXTRA_GAMELISTS,
<root>/<folder name>/gamelist.xml, read leniently). A file only in the cloud is not opened. A link game (Steam, Epic,
programs) has no gamelist. Never raises: no details = None, and Info looks as it did before.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from . import library

log = logging.getLogger(__name__)

FIELDS = ("desc", "genre", "players", "developer")
LEVELS = 4                       # the game's folder and the ones above it that are looked at
MAX_BYTES = 40 * 1024 * 1024     # a bigger "gamelist" isn't opened
MOST = {"desc": 6000, "genre": 200, "players": 40, "developer": 200}      # characters kept
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏ -‮﻿]")


def clean(words, most: int) -> str:
    """One run of text: control and direction characters out, white space (and line breaks) to single spaces."""
    return " ".join(CONTROL.sub("", str(words or "")).split())[:most].rstrip()


def _norm(path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _root_of(file: Path, lenient: bool):
    import xml.etree.ElementTree as ET   # here, not at the top: a start loads this module, only a game's details read XML (lean imports, 2026-12-05)
    try:
        if not file.is_file() or library.cloud_only(file) or file.stat().st_size > MAX_BYTES:
            return None
        return library._lenient(file) if lenient else ET.parse(file).getroot()
    except (ET.ParseError, OSError, ValueError, LookupError) as exc:
        log.warning("%s unreadable: %s", file, exc)
        return None


def _find(root, folder: Path, want: str):
    """(the file has games, this game's entry or None)."""
    any_game = False
    for node in root.iter("game"):
        rel = node.findtext("path")
        if not rel:
            continue
        any_game = True
        if _norm(folder / rel) == want:
            return True, node
    return any_game, None


def _fields(node) -> dict | None:
    got = {f: clean(node.findtext(f), MOST[f]) for f in FIELDS}
    got = {f: v for f, v in got.items() if v}
    return got or None


def read(game) -> dict | None:
    """{"desc", "genre", "players", "developer"} (only the ones the gamelist has), or None."""
    if getattr(game, "uri", ""):
        return None
    try:
        path = Path(game.path)
        want = _norm(path)
        folder = path.parent
        for _ in range(LEVELS):
            root = _root_of(folder / "gamelist.xml", False)
            has_games, node = _find(root, folder, want) if root is not None else (False, None)
            if not has_games:
                for extra in library.EXTRA_GAMELISTS:
                    other = _root_of(Path(extra) / folder.name / "gamelist.xml", True)
                    if other is not None:
                        node = _find(other, folder, want)[1]
                    if node is not None:
                        break
            if node is not None:
                return _fields(node)
            if folder.parent == folder:
                break
            folder = folder.parent
    except Exception as exc:      # noqa: BLE001 - a strange file must never take the Info page down
        log.warning("game details not read: %s", exc)
    return None
