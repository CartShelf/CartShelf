"""Compressed swap (zram) that a game turned on and left on.

Many ports turn zram on for themselves and off again in their launcher's last lines. A launcher that was killed (Knulli's MENU + START,
a crash, a Quit it was too slow for) leaves it on; SP 4, 2026-12-28: a game's 512 MB stayed, the next game took them for its own 768 MB and
ran out of memory. So /proc/swaps is noted before each game (the start loop, or CartShelf for "Stay open") and compared after it.

Turned off is only what ALL of this is true for:
- a /dev/zramN that isn't in the note: never a swap that was there before the game, never a file or a partition;
- it is still on GRACE_S after the game (a port's own watcher may be about to do it: some look every 5 s). Two swapoffs at once
  are harmless: the kernel refuses the second. While someone else's swapoff runs it is waited for (BUSY_WAIT_S), then looked at again;
- no game runs any more, not even one behind the scenes (a game mark in its environment, or an emulatorlauncher);
- what is in it fits into free memory with ROOM_KB to spare.
Otherwise it stays on, the log says why, and it is asked again every AGAIN_S for a while, then before the next game (--now: without the
grace, once; the note stays until then).

    python3 -S -m cartshelf.ingame.swaps NOTE [--now]        prints the lines for the log
"""
from __future__ import annotations

import os
import re
import sys
import time

SWAPS = "/proc/swaps"
MEMINFO = "/proc/meminfo"
SYS_BLOCK = "/sys/block"
NOTE = "/tmp/cartshelf_swaps"           # (in RAM: gone at power-on, as the swaps are)
GRACE_S = 8.0
GAME_WAIT_S = 60.0                      # a game still closing is waited for this long
OFF_WAIT_S = 20.0                       # then the swapoff goes on by itself
BUSY_WAIT_S = 300.0                     # the port's own swapoff, still at it (before the next game: BUSY_NOW_S)
BUSY_NOW_S = 10.0
AGAIN_S, AGAIN_N = 30.0, 10             # one that couldn't go (too little memory, a swapoff that was cut off): asked again
ROOM_KB = 100 * 1024
ZRAM = re.compile(r"/dev/zram\d+")


def read(path: str = SWAPS) -> dict:
    """{name: (size KB, used KB)} of the swaps in a /proc/swaps (or a note of one); {} when it can't be read."""
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f.read().splitlines()[1:]:
                w = line.split()
                if len(w) >= 4 and w[-3].isdigit() and w[-2].isdigit():
                    out[w[0]] = (int(w[-3]), int(w[-2]))
    except OSError:
        pass
    return out


def note(path: str = NOTE, swaps: str = SWAPS) -> None:
    """Before a game: what is on. A note still there (a game's swap that couldn't go yet) stays: it is the one from before that."""
    if os.path.exists(path):
        try:
            os.utime(path, (time.time(), time.time()))                # (a round of back() still at that game sees it and ends)
        except OSError:
            pass
        return
    try:
        with open(swaps, "rb") as f:
            data = f.read()
        with open(path + ".part", "wb") as f:
            f.write(data)
        from pathlib import Path
        from .. import safe_fs
        safe_fs.replace(Path(path + ".part"), path)
    except OSError:
        pass


def new(path: str = NOTE, swaps: str = SWAPS) -> dict:
    """The zram swaps on now that weren't when the note was made. {} without a note that can be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            if not f.read(8).startswith("Filename"):
                return {}
    except OSError:
        return {}
    before = read(path)
    return {n: v for n, v in read(swaps).items() if n not in before and ZRAM.fullmatch(n)}


def words(on: dict) -> str:
    """For the log: "/dev/zram0, 767 MB, 574 MB of it used", or "none"."""
    return "; ".join(f"{n}, {size // 1024} MB, {used // 1024} MB of it used" for n, (size, used) in sorted(on.items())) or "none"


def _which(path: str):
    try:
        st = os.stat(path)
        return st.st_ino, st.st_mtime_ns
    except OSError:
        return None


def games(proc: str = "/proc") -> list:
    """Names of the game processes still running, CartShelf's own helpers of an ended game aside (remap._only_ours)."""
    from . import leftovers, procs, remap
    out = [name for pid, name in leftovers.find(leftovers.ANY, proc) if not remap._only_ours(pid, proc)]
    t = procs.table(proc)
    return out + ["emulatorlauncher" for _ in procs.game_tree(t)[:1]]


def busy(name: str, proc: str = "/proc") -> bool:
    """A swapoff of this device runs (or one of all: -a)."""
    from . import leftovers, procs
    return any(leftovers.is_swapoff(argv) and (name in argv or "-a" in argv) and procs.runs(p, proc)
               for p, (_, _, argv) in procs.table(proc).items())


def _free_kb(path: str) -> int:
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return 0


def _swapoff(name: str) -> str:
    """"" when it went, else why not. Never killed: a signal in the middle leaves the swap on."""
    import subprocess
    try:
        p = subprocess.Popen(["swapoff", name], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             start_new_session=True)
    except OSError as exc:
        return str(exc)
    try:
        err = p.communicate(timeout=OFF_WAIT_S)[1]
    except subprocess.TimeoutExpired:
        return f"swapoff still busy after {OFF_WAIT_S:.0f} s"
    return "" if p.returncode == 0 else (err.decode("utf-8", "replace").strip()[-120:] or f"swapoff ended with {p.returncode}")


def _reset(name: str, sys_block: str) -> None:
    """The device's memory given back, as the ports' own scripts do (the kernel refuses while it is in use)."""
    try:
        with open(os.path.join(sys_block, os.path.basename(name), "reset"), "w", encoding="ascii") as f:
            f.write("1")
    except OSError:
        pass


def back(path: str = NOTE, now: bool = False, swaps: str = SWAPS, again: int = AGAIN_N, sleep=time.sleep, say=None, **kw) -> list:
    """After a game: the rules above, asked again while something stays on. Returns the lines for the log (the same words once); `say`
    gets each one at once."""
    out: list = []
    mine = _which(path)
    if say is not None and not now:       # (always one line: a log without any means that this never ran)
        say(f"swap after the game: its own still on: {words(new(path, swaps))}" if mine is not None
            else "swap after the game: there is no note from before it, so nothing is touched")
    for n in range(1 if now else 1 + again):
        if n:
            sleep(AGAIN_S)
            if _which(path) != mine:      # (the next game has started)
                break
        lines = _once(path, now, swaps, sleep=sleep, **kw)
        for ln in lines:
            if ln not in out:
                out.append(ln)
                if say is not None:
                    say(ln)
        if not new(path, swaps):
            break
    return out


def _once(path: str, now: bool, swaps: str, meminfo: str = MEMINFO, sys_block: str = SYS_BLOCK, running=games, busy=busy,
          off=_swapoff, sleep=time.sleep, clock=time.monotonic) -> list:
    """One round. The note goes when nothing of the game is left on."""
    out = []
    start, mine = clock(), _which(path)
    while not now and new(path, swaps) and clock() - start < GRACE_S:
        sleep(0.5)
    alive: list = []
    while new(path, swaps):
        alive = running()
        if _which(path) != mine:          # (the next game has started, with a note of its own: this one's round is over)
            return out
        if not alive or now or clock() - start >= GRACE_S + GAME_WAIT_S:
            break
        sleep(1.0)
    waited = clock()
    while any(busy(n) for n in new(path, swaps)) and clock() - waited < (BUSY_NOW_S if now else BUSY_WAIT_S):
        sleep(1.0)
        if _which(path) != mine:
            return out
    left = new(path, swaps)
    for name, (size, used) in sorted(left.items()):
        what = words({name: (size, used)})
        if alive:
            out.append(f"swap left on by a game ({what}): not touched, a game still runs ({', '.join(sorted(set(alive))[:3])})")
            continue
        free = _free_kb(meminfo)
        if used + ROOM_KB > free:
            out.append(f"swap left on by a game ({what}): not touched, only {free // 1024} MB of memory free")
            continue
        t = clock()
        why = off(name)
        while why and name in read(swaps) and clock() - t < 5.0:      # (refused: someone else may be at it just now)
            sleep(0.2)
        if name not in read(swaps):       # (gone, whoever did it)
            _reset(name, sys_block)
            out.append(f"swap left on by a game turned off ({what}) in {clock() - t:.1f} s")
        else:
            out.append(f"swap left on by a game ({what}): still on, {why or 'swapoff said it worked'}")
    if not new(path, swaps) and (now or not running()):    # (CartShelf was closed under a game that is still starting: its swap may come)
        try:
            os.remove(path)
        except OSError:
            pass
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].startswith("-"):
        print("usage: python3 -S -m cartshelf.ingame.swaps NOTE [--now]", file=sys.stderr)
        return 2
    back(argv[0], now="--now" in argv, say=lambda line: print(line, flush=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
