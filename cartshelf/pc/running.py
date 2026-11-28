"""PC: "is CartShelf running?" without looking at any process (manager, 2026-11-25: with Riot's games and Vanguard on the
owner's PC, nothing of ours lists, opens or touches other programs' processes).

CartShelf PC holds a named mutex while it runs (hold(), from main.py on the PC build; Windows lets it go when CartShelf
ends, also after a crash). Others of ours (the Scrape Helper) ask whether that name exists (is_running(): OpenMutexW,
which looks the name up and opens nothing else). A second CartShelf start knows it is the second (second(): the name was already there) and pc/single.py decides
what it does.
"""
from __future__ import annotations

import sys

NAME = "Local\\CartShelf-running"           # this Windows session's; never Global\ (that would need rights)
OLD_NAME = "Local\\RetroShelf-running"      # the name before the rename: held too (an older Scrape Helper asks for it), and asked for  # RENAME-STEP2
SYNCHRONIZE = 0x00100000
NOT_FOUND = 2                                # ERROR_FILE_NOT_FOUND: no such name, nobody holds it
_HELD: list = []                             # the handle, kept for as long as CartShelf runs
_SECOND: list = [False]                      # the name was already there when this one took it
ALREADY = 183                                # ERROR_ALREADY_EXISTS


def _kernel32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = wintypes.HANDLE
    k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenMutexW.restype = wintypes.HANDLE
    k.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k, ctypes.get_last_error


def hold(kernel=None) -> bool:
    """CartShelf PC, at its start: the name exists from now until it ends. True when held (also when it was already
    there: a second CartShelf holds it too, nothing else changes). Not Windows: nothing to do."""
    if sys.platform != "win32" and kernel is None:
        return False
    if _HELD:
        return True
    try:
        k, last_error = kernel or _kernel32()
        h = k.CreateMutexW(None, False, NAME)        # not owned: it is only a name that exists while we run
        _SECOND[0] = bool(h) and last_error() == ALREADY
        if h:
            old = k.CreateMutexW(None, False, OLD_NAME)
            _SECOND[0] = _SECOND[0] or (bool(old) and last_error() == ALREADY)    # (a RetroShelf from before the rename runs)
            if old:
                _HELD.append(old)
    except (AttributeError, OSError):
        return False
    if not h:
        return False
    _HELD.append(h)
    return True


def second() -> bool:
    """Another CartShelf already held the name when this one started (asked after hold())."""
    return _SECOND[0]


def let_go(kernel=None) -> None:
    """Tests (and a clean ending): the name goes when no one holds it any more."""
    while _HELD:
        h = _HELD.pop()
        try:
            (kernel or _kernel32())[0].CloseHandle(h)
        except (AttributeError, OSError):
            pass


def is_running(kernel=None):
    """True: a CartShelf PC runs in this Windows session. False: none does. None: Windows couldn't say (the caller
    decides: the Scrape Helper waits rather than risk CartShelf saving over its changes). Not Windows: False."""
    if sys.platform != "win32" and kernel is None:
        return False
    unsure = False
    for name in (NAME, OLD_NAME):                   # (a RetroShelf from before the rename holds only the old name)
        try:
            k, last_error = kernel or _kernel32()
            h = k.OpenMutexW(SYNCHRONIZE, False, name)
        except (AttributeError, OSError):
            return None
        if h:
            k.CloseHandle(h)
            return True
        unsure = unsure or last_error() != NOT_FOUND
    return None if unsure else False
