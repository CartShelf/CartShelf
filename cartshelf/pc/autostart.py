"""Start CartShelf when Windows starts: a per-user setting that is NEVER on unless the user switches it on
(owner, 2026-11-22).

On: one value in HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run, named "RetroShelf",  [RENAME-STEP2]
holding the quoted path of the installed RetroShelf.exe. Off: that value is removed (and the uninstaller  [RENAME-STEP2]
removes it too). Nothing else ever writes it: no default, no first start, no migration, no installer task, no
self-test. Only the frozen RetroShelf.exe can switch it on (a Python dev run would register python.exe).  [RENAME-STEP2]
The setting's state IS that registry value (nothing in config.json), so it can't drift.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "CartShelf"
OLD_VALUE = "RetroShelf"                        # the value before the rename: moved to VALUE once (migrate)  # RENAME-STEP2


def _winreg():
    if not sys.platform.startswith("win"):
        return None
    import winreg
    return winreg


def exe_path() -> Path | None:
    """The running RetroShelf.exe, or None for a Python run (dev / tests)."""  # RENAME-STEP2
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    return None


def available() -> bool:
    return _winreg() is not None and exe_path() is not None


def _read(reg, name: str) -> str:
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY) as k:
            value, _ = reg.QueryValueEx(k, name)
        return value or ""
    except OSError:
        return ""


def is_on(reg=None) -> bool:
    reg = reg or _winreg()
    if reg is None:
        return False
    return bool(_read(reg, VALUE) or _read(reg, OLD_VALUE))


def migrate(reg=None, exe: Path | None = None) -> bool:
    """The rename (2026-11-28): the user's "Start with Windows" from before (the value "RetroShelf") becomes the value "CartShelf",
    pointing at this CartShelf.exe (or, run from Python, at what it said), and the old value goes. The user's choice is kept as it
    was: nothing is switched on that wasn't. True = moved."""
    reg = reg or _winreg()
    if reg is None:
        return False
    old = _read(reg, OLD_VALUE)
    if not old:
        return False
    exe = exe or exe_path()
    with reg.CreateKey(reg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if not _read(reg, VALUE):
            reg.SetValueEx(k, VALUE, 0, reg.REG_SZ, f'"{exe}"' if exe else old)
        reg.DeleteValue(k, OLD_VALUE)
    log.info("start with Windows: moved to the new name (%s)", VALUE)
    return True


def set_on(on: bool, reg=None, exe: Path | None = None) -> None:
    """Switch it on (the user's own choice) or off. Raises ValueError when it can't be switched on here."""
    reg = reg or _winreg()
    if reg is None:
        raise ValueError("Only on Windows")
    if on:
        exe = exe or exe_path()
        if exe is None:
            raise ValueError("Only from the installed RetroShelf.exe")  # RENAME-STEP2
        with reg.CreateKey(reg.HKEY_CURRENT_USER, RUN_KEY) as k:
            reg.SetValueEx(k, VALUE, 0, reg.REG_SZ, f'"{exe}"')
        log.info("start with Windows: on (%s)", exe)
        return
    for name in (VALUE, OLD_VALUE):
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE) as k:
                reg.DeleteValue(k, name)
            log.info("start with Windows: off")
        except FileNotFoundError:
            pass   # already off
