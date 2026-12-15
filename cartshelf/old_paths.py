"""Saved paths into the settings folder from before the rename (RetroShelf -> CartShelf, 2026-11-28), read as the same file in today's folder.

The handheld's start script copies system/retroshelf into system/cartshelf as it is (device/knulli/CartShelf.sh), so a picture the Cart Editor
saved as /userdata/system/retroshelf/labels/... stays that path in the copied theme.json: it works only while the old folder is there (SP
operator, 2026-11-30). The PC's data move (pc/data_move) and Android's (android/move_data) rewrite such paths once, as they copy; paths saved
by an older build afterwards, or a copy made another way, are not. So the settings files are read through `remap` too, on every build:

- a path into the old folder (the data folder's sibling of the old name: system/retroshelf, %APPDATA%\\RetroShelf, .../0/RetroShelf) becomes
  the same path in the data folder, ONLY when that file is there; else it is kept as it was (the old folder may still hold it: nothing is lost);
- any other value is left alone; run again, nothing changes (idempotent); what changed is saved back by the caller and logged once.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

NAMES = {"cartshelf": "retroshelf", "CartShelf": "RetroShelf"}     # OLD-NAME: the data folder's name before the rename, as each build wrote it


def old_folder(data_dir) -> Path | None:
    """The settings folder of the old name beside `data_dir`, or None when `data_dir` isn't named CartShelf (a test's, a developer's)."""
    d = Path(data_dir)
    old = NAMES.get(d.name)
    return d.with_name(old) if old else None


def _norm(p) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def moved(value, old: Path, new: Path, exists=os.path.exists):
    """`value` as a path in `new` when it is an absolute path into `old` and that file is in `new`; else `value` as it was."""
    if not isinstance(value, str) or not value:
        return value
    try:
        if not os.path.isabs(value):
            return value
    except (TypeError, ValueError):
        return value
    v, o = _norm(value), _norm(old)
    if v != o and not v.startswith(o.rstrip(os.sep) + os.sep):
        return value
    rest = os.path.normpath(value)[len(os.path.normpath(str(old))):].lstrip("\\/")
    there = Path(new) / rest if rest else Path(new)
    return str(there) if exists(there) else value


def remap(data, data_dir, exists=os.path.exists):
    """(data with its old-folder paths moved, how many were). Dicts and lists are walked; keys are left alone."""
    old = old_folder(data_dir)
    if old is None:
        return data, 0
    count = [0]

    def walk(obj):
        if isinstance(obj, dict):
            return {k: walk(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [walk(v) for v in obj]
        if isinstance(obj, str):
            got = moved(obj, old, Path(data_dir), exists)
            if got != obj:
                count[0] += 1
            return got
        return obj
    out = walk(data)
    return out, count[0]


def said(name: str, n: int, old) -> None:
    """The log line (once per file: the file is saved with the new paths)."""
    log.info("%s: %d saved path%s from %s now point into the CartShelf folder", name, n, "" if n == 1 else "s", old)
