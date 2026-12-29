"""Knulli's key service (triggerhappy, `thd`) listens to each button device once, however many games were played.

The button layer (remap.py) hides the pad's node during a game and makes it again afterwards, announced to udev as plugged in ("add").
Knulli's udev rule then hands thd the pad to listen to, but nothing takes the one it already had away: the kernel device never went, so
its old open file goes on hearing every key too. One more after every game, until a restart: SP 4, 2026-12-29, after 15 hours of tests
had 143, and one press of a volume key started 143 key handlers, its release 143 more (four cores full for seconds, the level several
steps off). In every version since 0.9.16.

So a few seconds after each game, and after CartShelf's start (for the games played while it was closed, and for a handheld that has
many already), all but one of them are taken away with thd's own command (`th-cmd --remove`, as Knulli's own tools talk to it). thd
itself is never restarted and never without the pad: with one left nothing is done.

Only while no key of that device is down: thd counts a held key once per open file, and a file taken away between the press and the
release would leave the key down for thd (MENU down for ever = volume alone does nothing any more). The kernel takes about 50 ms for each
file it closes (SP 4: 152 in one go took longer than the 5 s the command had, and 60 were left). So a few at a time, only after a moment
without any press, and with the device held for ourselves (EVIOCGRAB) for that sixth of a second: nobody hears a press that comes just
then, where thd would have heard only half of it.
"""
from __future__ import annotations

import os
import struct
import subprocess
import threading
import time

PROC = "/proc"
PIDFILE = "/var/run/thd.pid"
SOCKET = "/var/run/thd.socket"          # (when its command line names none)
TH_CMD = "/usr/sbin/th-cmd"             # (as in Knulli's udev rule)
WAIT_S = 3.0                            # after the game / the start: udev has handed the pad over by then
AGAIN_S, AGAIN_N = 2.0, 300             # not down to one yet (a key is down, somebody is pressing): asked again, for ten minutes
AWAY_N = 15                             # the pad is away (the next game has begun): asked again this often, that game's end asks anew
BATCH = 3                               # open files taken away at a time: about a sixth of a second
QUIET_S, PAUSE_S = 1.0, 0.2             # without a press before the first of many, and before each of the others
CMD_WAIT_S = 5.0
EVENT, EV_KEY = struct.Struct("llHHi"), 1
KEYS = 96                               # bytes of EVIOCGKEY's answer (KEY_MAX 0x2ff)
GONE = " (deleted)"                     # the node was made again since: the old open file's name


def service(proc: str = PROC, pidfile: str = PIDFILE):
    """(pid, socket) of the running thd, or None."""
    try:
        with open(pidfile, encoding="ascii", errors="replace") as f:
            pid = int(f.read().strip())
        with open(os.path.join(proc, str(pid), "cmdline"), "rb") as f:
            args = [os.fsdecode(a) for a in f.read().split(b"\0")]
    except (OSError, ValueError):
        return None
    if os.path.basename(args[0]) != "thd":
        return None
    at = args.index("--socket") + 1 if "--socket" in args else 0
    return pid, (args[at] if 0 < at < len(args) and args[at] else SOCKET)


def listening(pid: int, proc: str = PROC, dev: str = "/dev/input") -> dict:
    """{device path: how many times thd has it open}."""
    out = {}
    folder = os.path.join(proc, str(pid), "fd")
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        try:
            path = os.readlink(os.path.join(folder, name))
        except OSError:
            continue
        path = path[:-len(GONE)] if path.endswith(GONE) else path
        if path.startswith(dev + "/event"):
            out[path] = out.get(path, 0) + 1
    return out


def held(path: str):
    """Is any key of the device down? None when it can't be asked (the pad is hidden: a game runs)."""
    import fcntl
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        bits = bytearray(KEYS)
        fcntl.ioctl(fd, 0x80000000 | KEYS << 16 | ord("E") << 8 | 0x18, bits)          # EVIOCGKEY
        return any(bits)
    except OSError:
        return None
    finally:
        os.close(fd)


class Ear:
    """Hears the device's keys while files are taken away (never its sticks: one that drifts would never be quiet)."""

    def __init__(self, path: str):
        try:
            self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            self.fd = None

    def pressed(self) -> bool:
        """A key went down or up since the last look? (A device that can't be heard: no.)"""
        any_ = False
        while self.fd is not None:
            try:
                got = os.read(self.fd, EVENT.size * 64)
            except OSError:
                break
            if not got:
                break
            whole = got[:len(got) // EVENT.size * EVENT.size]
            any_ = any_ or any(kind == EV_KEY for _s, _us, kind, _code, _value in EVENT.iter_unpack(whole))
        return any_

    def alone(self, on: bool) -> bool:
        """Only this file hears the device (False: it isn't there, or a game's button layer has it)."""
        import fcntl
        if self.fd is None:
            return False
        try:
            fcntl.ioctl(self.fd, 0x40044590, 1 if on else 0)                             # EVIOCGRAB
            return True
        except OSError:
            return False

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def remove(socket: str, path: str, times: int) -> None:
    """thd lets go of `path` that many times, the oldest first. One short program."""
    subprocess.run([TH_CMD, "--socket", socket, "--remove"] + [path] * times, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=CMD_WAIT_S)


_ONE = threading.Lock()                 # one at a time (after the start and after a game can meet): two would take one too many
_asked: dict = {}                       # {(thd's pid, path): (listed then, asked to go)} not seen gone yet: they may still go


def _due(key, n: int) -> int:
    """How many of an earlier, unanswered command may still go."""
    then, asked = _asked.get(key, (n, 0))
    return max(0, asked - max(0, then - n))


def _fewer(pid, socket, path, say, down, take, sleep, proc, dev, ear):
    """One device down to one. True: done; False: later; None: the pad is away."""
    key, first = (pid, path), 0
    listener = None
    try:
        while True:
            n = listening(pid, proc, dev).get(path, 0)
            first = first or n
            due = _due(key, n)
            if not due:
                _asked.pop(key, None)
            if n < 2:
                if first > 1:
                    say(f"key service: listened to {os.path.basename(path)} {first} times, now {n}")
                return True
            k = min(BATCH, n - 1 - due)
            if k < 1:
                return False                                    # (what was asked for before is enough: wait for it)
            listener = listener or ear(path)
            listener.pressed()
            sleep(QUIET_S if first == n and n - 1 > BATCH else PAUSE_S)
            if not listener.alone(True):
                return None
            is_down = down(path)
            if is_down is not False or listener.pressed():
                return None if is_down is None else False
            _asked[key] = (n, due + k)
            try:
                take(socket, path, k)
            except (OSError, subprocess.SubprocessError) as exc:
                say(f"key service: {path} is listened to {n} times, and it couldn't be asked to let go ({type(exc).__name__})")
                if isinstance(exc, OSError):                    # (no such program: asking again wouldn't help)
                    _asked.pop(key, None)
                    return True
                return False
            for _ in range(60):
                if listening(pid, proc, dev).get(path, 0) <= n - k:
                    break
                sleep(0.05)
            else:
                return False
            listener.alone(False)
    finally:
        if listener:
            listener.close()                                    # (and everybody hears the device again)


def tidy(say=lambda line: None, down=held, take=remove, sleep=time.sleep, proc: str = PROC, pidfile: str = PIDFILE,
         dev: str = "/dev/input", ear=Ear):
    """Every device thd listens to more than once: once again. False: not down to one yet (a key is down, somebody is pressing, thd is
    slow), None: the pad is away; ask again."""
    with _ONE:
        found = service(proc, pidfile)
        if found is None:
            return True
        pid, socket = found
        got = [_fewer(pid, socket, path, say, down, take, sleep, proc, dev, ear)
               for path, n in sorted(listening(pid, proc, dev).items()) if n > 1]
        return False if False in got else None if None in got else True


def after(say=lambda line: None, sleep=time.sleep, one=None) -> None:
    """A few seconds after a game or a start; asked again until every device is listened to once."""
    sleep(WAIT_S)
    away, told = 0, []

    def once(line):                                             # (thd that doesn't answer: one line, not one for every try)
        if "couldn't" not in line or not told:
            told.append(line)
            say(line)
    for _ in range(AGAIN_N):
        got = (one or tidy)(once)
        if got:
            return
        away = away + 1 if got is None else 0
        if away >= AWAY_N:
            return
        sleep(AGAIN_S)
