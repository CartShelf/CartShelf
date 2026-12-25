"""The files the loading screen will want, read from the card early (SP 4, 2026-12-24: after a big game the same 419 carts took 4.3 to 5.5 s
instead of 2.0, the processor waiting for the card. The game had pushed everything out of memory, and the first cart was read
seconds after the game's end, when the program, the screen and the library were ready).

As soon as CartShelf's program is read (main.py: after a game in wait_for_go, at power-on just before App starts) one thread reads the files
the last loading read, in that order, and drops what it gets: the system keeps them in memory, so the real reading finds them there.
The list (<data>/cache/last_start.txt) is written once the shelf shows (preload.Preloader._tidy). Nothing depends on it: a file that is gone is
passed over, a list that is gone or stale only means that the card is read later, as before.

Not earlier, and nothing of the start that asks the card about many files may run beside it: the SP's card driver (exfat, a program) takes one
request at a time, so each small one waits behind the big ones. Begun before the program, with the old game logs tidied meanwhile, it
made the start slower, not faster (SP 4: that tidying took 4 s, the way back 11.4 s instead of 10.6).

Off unless a file named read_ahead_on is in the data folder: not measured as quicker on a handheld yet. The log says which."""
import os
import threading
import time

NAME = "last_start.txt"
ON = "read_ahead_on"    # (in the data folder, beside cache/)
MOST_MB = 160            # at most so much is read
FREE_KB = 250_000        # not with less memory available
PIECE = 1 << 18
_run: list = [None]      # the thread's stop flag; set once started
_said = [""]             # what it did, for the log


def _available_kb():
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def _pictures() -> list:
    """The program's own cart and console pictures: every start reads most of them (3 MB in all)."""
    out = []
    for name in ("consoles_drawn", "carts"):
        d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", name)
        try:
            out += [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.endswith((".png", ".json"))]
        except OSError:
            pass
    return out


def _read(folder: str, stop, own=()) -> int:
    """The program's own files `own`, then the listed ones, whole. Returns the bytes read."""
    try:
        with open(os.path.join(folder, NAME), encoding="utf-8") as f:
            names = f.read().splitlines()
    except (OSError, ValueError):
        return 0
    names = [os.path.join(folder, n) for n in names if n and not n.startswith("/") and ".." not in n]
    got, room = 0, bytearray(PIECE)
    for name in [*own, *names]:
        try:
            fd = os.open(name, os.O_RDONLY)
        except OSError:
            continue
        try:
            while (n := os.readv(fd, [room])) > 0:
                got += n
                if stop.is_set() or got >= MOST_MB << 20:
                    return got
        except OSError:
            pass
        finally:
            os.close(fd)
    return got


def _work(folder: str, stop) -> None:
    t = time.monotonic()
    _said[0] = "read ahead: still at it when the shelf showed"
    got = _read(folder, stop, _pictures())
    _said[0] = f"read ahead: {got / 2**20:.0f} MB from the card in {time.monotonic() - t:.1f} s"


def said() -> str:
    return _said[0]


def start(folder) -> bool:
    """Once per run; `folder` is <data>/cache."""
    if _run[0] is not None or not hasattr(os, "readv"):
        return False
    if not os.path.exists(os.path.join(os.path.dirname(str(folder)), ON)):
        _said[0] = f"read ahead: off (no {ON})"
        return False
    left = _available_kb()
    if left is None or left < FREE_KB:
        return False
    _run[0] = threading.Event()
    threading.Thread(target=_work, args=(str(folder), _run[0]), name="read-ahead", daemon=True).start()
    return True


def stop() -> None:
    """The loading is done: no more."""
    if _run[0] is not None:
        _run[0].set()


def write(folder, names) -> None:
    """The list for the next start (names below `folder`, in reading order); not written when it is the same."""
    path, text = os.path.join(str(folder), NAME), "\n".join(names) + "\n"
    try:
        try:
            with open(path, encoding="utf-8") as f:
                if f.read() == text:
                    return
        except (FileNotFoundError, ValueError):
            pass
        tmp = f"{path}.{os.getpid()}.part"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        from . import safe_fs             # (long after the start: everything is loaded)
        safe_fs.replace(tmp, path)
    except OSError:
        pass                                     # (a full or read-only card: the next start reads without it)
