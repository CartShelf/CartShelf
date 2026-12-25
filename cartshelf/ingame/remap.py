"""The button mapper's layer (owner 2026-12-17: "a layer above all games that reinterprets our controls"; design: mock-up A3).

The real pad is taken (EVIOCGRAB) and a copy of it is made with uinput: same name, bus, vendor, product and version, so Knulli's
es_input.cfg and RetroArch's autoconfig match it as they match the real pad, and every game (RetroArch, standalone emulators,
ports) reads the copy. Each real event goes to the copy with its button changed by the game's mapping:
- any button can be set to any button, several may share one (owner: "you could map every button to A"); a button the copy shows
  as down stays down while ANY real button set to it is down;
- what a press was sent as is kept until its release, so a mapping change or MENU in between never leaves a button stuck;
- MENU and the volume keys are never changed, and while MENU is held new presses go through as themselves, so RetroArch's
  hotkeys, Knulli's MENU combos and the in-game menu work whatever the mapping (owner 2026-12-17, "make sure the two don't stack");
- the D-pad is a hat on the RG SP: its four directions are buttons here (pad.UP ...), sent back as a hat when they land on the
  D-pad, as keys when they land on a button (and the other way round).
Plain python3, no pygame. It runs as its OWN small process beside the game (`main`, started by the watcher), so a watcher that
dies mid-game never takes the buttons with it (SP 4 test 2026-12-17: with the layer inside the watcher, a dead watcher put the
real nodes back, but RetroArch never opened them again: no buttons until the game was quit). Nodes put back are announced to
udev ("add" into their uevent), the way a plugged-in pad is, so a game that watches for pads opens them again. SP 4 probe 2026-12-17 (no game): the copy had the real pad's
name and ids, SDL saw exactly one pad with the same GUID, the pad came back after. Rumble passthrough and hiding js0 came from
that probe and are NOT yet tried on a device.
"""
from __future__ import annotations

import os
import struct

from . import pad as P

EV_SYN, EV_KEY, EV_ABS, EV_FF = 0, 1, 3, 0x15
SYN_REPORT = 0
DPAD = (P.UP, P.DOWN, P.LEFT, P.RIGHT)
NAMES = {"A": P.A, "B": P.B, "X": P.X, "Y": P.Y, "L1": P.L1, "R1": P.R1, "SELECT": P.SELECT, "START": P.START,
         "L2": P.L2, "R2": P.R2, "UP": P.UP, "DOWN": P.DOWN, "LEFT": P.LEFT, "RIGHT": P.RIGHT}
NEVER = {P.MENU, P.VOL_DOWN, P.VOL_UP, P.AFTER_MENU}


def codes(mapping: dict) -> dict:
    """{"A": "B", ...} (names) -> {code: code}; unknown names and the buttons that are never changed are left out."""
    out = {}
    for src, dst in (mapping or {}).items():
        s, d = NAMES.get(str(src).upper()), NAMES.get(str(dst).upper())
        if s is not None and d is not None and s != d and s not in NEVER:
            out[s] = d
    return out


class Layer:
    """Real events in, the copy's events out (no device here: `feed` is pure, so the tests run it on a PC)."""

    def __init__(self, mapping: dict | None = None):
        self.map = codes(mapping or {})
        self.sent = {}                 # real button -> what its press was sent as
        self.count = {}                # copy's button -> how many real buttons hold it down
        self.hat = {P.ABS_HAT0X: 0, P.ABS_HAT0Y: 0}     # the real hat, to turn into four buttons
        self.menu = False

    def set_mapping(self, mapping: dict) -> None:
        self.map = codes(mapping)      # presses already down keep what they were sent as (self.sent)

    def feed(self, typ: int, code: int, value: int) -> list:
        """One real event -> the copy's events [(type, code, value)], without the SYN (the caller adds one per report)."""
        if typ == EV_KEY:
            if code == P.MENU:
                self.menu = value != 0
            if code in NEVER or value == 2:            # 2 = the kernel's autorepeat: games don't use it on a pad
                return [(typ, code, value)] if value != 2 else []
            return self._button(code, value)
        if typ == EV_ABS and code in self.hat:
            old, self.hat[code] = self.hat[code], value
            neg, pos = (P.LEFT, P.RIGHT) if code == P.ABS_HAT0X else (P.UP, P.DOWN)
            out = []
            if old and old != value:
                out += self._button(neg if old < 0 else pos, 0)
            if value and value != old:
                out += self._button(neg if value < 0 else pos, 1)
            return out
        return [(typ, code, value)]

    def _button(self, code: int, value: int) -> list:
        if value:
            if code in self.sent:
                return []
            dst = code if self.menu else self.map.get(code, code)
            self.sent[code] = dst
            self.count[dst] = self.count.get(dst, 0) + 1
            return self._out(dst, 1) if self.count[dst] == 1 else []
        dst = self.sent.pop(code, None)
        if dst is None:
            return []
        self.count[dst] -= 1
        if self.count[dst]:
            return []
        del self.count[dst]
        return self._out(dst, 0)

    def _out(self, dst: int, down: int) -> list:
        if dst not in DPAD:
            return [(EV_KEY, dst, down)]
        if dst in (P.LEFT, P.RIGHT):
            axis, neg, pos = P.ABS_HAT0X, P.LEFT, P.RIGHT
        else:
            axis, neg, pos = P.ABS_HAT0Y, P.UP, P.DOWN
        value = (-1 if neg in self.count else 0) + (1 if pos in self.count else 0)
        return [(EV_ABS, axis, value)]

    def release_all(self) -> list:
        """Every button the copy holds down, let go (before the layer stops or the pad is given to the in-game menu)."""
        out = []
        for code in list(self.sent):
            out += self._button(code, 0)
        return out


# -- the device side (Linux only) -----------------------------------------------------------------------------------------------

def _ioc(direction: int, kind: str, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord(kind) << 8) | nr


UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_ABSBIT = _ioc(1, "U", 100, 4), _ioc(1, "U", 101, 4), _ioc(1, "U", 103, 4)
UI_DEV_CREATE, UI_DEV_DESTROY = _ioc(0, "U", 1, 0), _ioc(0, "U", 2, 0)
EVIOCGID = _ioc(2, "E", 0x02, 8)
ABS_CNT = 64


def EVIOCGNAME(n: int) -> int:
    return _ioc(2, "E", 0x06, n)


def EVIOCGBIT(ev: int, n: int) -> int:
    return _ioc(2, "E", 0x20 + ev, n)


def _bits(buf: bytes) -> list:
    return [i * 8 + b for i, byte in enumerate(buf) for b in range(8) if byte >> b & 1]


def user_dev(name: bytes, ident: bytes, absinfo: dict, ff_max: int = 0) -> bytes:
    """struct uinput_user_dev: name[80], input_id, ff_effects_max, absmax / absmin / absfuzz / absflat [64] each."""
    mx, mn, fz, fl = ([0] * ABS_CNT for _ in range(4))
    for axis, (_value, lo, hi, fuzz, flat, _res) in absinfo.items():
        mn[axis], mx[axis], fz[axis], fl[axis] = lo, hi, fuzz, flat
    return (name[:79].ljust(80, b"\0") + ident + struct.pack("=I", ff_max)
            + struct.pack(f"={ABS_CNT}i", *mx) + struct.pack(f"={ABS_CNT}i", *mn)
            + struct.pack(f"={ABS_CNT}i", *fz) + struct.pack(f"={ABS_CNT}i", *fl))


def js_of(event_path: str, sys_root: str = "/sys/class/input") -> str | None:
    """The real pad's joystick node (/dev/input/jsN) beside its event node: a game reading js devices would see both pads
    otherwise (SP 4 probe, 2026-12-17: js0 stayed, the copy added js1)."""
    name = os.path.basename(event_path)
    try:
        for entry in os.listdir(os.path.join(sys_root, name, "device")):
            if entry.startswith("js") and entry[2:].isdigit():
                return os.path.join(os.path.dirname(event_path), entry)
    except OSError:
        pass
    return None


class Hidden:
    """The real pad's /dev/input nodes (event and js) taken away while the copy runs, so a game that opens every pad (SDL,
    RetroArch's udev driver, js readers) finds only the copy (SP 4 probe 2026-12-17: SDL then saw exactly 1 pad, same GUID). Our
    own open fd keeps working without the node. `restore` makes them again with the same device number, owner AND mode (the probe:
    mknod alone gave 0600 under the umask); `note` says how by hand if the process dies (a reboot also brings them back)."""

    def __init__(self, paths, sys_input: str = "/sys/class/input"):
        self.nodes = []
        for path in [p for p in paths if p]:
            st = os.stat(path)
            self.nodes.append((path, st.st_rdev, st.st_mode, st.st_uid, st.st_gid))
            os.unlink(path)
            # and "unplugged" for whoever already has it open: RetroArch kept a pad whose node was only deleted as player 1, so the
            # copy became player 2 and the game got no buttons (SP 4 / SP 5 12-18; "remove" by hand fixed it at once)
            announce(os.path.basename(path), sys_input, "remove")

    def restore(self, sys_input: str = "/sys/class/input") -> None:
        for path, rdev, mode, uid, gid in self.nodes:
            if not make_room(path):
                continue
            os.mknod(path, mode, rdev)
            try:
                os.chmod(path, mode & 0o7777)
                os.chown(path, uid, gid)
            except OSError:
                pass
            announce(os.path.basename(path), sys_input)

    def note(self) -> str:
        return "; ".join(f"mknod {p} c {os.major(r)} {os.minor(r)}; chmod {m & 0o777:o} {p}" for p, r, m, _u, _g in self.nodes)


def make_room(path: str) -> bool:
    """True when the pad's node has to be made again. A plain file in its place goes first: a program that opens the hidden node to
    write to it (a test script's key press) makes one, and the pad would stay away until a reboot."""
    import stat
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return True
    if not stat.S_ISREG(mode):
        return False
    try:
        os.unlink(path)
    except OSError:
        return False
    return True


def announce(name: str, sys_input: str = "/sys/class/input", action: str = "add") -> None:
    """Tell udev about the node ("add" / "remove" into its uevent): games that watch for pads (RetroArch's udev driver, SDL) open it
    as a plugged-in pad, or let it go as unplugged. A node made or deleted by hand alone is never seen by them."""
    try:
        with open(os.path.join(sys_input, name, "uevent"), "w") as f:
            f.write(action)
    except OSError:
        pass


def restore_missing(dev: str = "/dev/input", sys_input: str = "/sys/class/input", log=lambda line: None) -> list:
    """After a game (CartShelf, the start loop): any event / js node the kernel has but /dev lacks is made again (from sysfs's
    major:minor, mode 0660 / 0664 and /dev/input's group, as Knulli has them) and announced. For a layer that was killed before it
    could put the real pad back (kill -9, the OOM killer). Returns the names made."""
    made = []
    try:
        names = sorted(os.listdir(sys_input))
    except OSError:
        return made
    try:
        gid = os.stat(dev).st_gid
    except OSError:
        gid = 0
    for name in names:
        if not (name.startswith("event") or name.startswith("js")):
            continue
        path = os.path.join(dev, name)
        if not make_room(path):
            continue
        try:
            with open(os.path.join(sys_input, name, "dev")) as f:
                major, minor = (int(x) for x in f.read().strip().split(":"))
            mode = 0o660 if name.startswith("event") else 0o664
            import stat
            os.mknod(path, stat.S_IFCHR | mode, os.makedev(major, minor))
            os.chmod(path, mode)
            try:
                os.chown(path, 0, gid)
            except OSError:
                pass
        except (OSError, ValueError):
            continue
        announce(name, sys_input)
        made.append(name)
    if made:
        log("pad nodes made again after a game: " + ", ".join(made))
    return made


# rumble through the copy (SP 4 probe: the real pad has EV_FF, the copy had none): a game uploads its effects to the copy, uinput
# hands each upload to us, we upload it to the real pad and keep the real id; a play / stop / gain on the copy goes to the real pad.
EV_UINPUT, UI_FF_UPLOAD, UI_FF_ERASE = 0x0101, 1, 2
FF_EFFECT = 48                       # struct ff_effect on aarch64 (14 bytes of header, padded to 16, then a 32-byte union)
UPLOAD = 4 + 4 + 2 * FF_EFFECT       # struct uinput_ff_upload: request_id, retval, effect, old
ERASE = 12                           # struct uinput_ff_erase: request_id, retval, effect_id
UI_SET_FFBIT = _ioc(1, "U", 107, 4)
UI_BEGIN_FF_UPLOAD, UI_END_FF_UPLOAD = _ioc(3, "U", 200, UPLOAD), _ioc(1, "U", 201, UPLOAD)
UI_BEGIN_FF_ERASE, UI_END_FF_ERASE = _ioc(3, "U", 202, ERASE), _ioc(1, "U", 203, ERASE)
UI_GET_SYSNAME = lambda n: _ioc(2, "U", 44, n)                   # noqa: E731
EVIOCSFF, EVIOCRMFF, EVIOCGEFFECTS = _ioc(1, "E", 0x80, FF_EFFECT), _ioc(1, "E", 0x81, 4), _ioc(2, "E", 0x84, 4)


class Copy:
    """The uinput copy of the real pad (`real` = a pad.Pad opened read-write; it is taken here), rumble passed through."""

    def __init__(self, real, path: str = "/dev/uinput"):
        import fcntl
        self.real, self._ioctl = real, fcntl.ioctl
        self.ff_ids = {}                                   # the copy's effect id -> the real pad's
        name = real.ioctl(EVIOCGNAME(256), bytes(256)).split(b"\0", 1)[0]
        ident = real.ioctl(EVIOCGID, bytes(8))
        keys = _bits(real.ioctl(EVIOCGBIT(EV_KEY, P.KEY_BYTES), bytes(P.KEY_BYTES)))
        axes = _bits(real.ioctl(EVIOCGBIT(EV_ABS, 8), bytes(8)))
        try:
            ffs = _bits(real.ioctl(EVIOCGBIT(EV_FF, 16), bytes(16)))
            ff_max = struct.unpack("=i", real.ioctl(EVIOCGEFFECTS, bytes(4)))[0] if ffs else 0
        except OSError:
            ffs, ff_max = [], 0
        absinfo = {a: P.ABSINFO.unpack(real.ioctl(P.EVIOCGABS(a), bytes(P.ABSINFO.size))) for a in axes}
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        try:
            for ev in (EV_SYN, EV_KEY) + ((EV_ABS,) if axes else ()) + ((EV_FF,) if ffs else ()):
                self._ioctl(self.fd, UI_SET_EVBIT, ev)
            for k in keys:
                self._ioctl(self.fd, UI_SET_KEYBIT, k)
            for a in axes:
                self._ioctl(self.fd, UI_SET_ABSBIT, a)
            for f in ffs:
                self._ioctl(self.fd, UI_SET_FFBIT, f)
            os.write(self.fd, user_dev(name, ident, absinfo, ff_max))
            self._ioctl(self.fd, UI_DEV_CREATE)
        except OSError:
            os.close(self.fd)
            raise
        real.take()

    def node(self, sys_root: str = "/sys/devices/virtual/input") -> str | None:
        """The copy's own /dev/input/eventN (the watcher reads the pad through it: the real one is taken)."""
        try:
            sysname = self._ioctl(self.fd, UI_GET_SYSNAME(64), bytes(64)).split(b"\0", 1)[0].decode()
            for entry in os.listdir(os.path.join(sys_root, sysname)):
                if entry.startswith("event") and entry[5:].isdigit():
                    return "/dev/input/" + entry
        except (OSError, UnicodeDecodeError):
            pass
        return None

    def send(self, events: list) -> None:
        if not events:
            return
        buf = b"".join(P.EVENT.pack(0, 0, t, c, v) for t, c, v in events) + P.EVENT.pack(0, 0, EV_SYN, SYN_REPORT, 0)
        os.write(self.fd, buf)

    def from_game(self) -> None:
        """What the game wrote to the copy: rumble effects uploaded / erased, played / stopped, the gain."""
        try:
            buf = os.read(self.fd, P.EVENT.size * 16)
        except (BlockingIOError, InterruptedError):
            return
        for i in range(0, len(buf) - P.EVENT.size + 1, P.EVENT.size):
            _s, _u, typ, code, value = P.EVENT.unpack_from(buf, i)
            try:
                if typ == EV_UINPUT and code == UI_FF_UPLOAD:
                    self._upload(value)
                elif typ == EV_UINPUT and code == UI_FF_ERASE:
                    self._erase(value)
                elif typ == EV_FF:
                    real_id = self.ff_ids.get(code, code) if code < 0x60 else code     # (0x60 FF_GAIN, 0x61 FF_AUTOCENTER)
                    os.write(self.real.fd, P.EVENT.pack(0, 0, EV_FF, real_id, value))
            except OSError:
                pass                                         # (no rumble is better than a stuck layer)

    def _upload(self, request_id: int) -> None:
        req = bytearray(struct.pack("=Ii", request_id, 0) + bytes(2 * FF_EFFECT))
        req = bytearray(self._ioctl(self.fd, UI_BEGIN_FF_UPLOAD, bytes(req)))
        effect = bytearray(req[8:8 + FF_EFFECT])
        copy_id = struct.unpack_from("=h", effect, 2)[0]
        struct.pack_into("=h", effect, 2, self.ff_ids.get(copy_id, -1))
        retval = 0
        try:
            effect = bytearray(self.real.ioctl(EVIOCSFF, bytes(effect)))
            self.ff_ids[copy_id] = struct.unpack_from("=h", effect, 2)[0]
        except OSError as exc:
            retval = -(exc.errno or 5)
        struct.pack_into("=i", req, 4, retval)
        self._ioctl(self.fd, UI_END_FF_UPLOAD, bytes(req))

    def _erase(self, request_id: int) -> None:
        req = bytearray(self._ioctl(self.fd, UI_BEGIN_FF_ERASE, struct.pack("=IiI", request_id, 0, 0)))
        copy_id = struct.unpack_from("=I", req, 8)[0]
        real_id = self.ff_ids.pop(copy_id, None)
        if real_id is not None:
            try:
                self.real.ioctl(EVIOCRMFF, real_id)
            except OSError:
                pass
        self._ioctl(self.fd, UI_END_FF_ERASE, bytes(req))

    def close(self) -> None:
        for real_id in self.ff_ids.values():
            try:
                self.real.ioctl(EVIOCRMFF, real_id)
            except OSError:
                pass
        # UI_DEV_DESTROY flushes every program that still has the copy open; one that uploaded a rumble effect (CartShelf's own
        # pad after the game, RetroArch) makes the kernel ask us to erase it and waits for the answer, so the answers go on in a
        # helper while the destroy runs (SP 4 12-18: "button layer didn't end: killed" 2 s after "pad nodes back")
        import threading
        done = threading.Event()

        def answer() -> None:
            import select
            while not done.is_set():
                try:
                    r, _, _ = select.select([self.fd], [], [], 0.05)
                except (OSError, ValueError):
                    return
                if r and not done.is_set():
                    self.from_game()
        helper = threading.Thread(target=answer, daemon=True)
        helper.start()
        try:
            self._ioctl(self.fd, UI_DEV_DESTROY)
        finally:
            done.set()
            helper.join(0.5)
            os.close(self.fd)
            self.real.release()


def _rw(path, flags):
    return os.open(path, os.O_RDWR | os.O_NONBLOCK)


class Runner:
    """The layer for one game: the copy made at `start`, events passed in `run` (a thread), `set_mapping` from the in-game menu
    (identity while the menu is open: the menu reads the copy and needs the real buttons), `stop` lets everything go."""

    def __init__(self, mapping: dict | None = None, hide: bool = True, log=lambda line: None):
        self.layer, self.hide, self.log = Layer(mapping or {}), hide, log
        self.real = self.copy = self.hidden = None
        self._stop = False
        self.copy_path = None

    def start(self) -> str | None:
        """Make the copy and hide the real pad; returns the copy's event node (None: no layer, the game gets the real pad)."""
        try:
            self.real = P.Pad(opener=_rw)
            if self.hide:                  # the real pad "unplugged" FIRST, then the copy plugged in: a game already running takes
                self.hidden = Hidden([self.real.path, js_of(self.real.path)])   # the copy as player 1 (not 2)
            self.copy = Copy(self.real)
            self.copy_path = self.copy.node()
            if self.hidden is not None:
                self.log("button layer on: copy " + str(self.copy_path) + " (by hand: " + self.hidden.note() + ")")
            return self.copy_path
        except OSError as exc:
            self.log(f"button layer not started: {exc}")
            self.stop()
            return None

    def set_mapping(self, mapping: dict) -> None:
        self.layer.set_mapping(mapping)

    def run(self) -> None:
        import select
        while not self._stop and self.copy is not None:
            try:
                r, _, _ = select.select([self.real.fd, self.copy.fd], [], [], 0.5)
            except (OSError, ValueError):
                return
            if self.copy.fd in r:
                self.copy.from_game()
            if self.real.fd not in r:
                continue
            try:
                buf = os.read(self.real.fd, P.EVENT.size * 64)
            except (BlockingIOError, InterruptedError):
                continue
            except OSError:
                return
            out = []
            for i in range(0, len(buf) - P.EVENT.size + 1, P.EVENT.size):
                _s, _u, typ, code, value = P.EVENT.unpack_from(buf, i)
                if typ == EV_SYN:
                    self.copy.send(out)
                    out = []
                elif typ != EV_FF:
                    out += self.layer.feed(typ, code, value)
            self.copy.send(out)

    def stop(self) -> None:
        """Always: the real nodes back, the copy's buttons up, the copy gone, the pad given back."""
        self._stop = True
        try:
            if self.hidden is not None:
                self.hidden.restore()
                self.hidden = None
                self.log("button layer off: pad nodes back")
        finally:
            if self.copy is not None:
                try:
                    self.copy.send(self.layer.release_all())
                except OSError:
                    pass
                finally:
                    self.copy.close()
                    self.copy = None
                    self.log("button layer off: copy gone")
            if self.real is not None:
                self.real.close()
                self.real = None
                self.log("button layer off: real pad let go")


def run(mapping: dict, stop=lambda: False, hide: bool = False, log=lambda line: None) -> None:
    """The probe's way (tools/dev/remap_probe.py): start, pass events until `stop()`, always let everything go."""
    import threading
    r = Runner(mapping, hide, log)
    if r.start() is None:
        return
    t = threading.Thread(target=r.run, daemon=True)
    t.start()
    try:
        while not stop() and t.is_alive():
            t.join(0.2)
    finally:
        r.stop()
        t.join(2)


# -- the layer's own process (started by the watcher; CartShelf / the start loop end it after the game) ---------------------------
PID = "layer.pid"          # <data>/ingame/: this process's pid (CartShelf ends it after the game even if the watcher died)
READY = "layer-ready"      # its copy's event node, once the copy is up (the watcher reads the copy; CartShelf waits for it)
MAP = "layer-map.json"     # the watcher's newest mapping; SIGUSR1 says "read it"


def _folder(data: str) -> str:
    return os.path.join(str(data), "ingame")


def _write(path: str, text: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.rename(tmp, path)       # (same folder; plain python3 -S: no safe_fs here, and this is no CartShelf save)


def read_map(data: str) -> dict:
    import json
    try:
        with open(os.path.join(_folder(data), MAP), encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def send_map(data: str, pid: int, mapping: dict) -> bool:
    """The watcher: a new mapping for the running layer."""
    import json
    import signal
    try:
        _write(os.path.join(_folder(data), MAP), json.dumps(mapping or {}))
        os.kill(pid, signal.SIGUSR1)
        return True
    except OSError:
        return False


def end(data: str, wait_s: float = 2.0, log=lambda line: None) -> bool:
    """CartShelf / the start loop after the game: the layer (if one is still up) is asked to end (TERM: it puts the pad back),
    then whatever it couldn't put back is made again (restore_missing). True when a layer was running."""
    import signal
    import time
    path = os.path.join(_folder(data), PID)
    ran = False
    try:
        with open(path) as f:
            pid = int(f.read().strip())
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            ours = b"cartshelf.ingame.remap" in f.read()
    except (OSError, ValueError):
        pid, ours = None, False
    if pid and ours:
        ran = True
        try:
            os.kill(pid, signal.SIGTERM)
            end_at = time.monotonic() + wait_s
            # done = its process gone, or its pid mark gone (the layer takes the mark away only once the pad is back and the copy
            # is gone; SP 4 12-18: the process then sometimes took 1-2 s more to go, and was killed for nothing)
            while time.monotonic() < end_at and os.path.exists(f"/proc/{pid}") and os.path.exists(path):
                time.sleep(0.05)
            if os.path.exists(f"/proc/{pid}") and os.path.exists(path):
                os.kill(pid, signal.SIGKILL)
                log("button layer didn't end: killed")
        except OSError:
            pass
    for name in (PID, READY, MAP):
        try:
            os.unlink(os.path.join(_folder(data), name))
        except OSError:
            pass
    restore_missing(log=log)
    return ran


def in_use(data: str) -> bool:
    """A game may still need the layer: another CartShelf runs (its lock is held) or a process with a game's mark is alive."""
    from . import leftovers
    try:
        import fcntl
        with open(os.path.join(str(data), "cartshelf.lock"), "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, ImportError):
        return True
    return any(not _only_ours(pid) for pid, _name in leftovers.find(leftovers.ANY))


def _only_ours(pid: int, proc: str = "/proc") -> bool:
    """A marked process that is no game: the button layer itself, or the game log's wrapper once the game under it has ended (it
    writes its report for up to ~10 s more; SP 4 2026-12-24: that was taken for a running game and the pad stayed hidden)."""
    try:
        with open(os.path.join(proc, str(pid), "cmdline"), "rb") as f:
            argv = [os.path.basename(a) for a in f.read().split(b"\0")[:5]]
    except OSError:
        return True                                      # (it has just ended)
    if b"cartshelf.ingame.remap" in argv:
        return True
    if b"gamelog.py" not in argv and b"cartshelf.gamelog" not in argv:
        return False
    from .leftovers import _stat
    for d in os.listdir(proc):
        if d.isdigit():
            f = _stat(d, proc)
            if len(f) > 1 and f[1] == str(pid) and f[0] not in "ZX":
                return False                             # the game still runs under it
    return True


def wait_unused(data: str, secs: float = 2.0) -> bool:
    """in_use() has become False within `secs` (a game's last process may still be on its way out)."""
    import time
    end = time.monotonic() + secs
    while in_use(data):
        if time.monotonic() >= end:
            return False
        time.sleep(0.2)
    return True


IN_USE = 3               # `--end idle`: a game may still need the layer; the start loop then asks again beside CartShelf (`--end late`)
LATE_S = 300.0


def layer_pid(data: str):
    """The running layer's pid by its mark, or None."""
    try:
        with open(os.path.join(_folder(data), PID)) as f:
            pid = int(f.read().strip())
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return pid if b"cartshelf.ingame.remap" in f.read() else None
    except (OSError, ValueError):
        return None


def end_late(data: str, secs: float = LATE_S, every: float = 1.0) -> bool:
    """A layer that was still in use when CartShelf started: ended as soon as no game's process is left, with CartShelf running
    (SP 4 2026-12-24: a game that closed slowly after a heat stop; nothing asked again, and the next game found no pad). Only
    that very layer: a game started meanwhile has its own."""
    import time
    from . import leftovers
    old, end_at, free = layer_pid(data), time.monotonic() + secs, 0
    while old is not None and time.monotonic() < end_at:
        time.sleep(every)
        if layer_pid(data) != old:
            return False                                     # it ended by itself, or a new game has a new one
        free = 0 if any(not _only_ours(pid) for pid, _name in leftovers.find(leftovers.ANY)) else free + 1
        if free >= 2:                                        # (twice: not just between two of a game's processes)
            return end(data)
    return False


def main(argv=None) -> int:
    """python3 -S -m cartshelf.ingame.remap --data DIR: the layer with layer-map.json's mapping until SIGTERM."""
    import signal
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    opts = dict(zip(argv[::2], argv[1::2]))
    data = opts.get("--data")
    if not data:
        print("usage: python3 -m cartshelf.ingame.remap --data DIR [--end now|idle|late]", file=sys.stderr)
        return 2
    if "--end" in opts:                    # the start loop after a game: end a layer still up, put back what it couldn't
        if opts["--end"] == "idle":        # ... or before CartShelf starts: one left by a CartShelf killed hard, never a running game's
            if not wait_unused(data):
                return IN_USE if layer_pid(data) is not None else 0
            if end(data):
                print("button layer left over from a game: ended, the pad is back")
            return 0
        if opts["--end"] == "late":
            if end_late(data):
                print("button layer left over from a game that closed slowly: ended, the pad is back")
            return 0
        end(data)
        return 0
    logf = os.path.join(str(data), "ingame.log")     # (the watcher's log: watcher.LOG_NAME in the data folder)

    def note(line: str) -> None:
        import time
        try:
            with open(logf, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "layer: " + line + "\n")
        except OSError:
            pass

    runner = Runner(read_map(data), log=note)
    stop = {"now": False}

    def on_term(_s, _f):
        stop["now"] = True
        runner._stop = True

    def on_map(_s, _f):
        runner.set_mapping(read_map(data))

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGHUP, on_term)
    signal.signal(signal.SIGINT, on_term)
    signal.signal(signal.SIGUSR1, on_map)
    try:
        _write(os.path.join(_folder(data), PID), str(os.getpid()))
        copy = runner.start()
        if copy is None:
            return 1
        _write(os.path.join(_folder(data), READY), copy)
        while not stop["now"]:
            runner.run()                   # (returns on stop; select is woken by the signal)
            if not stop["now"]:
                break                      # (the pad went away)
    finally:
        runner.stop()
        for name in (READY, PID):              # (the pid mark last: remap.end takes its going as "done")
            try:
                os.unlink(os.path.join(_folder(data), name))
            except OSError:
                pass
        note("ended")
    os._exit(0)                            # (all tidied: no interpreter teardown after the game)


if __name__ == "__main__":
    import sys
    sys.exit(main())
