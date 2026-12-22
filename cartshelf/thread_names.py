"""The helper threads' own names and processor time, so `top -H` can tell them apart (2026-12-22: every thread showed as
"python3"). Python 3.12 names a thread only for itself; Linux shows a name written to /proc/self/task/<id>/comm (15 letters), which any
thread of the process may write. The main thread keeps its name: pidof / pgrep and the start loop look for it."""
from __future__ import annotations

import os
import threading

TASKS = "/proc/self/task"


def tag(thread: threading.Thread | None = None) -> bool:
    """Give a thread (this one) its Python name in the system. False where that isn't possible."""
    t = thread or threading.current_thread()
    if t is threading.main_thread() or not t.native_id:
        return False
    try:
        with open(f"{TASKS}/{t.native_id}/comm", "w", encoding="ascii", errors="replace") as f:
            f.write(t.name[:15])
        return True
    except OSError:                      # (not Linux, or the thread has just ended)
        return False


def times() -> dict:
    """{name: processor seconds so far} of this process's threads (same name = added up); {} where unknown."""
    known = {t.native_id: t.name for t in threading.enumerate()}
    out: dict = {}
    try:
        ids = os.listdir(TASKS)
        tick = os.sysconf("SC_CLK_TCK")
    except (OSError, AttributeError, ValueError):
        return out
    for i in ids:
        try:
            with open(f"{TASKS}/{i}/stat", encoding="utf-8", errors="replace") as f:
                line = f.read()
        except OSError:
            continue
        name = known.get(int(i)) or line[line.index("(") + 1:line.rindex(")")]     # (SDL's, the driver's: their own names)
        rest = line[line.rindex(")") + 2:].split()
        out[name] = out.get(name, 0.0) + (int(rest[11]) + int(rest[12])) / tick
    return out
