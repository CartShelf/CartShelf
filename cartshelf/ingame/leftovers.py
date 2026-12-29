"""A game's processes still alive after the game ended (SP, G3 2026-12-04: after the in-game menu's Quit, SlayTheSpire2 was left
running with ppid 1 and 422 MB: TERM ignored, and the close sweep's kill -9 never came). Every game starts with a mark of its own
in its environment (KEY=token, set by the start loop or by CartShelf for that one game, inherited by everything the game starts);
once the game is over, whatever still carries that mark gets TERM, then kill -9 after 2 s; one started in the last few seconds
(the game's own exit clean-up, G3c: a port's sh and python at its Quit) first gets 2 s to end by itself (kill -9 at most 4 s
after the start). Never this process or its parents, pid 1, CartShelf, the start loop, the in-game watcher, SSH or Knulli's
services, even if one carried the mark. The log line names each one with its command line (~60 characters; web addresses and
keys hidden). Linux only; nothing elsewhere.

  python3 -S -m cartshelf.ingame.leftovers TOKEN      (the start loop, after a game: prints what it ended, one line, or nothing)
  python3 -S -m cartshelf.ingame.leftovers --any      (any game's mark: after CartShelf ended with an error, before a launch)
"""
from __future__ import annotations

import os
import sys

KEY = "CARTSHELF_GAME"
MARK_PREFIX = f"{KEY}=".encode()
# Any game's mark (owner 2026-12-14, gift SP 3: after a CartShelf crash during a game, RetroArch kept running with no parent and
# EmulationStation came back drawing into the same screen: both pictures mixed in blocks, "two games at once"). Before a game starts,
# and after CartShelf ended with an error, nothing of an old game may still run: `leftovers --any` / sweep(ANY) ends every process
# with a CartShelf game mark, whichever game it was (the spared list, pidfile daemons and this sweep's own parents as ever).
ANY = "*"
# never ended, whatever their environment says (by the program's name or a word on its command line)
SPARE_NAMES = frozenset(("init", "systemd", "dropbear", "sshd", "sh-dropbear", "dbus-daemon", "udevd", "systemd-udevd",
                         "connmand", "wpa_supplicant", "pipewire", "pipewire-pulse", "wireplumber", "pulseaudio", "bluetoothd",
                         "batocera-wifi", "knulli-wifi", "crond", "syslogd", "klogd", "acpid", "ntpd", "chronyd"))
SPARE_WORDS = ("cartshelf-loop.sh", "cartshelf.ingame.watcher", "custom.sh", "emulationstation")
# Knulli's own daemons, by the program's name or, for a script, its name (the Bluetooth agent runs as `python
# /usr/bin/knulli-bluetooth-agent`): G3c 2026-12-04, StS2's port pauses the agent and its clean-up starts it again at the Quit,
# with the game's mark, so the sweep ended it. Shell-style patterns.
SPARE_PATTERNS = ("knulli-*-agent", "batocera-*-agent", "bluetooth*", "blue*-agent", "bluealsa*", "knulli-*daemon*", "*-daemon")
RUN_DIRS = ("/var/run", "/run")         # start-stop-daemon's pidfiles: a process named in one is a system daemon, never ended


def token() -> str:
    """A new mark for one game."""
    import time
    return f"{os.getpid()}-{int(time.time() * 1000)}"


def env_for(env: dict, tok: str | None) -> dict:
    """`env` with the game's mark (unchanged when there is no mark)."""
    if not tok:
        return env
    return {**env, KEY: tok}


def _ancestors(pid: int, proc: str) -> set:
    out, seen = set(), 0
    while pid > 1 and seen < 64:
        out.add(pid)
        try:
            with open(os.path.join(proc, str(pid), "stat"), encoding="utf-8", errors="replace") as f:
                s = f.read()
            pid = int(s[s.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            break
        seen += 1
    return out


def _stat(pid, proc: str) -> list:
    """/proc/PID/stat's fields after the name: [state, ppid, pgrp, session, ...]; [] when it can't be read."""
    try:
        with open(os.path.join(proc, str(pid), "stat"), encoding="utf-8", errors="replace") as f:
            s = f.read()
        return s[s.rindex(")") + 2:].split()
    except (OSError, ValueError):
        return []


def _session(pid, proc: str):
    f = _stat(pid, proc)
    try:
        return int(f[3])
    except (IndexError, ValueError):
        return None


def daemon_pids(runs=None) -> set:
    """Every pid written in a pidfile (*.pid) in the run folders: the system's daemons (start-stop-daemon -m -p ...)."""
    out = set()
    for d in RUN_DIRS if runs is None else runs:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            if not n.endswith(".pid"):
                continue
            try:
                with open(os.path.join(d, n), encoding="ascii", errors="replace") as f:
                    out.add(int(f.read().split()[0]))
            except (OSError, ValueError, IndexError):
                continue
    return out


def _named_daemon(argv: list) -> bool:
    import fnmatch
    names = [os.path.basename(a) for a in argv[:2] if a and not a.startswith("-")]
    return any(n in SPARE_NAMES or any(fnmatch.fnmatchcase(n, p) for p in SPARE_PATTERNS) for n in names)


def _spared(argv: list, cwd: str = "") -> bool:
    if not argv:
        return True                                       # (a kernel thread or a zombie: nothing to end)
    if os.path.basename(argv[0]) in SPARE_NAMES or _named_daemon(argv):
        return True
    if any(w in a for a in argv[:4] for w in SPARE_WORDS):
        return True
    # CartShelf itself: python main.py in the folder holding cartshelf/ (a game's own main.py is not spared)
    return any(os.path.basename(a) == "main.py" for a in argv[:3]) and bool(cwd) \
        and os.path.exists(os.path.join(cwd, "cartshelf", "ingame", "leftovers.py"))


CMD_CHARS = 60


def _shown(argv: list) -> str:
    """The command line for the log, ~60 characters: anything like a web address or a key / password shown only as <...>."""
    secret = ("://", "key", "token", "pass", "secret", "auth")
    words = ["<...>" if any(s in a.lower() for s in secret) else a for a in argv]
    text = " ".join(words)
    return text if len(text) <= CMD_CHARS else text[:CMD_CHARS - 3] + "..."


SWAPOFF = "swapoff"
SWAP_WHY = "turning the game's swap off"
SHELLS = frozenset(("bash", "sh", "dash", "ash", "busybox", "sudo", "doas"))


def is_swapoff(argv: list) -> bool:
    return any(os.path.basename(a) == SWAPOFF for a in argv[:2])


def _turning_off(found: list, argvs: dict, proc: str) -> dict:
    """{pid: name} of a running swapoff in `found`, the shells that wait for it (the port's start file) and their `tee`. A signal ends a
    swapoff half-way and the swap stays on; hundreds of MB take a while (SP 4, 2026-12-28: a killed game's swap on for 14 minutes).
    Left alone, the start file then ends by itself. A game is never among them: only shells and sudo count as waiting."""
    pids = {p for p, _ in found}
    out = {p: SWAPOFF for p in pids if is_swapoff(argvs[p])}
    if not out:
        return out
    parent = {}
    for p in pids:
        f = _stat(p, proc)
        parent[p] = int(f[1]) if len(f) > 1 and f[1].isdigit() else 0
    names = dict(found)
    for p in list(out):
        p = parent[p]
        while p in pids and p not in out and names[p] in SHELLS:
            out[p] = names[p]
            p = parent[p]
    out.update({p: n for p, n in found if n == "tee" and parent[p] in out})
    return out


def find(tok: str, proc: str = "/proc", me: int | None = None, cmds: dict | None = None, kept: dict | None = None,
         runs=None) -> list:
    """[(pid, name)] of the processes whose environment holds KEY=tok, none of the spared ones (`cmds`: pid -> the command line
    for the log; `kept`: pid -> (name, why) of the marked ones spared as system daemons; both filled when given).
    A system daemon a game hands back (G3c: StS2's clean-up starts Knulli's Bluetooth agent again, with the game's mark) is never
    ended: one in another session than the game's (setsid; the game runs in this sweep's own session: the start loop's, or
    CartShelf's), one named in a pidfile (start-stop-daemon), or one of Knulli's daemons by name. Nor is a running swapoff with
    what waits for it (_turning_off)."""
    if not tok or not os.path.isdir(proc):
        return []
    any_mark = tok == ANY
    want = f"{KEY}={tok}".encode()
    me = os.getpid() if me is None else me
    keep = _ancestors(me, proc) | {1}
    # ANY: an old game left by a CartShelf that crashed runs in that CartShelf's session (or EmulationStation's), not ours
    game_sid = None if any_mark else _session(me, proc)
    daemons = daemon_pids(runs)
    out, argvs = [], {}
    for d in os.listdir(proc):
        if not d.isdigit() or int(d) in keep:
            continue
        try:
            with open(os.path.join(proc, d, "environ"), "rb") as f:
                env = f.read().split(b"\0")
            if not (any(e.startswith(MARK_PREFIX) and len(e) > len(MARK_PREFIX) for e in env) if any_mark else want in env):
                continue
            with open(os.path.join(proc, d, "cmdline"), "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
        except OSError:
            continue
        try:
            cwd = os.readlink(os.path.join(proc, d, "cwd"))
        except OSError:
            cwd = ""
        if _spared(argv, cwd):
            if kept is not None and argv and _named_daemon(argv):
                kept[int(d)] = (os.path.basename(argv[0]), "a system daemon")
            continue
        sid = _session(d, proc)
        why = "its own session" if game_sid is not None and sid is not None and sid != game_sid else \
            "in a pidfile" if int(d) in daemons else ""
        if why:
            if kept is not None:
                kept[int(d)] = (os.path.basename(argv[0]), why)
            continue
        out.append((int(d), os.path.basename(argv[0])))
        argvs[int(d)] = argv
    busy = _turning_off(out, argvs, proc)
    if kept is not None:
        kept.update({p: (n, SWAP_WHY) for p, n in busy.items()})
    out = [f for f in out if f[0] not in busy]
    if cmds is not None:
        cmds.update({p: _shown(argvs[p]) for p, _ in out})
    return sorted(out)


def ages(pids, proc: str = "/proc") -> dict:
    """pid -> seconds since it started (/proc/PID/stat start time against /proc/uptime); {} when that can't be read."""
    try:
        with open(os.path.join(proc, "uptime"), encoding="ascii") as f:
            up = float(f.read().split()[0])
        hz = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
    except (OSError, ValueError, IndexError):
        return {}
    out = {}
    for pid in pids:
        try:
            with open(os.path.join(proc, str(pid), "stat"), encoding="utf-8", errors="replace") as f:
                s = f.read()
            out[pid] = up - int(s[s.rindex(")") + 2:].split()[19]) / hz
        except (OSError, ValueError, IndexError):
            continue
    return out


GRACE_S = 2.0          # after TERM: then kill -9
LATE_S = 2.0           # one started in the last LATE_AGE_S s (the game's own exit clean-up, e.g. PortMaster's pm_finish): this
LATE_AGE_S = 15.0      # long to end by itself before its TERM. Worst case kill -9 comes LATE_S + GRACE_S (4 s) after the start


def sweep(tok: str, proc: str = "/proc", kill=None, me: int | None = None, grace: float = GRACE_S, sleep=None,
          late: float = LATE_S, clock=None, kept: dict | None = None, runs=None, spare=()) -> list:
    """What find() gives (system daemons the game handed back are not in it: `kept` gets them). One that started just now (in
    the game's own exit) first gets `late` s to end by itself; the others get CONT + TERM at once (one still saving can
    finish). Then the late ones still there get theirs, and `grace` s after that, kill -9 to anything left. Returns
    [(pid, name, how, command line)], how "ended by itself" / "TERM" (ended by it) / "kill -9"."""
    import signal
    import time
    kill, sleep, clock = kill or os.kill, sleep or time.sleep, clock or time.monotonic
    cmds: dict = {}

    def there(*a):                             # (`spare`: pids that stay, e.g. the emulatorlauncher that is still to end by itself)
        return [f for f in find(tok, proc, me, *a, runs=runs) if f[0] not in spare]
    first = there(cmds, kept)
    if not first:
        return []
    age = ages([p for p, _ in first], proc)
    young = {p for p, _ in first if age.get(p, LATE_AGE_S) < LATE_AGE_S} if late > 0 else set()

    def stop(pids):
        for sig in (getattr(signal, "SIGCONT", 18), getattr(signal, "SIGTERM", 15)):     # (a frozen one can't act on TERM)
            for pid in pids:
                try:
                    kill(pid, sig)
                except (ProcessLookupError, PermissionError):
                    pass
    stop([p for p, _ in first if p not in young])
    termed = {p for p, _ in first if p not in young}
    left = first
    if young:
        end = clock() + late
        while any(p in young for p, _ in left) and clock() < end:
            sleep(0.1)
            left = there()
        late_left = [p for p, _ in left if p in young]
        stop(late_left)
        termed |= set(late_left)
    end = clock() + grace
    while left and clock() < end:
        sleep(0.1)
        left = there()
    hard = []
    for pid, name in left:
        try:
            kill(pid, getattr(signal, "SIGKILL", 9))
            hard.append(pid)
        except (ProcessLookupError, PermissionError):
            pass
    return [(pid, name, "kill -9" if pid in hard else "TERM" if pid in termed else "ended by itself", cmds.get(pid, ""))
            for pid, name in first]


def line(done, kept=None) -> str:
    """The one log line (start loop and CartShelf alike): pid, name, how, and the command line; then the system daemons the game
    started that were left running (kept: pid -> (name, why))."""
    parts = []
    if done:
        parts.append("the old game's processes still running after it ended: " + ", ".join(
            f"{d[0]} {d[1]} ({d[2]})" + (f" [{d[3]}]" if len(d) > 3 and d[3] else "") for d in done))
    swap = {p: n for p, (n, why) in (kept or {}).items() if why == SWAP_WHY}
    daemons = {p: v for p, v in (kept or {}).items() if p not in swap}
    if swap:
        parts.append(f"left running, {SWAP_WHY}: " + ", ".join(f"{p} {n}" for p, n in sorted(swap.items())))
    if daemons:
        parts.append("left running as system daemons: " + ", ".join(f"{p} {n} ({why})" for p, (n, why) in sorted(daemons.items())))
    return "; ".join(parts)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: python3 -S -m cartshelf.ingame.leftovers TOKEN|--any", file=sys.stderr)
        return 2
    kept: dict = {}
    done = sweep(ANY if argv[0] == "--any" else argv[0], kept=kept)
    if done or kept:
        print(line(done, kept))
    return 0


if __name__ == "__main__":
    sys.exit(main())
