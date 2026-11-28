"""Keep ROM Tools out of the way of games running on the same PC (the owner games on this laptop).

process(): the whole process at "below normal" CPU priority.
background(): the calling thread in Windows' background mode (lowest CPU AND disk priority) until
the with-block ends; used for hashing and copying. Does nothing on other systems.
"""
from __future__ import annotations

import contextlib
import sys

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
THREAD_MODE_BACKGROUND_BEGIN = 0x00010000
THREAD_MODE_BACKGROUND_END = 0x00020000


def process() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass


@contextlib.contextmanager
def background():
    ok = False
    if sys.platform == "win32":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            ok = bool(k32.SetThreadPriority(k32.GetCurrentThread(), THREAD_MODE_BACKGROUND_BEGIN))
        except Exception:
            ok = False
    try:
        yield
    finally:
        if ok:
            try:
                import ctypes
                k32 = ctypes.windll.kernel32
                k32.SetThreadPriority(k32.GetCurrentThread(), THREAD_MODE_BACKGROUND_END)
            except Exception:
                pass
