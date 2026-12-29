"""The running game's processes for the in-game menu: everything under the newest emulatorlauncher (RetroArch; a PortMaster port's
.sh, gptokeyb, westonwrap, seatd, Weston, Xwayland and the game; DraStic's launch.sh ...), freezing them while the menu is open and
ALWAYS unfreezing them, and closing a game the way Knulli does (knulli-es-swissknife --emukill: TERM deepest first, kill -9 to
what is still there after a few seconds). The SP proof test froze trees of 2, 3, 9 and 13 processes cleanly (2026-12-01).
Ports whose gptokeyb map gives MENU (SDL's "guide") its own key are left alone (owner: "Skip those ports": Isaac, Ship of Harkinian).
"""
from __future__ import annotations

import contextlib
import os
import signal
import time


class _Log:
    """logging is imported at the first line, not with this module (the watcher imports it inside the tap wait)."""

    def info(self, msg, *a):
        import logging
        logging.getLogger(__name__).info(msg, *a)


log = _Log()

SIGSTOP = getattr(signal, "SIGSTOP", 19)
SIGCONT = getattr(signal, "SIGCONT", 18)
SIGTERM = getattr(signal, "SIGTERM", 15)
SIGKILL = getattr(signal, "SIGKILL", 9)
LAUNCHER = "emulatorlauncher"


def table(proc: str = "/proc") -> dict:
    """pid -> (ppid, start time, argv list)."""
    out = {}
    for d in os.listdir(proc):
        if not d.isdigit():
            continue
        try:
            with open(os.path.join(proc, d, "stat"), encoding="utf-8", errors="replace") as f:
                s = f.read()
            rest = s[s.rindex(")") + 2:].split()
            with open(os.path.join(proc, d, "cmdline"), "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            out[int(d)] = (int(rest[1]), int(rest[19]), argv)
        except (OSError, ValueError, IndexError):
            pass
    return out


def game_tree(t: dict, me: int | None = None) -> list:
    """The newest emulatorlauncher and everything under it, parents first; never this process."""
    me = os.getpid() if me is None else me
    roots = [p for p, (_, _, argv) in t.items() if p != me and any(os.path.basename(a) == LAUNCHER for a in argv[:2])]
    return game_tree_of(t, max(roots, key=lambda p: (t[p][1], p)), me) if roots else []


def game_tree_of(t: dict, root: int, me: int | None = None) -> list:
    """`root` and everything under it, parents first; never this process. [] when it is gone."""
    if root not in t:
        return []
    me = os.getpid() if me is None else me
    kids: dict = {}
    for p, (pp, _, _) in t.items():
        kids.setdefault(pp, []).append(p)
    order, todo = [], [root]
    while todo:
        p = todo.pop(0)
        if p != me:
            order.append(p)
        todo += sorted(kids.get(p, []))
    return order


def core_path(t: dict, tree: list) -> str:
    """RetroArch's core (its -L argument), or ""."""
    for p in tree:
        argv = t[p][2]
        if argv and os.path.basename(argv[0]) == "retroarch":
            for i, a in enumerate(argv[:-1]):
                if a == "-L":
                    return argv[i + 1]
    return ""


def launch_args(t: dict, tree: list) -> dict:
    """emulatorlauncher's -system / -rom / -emulator / -core."""
    argv = t[tree[0]][2] if tree else []
    out = {}
    for i, a in enumerate(argv[:-1]):
        if a in ("-system", "-rom", "-emulator", "-core"):
            out[a[1:]] = argv[i + 1]
    return out


def kind(t: dict, tree: list) -> str:
    """"retroarch", "port" (a PortMaster .sh) or "standalone" (DraStic, PPSSPP ...)."""
    names = [os.path.basename(a) for p in tree for a in t[p][2][:1]]
    if "retroarch" in names:
        return "retroarch"
    if launch_args(t, tree).get("system") == "ports":
        return "port"
    return "standalone"


def gptk_maps_menu(path: str) -> bool:
    """A gptokeyb map that gives SDL's guide button (MENU on the SP) a key of its own."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                name, eq, value = line.partition("=")
                if eq and name.strip().lower() == "guide" and value.strip() not in ("", '""', "''"):
                    return True
    except OSError:
        pass
    return False


def skipped(t: dict, tree: list) -> bool:
    """A port whose gptokeyb map uses MENU: the in-game menu leaves it alone."""
    for p in tree:
        argv = t[p][2]
        if argv and os.path.basename(argv[0]).startswith("gptokeyb"):
            for i, a in enumerate(argv[:-1]):
                if a == "-c" and gptk_maps_menu(argv[i + 1]):
                    return True
    return False


def send(pids, sig, kill=os.kill) -> list:
    done = []
    for p in pids:
        try:
            kill(p, sig)
            done.append(p)
        except (ProcessLookupError, PermissionError):
            pass
    return done


class Hold:
    """The game's processes frozen on demand (In-game menu "Keep running", owner 2026-12-03: frozen only when the menu has to, e.g.
    drawn into fb0) and unfrozen at the end, whatever happened: freeze() parents first, so nothing new starts; thaw() the same
    processes children first. Freezing twice, or thawing what was never frozen, does nothing."""

    def __init__(self, pids: list, kill=os.kill):
        self.pids, self.kill, self.stopped = list(pids), kill, None

    @property
    def on(self) -> bool:
        return self.stopped is not None

    def freeze(self) -> list:
        if self.stopped is None:
            self.stopped = send(self.pids, SIGSTOP, self.kill)
        return self.stopped

    def thaw(self) -> None:
        if self.stopped is not None:
            stopped, self.stopped = self.stopped, None
            send(list(reversed(stopped)), SIGCONT, self.kill)


@contextlib.contextmanager
def frozen(pids: list, kill=os.kill):
    """Freeze `pids` (parents first, so nothing new starts); whatever happens inside, they are unfrozen."""
    hold = Hold(pids, kill)
    try:
        yield hold.freeze()
    finally:
        hold.thaw()


def in_state(pids, state: str, proc: str = "/proc") -> list:
    """Those of `pids` whose /proc/PID/stat state is `state` (T stopped, D waiting on the disk). Gone or unreadable ones don't count."""
    out = []
    for p in pids:
        try:
            with open(os.path.join(proc, str(p), "stat"), encoding="utf-8", errors="replace") as f:
                s = f.read()
            if s[s.rindex(")") + 2:].split()[0] == state:
                out.append(p)
        except (OSError, ValueError, IndexError):
            pass
    return out


def still_stopped(pids, proc: str = "/proc") -> list:
    """Those of `pids` the kernel shows as stopped (state T in /proc/PID/stat). Gone or unreadable ones count as not stopped."""
    return in_state(pids, "T", proc)


def alive(pids, proc: str = "/proc") -> list:
    """Those of `pids` still in /proc."""
    return [p for p in pids if os.path.exists(os.path.join(proc, str(p)))]


def runs(pid, proc: str = "/proc") -> bool:
    """In /proc and not a zombie: one that has ended but that its parent hasn't collected yet has nothing left to save."""
    return os.path.exists(os.path.join(proc, str(pid))) and not in_state([pid], "Z", proc)


PORT_WAIT_S = 8.0          # a port's launcher may clean up this long after its Quit
SWAPOFF_WAIT_S = 30.0      # longer while its swapoff runs: a signal would end that half-way and leave the swap on
CLOSE_WAIT_S = 4.0         # TERM, then kill -9 to what is still there after this


def launchers(t: dict, tree: list) -> list:
    """The port's own .sh (bash right under emulatorlauncher) and the `tee` its log goes through (exec > >(tee log.txt))."""
    if not tree:
        return []

    def script(argv):
        names = [os.path.basename(a) for a in argv[:3]]
        return bool(names) and names[0] in ("bash", "sh", "busybox", "ash", "dash") and any(n.lower().endswith(".sh") for n in names[1:])
    shells = [p for p in tree[1:] if t[p][0] == tree[0] and script(t[p][2])]
    return shells + [p for p in tree[1:] if t[p][0] in shells and t[p][2] and os.path.basename(t[p][2][0]) == "tee"]


def swapoffs(t: dict, tree: list, alive) -> list:
    """The swapoffs running under the launcher."""
    return [p for p in game_tree_of(t, tree[0])[1:] if any(os.path.basename(a) == "swapoff" for a in t[p][2][:2]) and alive(p)]


def close_port(t: dict, tree: list, kill=os.kill, alive=None, wait_s: float = PORT_WAIT_S, hard_s: float = CLOSE_WAIT_S,
               sleep=time.sleep, clock=time.monotonic, again=None) -> None:
    """Quit for a port: the game and its helpers get TERM, but not the launcher's own shell, so it goes on after the game as it does when
    the game ends by itself: swap off, clocks and Bluetooth back (SP 4 2026-12-28: TERM to all at once left a game's 512 MB of zram on,
    and the next game ran out of memory). Its `tee` stays too: without it the clean-up's first echo ends the shell (SIGPIPE). A game
    still there after hard_s gets kill -9; a launcher that isn't done after wait_s is closed the old way, with all that is under it
    by then (`again`: the processes read once more). Over as soon as the launcher has ended."""
    alive = alive or runs
    home = launchers(t, tree)
    shells = [p for p in home if t[p][0] == tree[0]]
    if not shells:
        return close(t, tree, kill=kill, alive=alive, sleep=sleep)
    off = swapoffs(t, tree, alive)
    game = [p for p in reversed(tree[1:]) if p not in home and p not in off]
    send(list(reversed(tree[1:])), SIGCONT, kill)
    send(game, SIGTERM, kill)
    start, hard = clock(), False
    while any(alive(p) for p in shells):
        if clock() - start >= wait_s and (clock() - start >= SWAPOFF_WAIT_S or not swapoffs(again() if again is not None else t, tree, alive)):
            break
        if not hard and clock() - start >= hard_s:
            hard = True
            rest = [p for p in game if alive(p)]
            if rest:
                log.info("close: kill -9 to %s", rest)
                send(rest, SIGKILL, kill)
        sleep(0.05)
    late = any(alive(p) for p in shells)
    if late:
        log.info("close: the port's launcher is still busy after %.0f s: ended", clock() - start)
    now = again() if again is not None else t
    seen = {p for p in tree[1:] if p in now and now[p][1] == t[p][1]}                # (the same process: not a pid used again)
    # (this launcher's own tree, never the newest one's: that may be the next game's already)
    under = game_tree_of(now, tree[0])[1:] if tree[0] in now and now[tree[0]][1] == t[tree[0]][1] else []
    left = [p for p in dict.fromkeys(under + [p for p in tree[1:] if p in seen]) if alive(p)]
    if left:                              # a helper that outlived the launcher, or all of a launcher that didn't end
        close(now, [tree[0]] + left, kill=kill, alive=alive, wait_s=hard_s if late else 1.0, sleep=sleep)


def close(t: dict, tree: list, kill=os.kill, alive=None, wait_s: float = CLOSE_WAIT_S, sleep=time.sleep) -> None:
    """Close the game as Knulli's emukill does: TERM to everything under the launcher, deepest first, then kill -9 to what is still
    there after `wait_s`. The launcher itself ends when its game does."""
    alive = alive or runs
    under = list(reversed(tree[1:]))
    send(under, SIGCONT, kill)                 # a stopped process can't act on TERM
    send(under, SIGTERM, kill)
    end = time.monotonic() + wait_s
    while time.monotonic() < end and any(alive(p) for p in under):
        sleep(0.1)
    rest = [p for p in under if alive(p)]
    if rest:
        log.info("close: kill -9 to %s", rest)
        send(rest, SIGKILL, kill)
