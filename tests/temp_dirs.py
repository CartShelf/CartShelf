"""A temp folder of a test's own that goes when the test is done, even while the app's background writers are still finishing in it.

Full suites on Windows (2026-11-30 to 2026-12-04): test_cart_shuffle, test_welcome and test_trash_pages failed in teardown, not in
what they check: TemporaryDirectory.cleanup hit "[WinError 145] The directory is not empty" on data/cache or the folder itself.
An App's daemon threads (label cache, shell writer, quiet rescan, blur and size caches) can write one more file into data/cache
while the folder is being removed, and Windows refuses to remove a folder that got a new file. So the removal is tried again
for up to WAIT seconds (the writers finish in well under that), and only past that is what's left handed to the system's temp
cleanup, with a line on stderr: a slow writer never fails a test that passed. What the tests check is unchanged.

    root = temp_dirs.own(self)         # in setUp: a new folder named after the test, removed after every later cleanup
"""
from __future__ import annotations

import atexit
import os
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

WAIT = 15.0          # s: the removal is tried again this long
STEP = 0.1
_MADE: list = []     # every folder own() made in this run: swept once more as the tests end (sweep)


def own(test, wait: float = WAIT) -> Path:
    """A new temp folder for this test (its name in the folder's, so one left behind says whose it was). Removed when the test is
    done; register it before anything that writes into it, so its removal runs after their cleanups (addCleanup is last-in,
    first-out)."""
    name = test.id().rsplit(".", 1)[-1][:40]
    path = tempfile.mkdtemp(prefix=f"cs-{name}-")
    if not _MADE:
        atexit.register(sweep)
    _MADE.append(path)
    test.addCleanup(remove, path, wait)
    return Path(path)


def sweep() -> list:
    """As the test run ends: a folder a late writer made again after its test removed it (full suite 2026-12-05: a test's
    data/cache/launcher_icons, written by the PC build's icon thread after the folder was gone) goes too. Never an error."""
    back = [p for p in _MADE if os.path.exists(p)]
    for p in back:
        shutil.rmtree(p, ignore_errors=True)
    _MADE.clear()
    return back


def _writable(func, path, _exc):
    """rmtree's onerror: a read-only file is made writable and tried once more (as TemporaryDirectory does); else the error stands."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except FileNotFoundError:
        pass                     # gone meanwhile: that's what we wanted
    except OSError:
        raise


def remove(path, wait: float = WAIT) -> bool:
    """The folder and everything in it, tried again while a background writer still adds files. True when it's gone."""
    end = time.monotonic() + wait
    while True:
        try:
            shutil.rmtree(path, onerror=_writable)
        except FileNotFoundError:
            pass
        except OSError:
            if time.monotonic() < end:
                time.sleep(STEP)
                continue
        if not os.path.exists(path):
            return True
        if time.monotonic() >= end:
            break
        time.sleep(STEP)
    shutil.rmtree(path, ignore_errors=True)
    left = os.path.exists(path)
    if left:
        sys.stderr.write(f"temp_dirs: {path} still held after {wait:.0f} s; left for the system's temp cleanup\n")
    return not left
