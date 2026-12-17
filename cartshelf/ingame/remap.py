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
Plain python3, no pygame: it runs beside the game like the watcher. NOT yet tried on a device (to prove on SP 4: that games see
only the copy, rumble through the copy, the cost per event).
"""
from __future__ import annotations

import os
import struct

from . import pad as P

EV_SYN, EV_KEY, EV_ABS, EV_FF = 0, 1, 3, 0x15
SYN_REPORT = 0
DPAD = (P.UP, P.DOWN, P.LEFT, P.RIGHT)
NAMES = {"A": P.A, "B": P.B, "X": P.X, "Y": P.Y, "L1": P.L1, "R1": P.R1, "SELECT": P.SELECT, "START": P.START,
         "UP": P.UP, "DOWN": P.DOWN, "LEFT": P.LEFT, "RIGHT": P.RIGHT}
# L2 / R2: their codes on the RG SP are read from the pad on SP 4 first (not in pad.py yet); until then they pass through unchanged.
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


def user_dev(name: bytes, ident: bytes, absinfo: dict) -> bytes:
    """struct uinput_user_dev: name[80], input_id, ff_effects_max, absmax / absmin / absfuzz / absflat [64] each."""
    mx, mn, fz, fl = ([0] * ABS_CNT for _ in range(4))
    for axis, (_value, lo, hi, fuzz, flat, _res) in absinfo.items():
        mn[axis], mx[axis], fz[axis], fl[axis] = lo, hi, fuzz, flat
    return (name[:79].ljust(80, b"\0") + ident + struct.pack("=I", 0)
            + struct.pack(f"={ABS_CNT}i", *mx) + struct.pack(f"={ABS_CNT}i", *mn)
            + struct.pack(f"={ABS_CNT}i", *fz) + struct.pack(f"={ABS_CNT}i", *fl))


class Hidden:
    """The real pad's /dev/input node taken away while the copy runs, so a game that opens every pad (SDL, RetroArch's udev
    driver) finds only the copy: the grab alone stops the real pad's events but not its being listed (to prove on SP 4: the
    risk is a game picking the silent real pad as player 1). Our own open fd keeps working without the node. The node is
    always made again (same device number, owner, mode) by `restore`; `RESTORE_NOTE` says how by hand if the process dies."""

    def __init__(self, path: str):
        st = os.stat(path)
        self.path, self.rdev, self.mode, self.uid, self.gid = path, st.st_rdev, st.st_mode, st.st_uid, st.st_gid
        os.unlink(path)

    def restore(self) -> None:
        if os.path.exists(self.path):
            return
        os.mknod(self.path, self.mode, self.rdev)
        try:
            os.chown(self.path, self.uid, self.gid)
        except OSError:
            pass

    def note(self) -> str:
        return f"mknod {self.path} c {os.major(self.rdev)} {os.minor(self.rdev)}; chmod {self.mode & 0o777:o} {self.path}"


class Copy:
    """The uinput copy of the real pad (`real` = a pad.Pad, opened; it is taken here). Rumble (EV_FF) is NOT forwarded yet."""

    def __init__(self, real, path: str = "/dev/uinput"):
        import fcntl
        self.real, self._ioctl = real, fcntl.ioctl
        name = real.ioctl(EVIOCGNAME(256), bytes(256)).split(b"\0", 1)[0]
        ident = real.ioctl(EVIOCGID, bytes(8))
        keys = _bits(real.ioctl(EVIOCGBIT(EV_KEY, P.KEY_BYTES), bytes(P.KEY_BYTES)))
        axes = _bits(real.ioctl(EVIOCGBIT(EV_ABS, 8), bytes(8)))
        absinfo = {a: P.ABSINFO.unpack(real.ioctl(P.EVIOCGABS(a), bytes(P.ABSINFO.size))) for a in axes}
        self.fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        try:
            for ev in (EV_SYN, EV_KEY) + ((EV_ABS,) if axes else ()):
                self._ioctl(self.fd, UI_SET_EVBIT, ev)
            for k in keys:
                self._ioctl(self.fd, UI_SET_KEYBIT, k)
            for a in axes:
                self._ioctl(self.fd, UI_SET_ABSBIT, a)
            os.write(self.fd, user_dev(name, ident, absinfo))
            self._ioctl(self.fd, UI_DEV_CREATE)
        except OSError:
            os.close(self.fd)
            raise
        real.take()

    def send(self, events: list) -> None:
        if not events:
            return
        buf = b"".join(P.EVENT.pack(0, 0, t, c, v) for t, c, v in events) + P.EVENT.pack(0, 0, EV_SYN, SYN_REPORT, 0)
        os.write(self.fd, buf)

    def close(self) -> None:
        try:
            self._ioctl(self.fd, UI_DEV_DESTROY)
        finally:
            os.close(self.fd)
            self.real.release()


def run(mapping: dict, stop=lambda: False, hide: bool = False, log=lambda line: None) -> None:
    """Take the pad, make the copy and pass events through the layer until `stop()`; always lets everything go at the end
    (the copy's buttons up, the copy gone, the real node back, the pad given back)."""
    real = P.Pad()
    layer, copy, hidden = Layer(mapping), None, None
    try:
        copy = Copy(real)
        if hide:
            hidden = Hidden(real.path)
            log("hidden " + real.path + " (by hand: " + hidden.note() + ")")
        while not stop():
            if not real.wait(0.5):
                continue
            try:
                buf = os.read(real.fd, P.EVENT.size * 64)
            except (BlockingIOError, InterruptedError):
                continue
            out = []
            for i in range(0, len(buf) - P.EVENT.size + 1, P.EVENT.size):
                _s, _u, typ, code, value = P.EVENT.unpack_from(buf, i)
                if typ == EV_SYN:
                    copy.send(out)
                    out = []
                else:
                    out += layer.feed(typ, code, value)
            copy.send(out)
    finally:
        try:
            if hidden is not None:
                hidden.restore()
                log("restored " + real.path)
        finally:
            if copy is not None:
                try:
                    copy.send(layer.release_all())
                finally:
                    copy.close()
            real.close()
