"""A game whose start file was killed and that has ended, while emulatorlauncher still waits (SP 4, 2026-12-28, three times: kill -9 of a
port's .sh, then the game closed; memory running out can do the same). emulatorlauncher reads the start file's output until every
holder of that pipe has closed it, and the port's gptokeyb2 and `tee`, both under process 1 by then, still hold it: the start file stays
a zombie, and CartShelf never comes back.

The in-game watcher looks after a button press (at most every EVERY_S), so nothing wakes up while a game plays: one small read of the
start file's state. Dead but not collected, and still so at a press CHECK_S later: the leftovers of THIS game (its mark, leftovers.py) are ended, but
only when nothing but known helpers is left. Anything else with the mark may be the game itself, still being played: left alone. A Quit
from the menu ends it all (`everything`). procs and leftovers are imported only when one is stuck (1.3 MB less while a game plays). emulatorlauncher is never ended here: it goes on as soon as the pipe is closed."""
from __future__ import annotations

import os
import time

FIRST_S = 10.0             # not in a game's first seconds (its start file may not be there yet)
EVERY_S = 5.0
CHECK_S = 2.0              # dead at two looks this far apart: a normal end is collected at once
# what a port's start file runs beside its game; by the program's name
HELPERS = frozenset(("tee", "cat", "sleep", "gptokeyb", "gptokeyb2", "gptokeyb.armhf", "gptokeyb2.armhf", "seatd", "weston", "Xwayland",
                     "weston-keyboard", "weston-desktop-shell"))


def mark_of(pid, proc: str = "/proc") -> str:
    """The game's mark in emulatorlauncher's own environment, or ""."""
    from . import leftovers
    try:
        with open(os.path.join(proc, str(pid), "environ"), "rb") as f:
            for e in f.read().split(b"\0"):
                if e.startswith(leftovers.MARK_PREFIX):
                    return e[len(leftovers.MARK_PREFIX):].decode("ascii", "replace")
    except OSError:
        pass
    return ""


def waits(t: dict, tree: list, proc: str = "/proc") -> bool:
    """emulatorlauncher has children, and every one of them has ended."""
    from . import procs
    kids = [p for p in tree[1:] if t[p][0] == tree[0]] if tree else []
    return bool(kids) and procs.runs(tree[0], proc) and len(procs.in_state(kids, "Z", proc)) == len(kids)


def end(root: int, proc: str = "/proc", everything: bool = False, sweep=None) -> list:
    """The closed game's leftovers ended (leftovers.sweep's list); [] when there are none or when something else still runs."""
    from . import leftovers, procs
    tok = mark_of(root, proc)
    if not tok or tok == leftovers.ANY:
        return []
    left = [(p, n) for p, n in leftovers.find(tok, proc) if p != root]
    other = [f"{p} {n}" for p, n in left if n not in HELPERS]
    if other and not everything:
        procs.log.info("the start file has ended, but the game may still run: %s: left alone", ", ".join(other[:6]))
        return []
    if not left:
        return []
    done = (sweep or leftovers.sweep)(tok, proc, spare=(root,), late=0.0)
    if done:
        procs.log.info("emulatorlauncher waited for a game that has ended: %s", leftovers.line(done))
    return done


def _stat(pid, proc):
    """(state, ppid, start time) or None."""
    try:
        with open(f"{proc}/{pid}/stat", "rb") as f:
            s = f.read()
        f = s[s.rindex(b")") + 2:].split()
        return f[0], int(f[1]), int(f[19])
    except (OSError, ValueError, IndexError):
        return None


def _launcher(proc):
    """(pid, start time) of the newest emulatorlauncher, and its children's pids."""
    try:
        pids = [d for d in os.listdir(proc) if d.isdigit()]
    except OSError:
        return None, []
    root, parents = None, {}
    for d in pids:
        st = _stat(d, proc)
        if st is None:
            continue
        parents[int(d)] = st[1]
        try:
            with open(f"{proc}/{d}/cmdline", "rb") as f:
                argv = f.read(400).split(b"\0")[:2]
        except OSError:
            continue
        if any(a.rsplit(b"/", 1)[-1] == b"emulatorlauncher" for a in argv) and (root is None or (st[2], int(d)) > (root[1], root[0])):
            root = (int(d), st[2])
    return root, sorted(p for p, pp in parents.items() if root and pp == root[0])


class Look:
    """The watcher's part: woke() each time it woke up anyway (a button pressed or let go). Stuck at two looks, CHECK_S apart or more: ended."""

    def __init__(self, proc: str = "/proc", clock=time.monotonic, end=end):
        self.proc, self.clock, self.end = proc, clock, end
        self.next, self.seen = clock() + FIRST_S, None
        self.start_file = None                 # its pid, once found

    def woke(self) -> None:
        now = self.clock()
        if now < self.next:
            return
        self.next = now + EVERY_S
        if self.start_file is not None:
            st = _stat(self.start_file, self.proc)
            if st is not None and st[0] != b"Z":
                return                          # (the usual case: one small read)
        before, self.seen = self.seen, self._stuck()
        if self.seen and self.seen == before:  # (the same one, not the next game's)
            self.end(self.seen[0], self.proc)
        elif self.seen:
            self.next = now + CHECK_S

    def _stuck(self):
        """(pid, start time) of an emulatorlauncher whose children have all ended, else None."""
        root, kids = _launcher(self.proc)
        self.start_file = kids[0] if kids else None
        states = [_stat(p, self.proc) for p in kids]
        return root if kids and all(st is not None and st[0] == b"Z" for st in states) else None
