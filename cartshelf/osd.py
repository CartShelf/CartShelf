"""Volume and brightness pop-up (2026-11-19, owner's request).

The RG SP's volume keys (and Function + volume for brightness) are handled by Knulli,
not by CartShelf: triggerhappy runs /usr/bin/volume-button, which calls
`knulli-audio setSystemVolume +-5` or `knulli-brightness +-5` (read from Knulli Scarab's
/etc/triggerhappy/triggers.d/multimedia_keys.conf). So CartShelf never sees the keys.
What it can see cheaply:

- volume-button creates /var/run/volume-button.held on every press and
  volume-button-release deletes it: a press = that file appearing or being rewritten.
- the screen's backlight value in /sys/class/backlight/*/brightness.

A background thread checks both ten times a second (a stat and a small file read), 30 times while a key is
down or the card is up. Only when something happened does it ask for the level itself (`knulli-audio
getSystemVolume` goes through PipeWire and takes ~70 ms on the RG SP, so never on the drawing thread). The latest
change is handed to the renderer, which draws a small bar in the top right corner.

The RG SP has no /sys/class/backlight (SP operator, 2026-11-25): its brightness is the display driver's, read from
/sys/class/disp/disp/attr/sys (Backlight). knulli-brightness answers nothing while it works (its lock), and the
stored value it fell back to made the card jump to 80 % on quick presses: a level that can't be read is now not
shown at all.
"""
from __future__ import annotations

import glob
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

HELD = Path("/var/run/volume-button.held")
OLD_KNULLI_HELD = Path("/var/run/volume-button-state.flag")   # Knulli Gladiator II's volume-button (RG35XX SP, 2026-12-15)
VOLUME_BUTTON = Path("/usr/bin/volume-button")


def knulli_held(script: Path = VOLUME_BUTTON) -> Path:
    """The file Knulli's volume-button keeps while a volume key is held: volume-button.held (Scarab, the RG SP), or
    volume-button-state.flag on older Knulli (Gladiator II): read from the script itself, so a new name is one line."""
    try:
        if OLD_KNULLI_HELD.name in script.read_text(errors="replace"):
            return OLD_KNULLI_HELD
    except OSError:
        pass
    return HELD
# written by CartShelf's volume-key.sh on every MENU + volume press (uptime, 1/100 s)
BRIGHTNESS_MARK = Path("/var/run/cartshelf-brightness-key")
OLD_BRIGHTNESS_MARK = Path("/var/run/retroshelf-brightness-key")   # an older volume-key.sh writes only this one: read when the new one isn't there  # OLD-NAME
# written by CartShelf's volume-key.sh each time one of the four volume keys is let go (2026-11-28). A quick tap's held
# file lives only ~50 ms now (volume-key.sh lets volume-button go at once), shorter than a check: this one stays.
KEY_UP = Path("/var/run/cartshelf-volume-key.up")
# CartShelf's own key file (device.py KEYS_CONF): with it, volume-key.sh marks every brightness press first
KEYS_CONF = Path("/userdata/system/configs/multimedia_keys.conf")
MARK_GAP = 0.15  # s: a brightness press's mark and the held file it leads to are this close (measured: a few ms)
DISP_SYS = Path("/sys/class/disp/disp/attr/sys")    # Allwinner's display driver: "lcd output ... backlight(204)"
DISP_TOP = 255      # the driver's own top (a value it may show)
LIGHT_TOP = 254     # 100 % on the RG SP: Knulli's `brightness set` turns 255 into 200 (78 %), so CartShelf asks for 254 at most
#                     (volume-key.sh, Device.set_backlight) and shows 254 (and 255) as 100 % (SP operator, 2026-11-28)
SHOW = 1.6      # seconds the pop-up stays after the last change
FADE = 0.3      # then fades out
STUCK_S = 15.0  # s: a volume key "held" this long isn't: its release was lost (_let_stuck_go)
STUCK_ASK_S = 1.5   # ... and from here on the kernel is asked, this often, whether one is really down (volume_key_down)
EVIOCGKEY = 0x80604518      # (the keys down on an input device, as 96 bytes of bits)
UNSURE_WAIT = 0.5   # a press whose kind can't be told: wait this long for the screen to change


def volume_key_down(folder: str = "/dev/input", ioctl=None):
    """Is a volume key (114, 115) down on any input device, as the kernel knows it? None: no device could be asked."""
    if ioctl is None:
        try:
            from fcntl import ioctl
        except ImportError:                 # (Windows)
            return None
    asked = False
    for path in glob.glob(folder + "/event*"):
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        except OSError:
            continue
        try:
            bits = bytearray(96)
            ioctl(fd, EVIOCGKEY, bits)
            asked = True
            if bits[14] & 0b1100:
                return True
        except OSError:
            continue
        finally:
            os.close(fd)
    return False if asked else None


def knulli_let_go() -> None:
    """Knulli's volume-button-release: the volume key is up. Never raises."""
    try:
        subprocess.run([str(VOLUME_BUTTON) + "-release"], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("volume key not let go: %s", exc)


def brightness_marked(mark: Path = BRIGHTNESS_MARK, uptime: Path = Path("/proc/uptime"),
                      within: float = 1.0) -> bool:
    """Was a MENU + volume (brightness) press made in the last `within` seconds? volume-key.sh
    leaves this mark; it stays readable after the short-lived brightness program has ended."""
    if mark == BRIGHTNESS_MARK and not mark.exists():
        mark = OLD_BRIGHTNESS_MARK
    try:
        then = int(mark.read_text().split()[0]) / 100
        now = float(uptime.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return False
    return 0 <= now - then < within


def own_keys(conf: Path = KEYS_CONF) -> bool:
    """CartShelf's multimedia_keys.conf is the one in use: every press goes through volume-key.sh."""
    try:
        return "volume-key.sh" in conf.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False


def mark_kind(held_ns, mark: Path = BRIGHTNESS_MARK) -> str:
    """With CartShelf's own key file: volume-key.sh writes the mark before a brightness press makes the held file;
    a volume press waits 0.1 s first and never marks. So: mark within MARK_GAP of the held file = brightness, else
    volume. No /proc scan (40 ms a press on the SP: 168 processes, SP operator 2026-11-25)."""
    if held_ns is None:
        return "volume"
    if mark == BRIGHTNESS_MARK and not mark.exists():
        mark = OLD_BRIGHTNESS_MARK
    try:
        marked = mark.stat().st_mtime_ns
    except OSError:
        return "volume"
    return "brightness" if abs(held_ns - marked) <= MARK_GAP * 1e9 else "volume"


def key_kind(proc: Path = Path("/proc"), after: int = 0) -> str | None:
    """"volume" or "brightness": what the running /usr/bin/volume-button was asked to do
    (its argument: volup / voldown / briup / bridown), or None if it isn't running.
    If both kinds are running at once (MENU + volume can start both), it's brightness:
    MENU was held (owner, 2026-11-20: keep them from getting mixed up). `after`: only
    processes with a higher number (newer) are read."""
    try:
        entries = list(proc.iterdir())
    except OSError:
        return None
    seen = set()
    for d in entries:
        if not d.name.isdigit() or int(d.name) <= after:
            continue
        try:
            args = (d / "cmdline").read_bytes().split(bytes([0]))
        except OSError:
            continue
        # Knulli's volume-button, or CartShelf's volume-key.sh in front of it (2026-11-21:
        # that script runs first, for 0.1 s, and wasn't recognised)
        if not any(a.endswith(b"volume-button") or a.endswith(b"volume-key.sh") for a in args):
            continue
        for a in args:
            if a.startswith(b"bri"):
                seen.add("brightness")
            elif a.startswith(b"vol") and not (a.endswith(b"volume-button") or a.endswith(b"volume-key.sh")):
                seen.add("volume")
    if "brightness" in seen:
        return "brightness"
    return "volume" if "volume" in seen else None


def newest_pid(proc: Path = Path("/proc")) -> int:
    try:
        return max((int(d.name) for d in proc.iterdir() if d.name.isdigit()), default=0)
    except OSError:
        return 0


class KeyScan:
    """key_kind over the processes started since the last look; all of them the first time, and when the numbers
    have wrapped round."""
    SLACK = 64          # a press's script may have started a moment before the last look

    def __init__(self, proc: Path = Path("/proc")):
        self.proc, self.seen = proc, 0

    def __call__(self):
        top = newest_pid(self.proc)
        after = self.seen if 0 < self.seen <= top else 0
        kind = key_kind(self.proc, after)
        self.seen = max(after, top - self.SLACK)
        return kind


_scan = KeyScan()


def which_key(held_ns=None):
    """The kind of the press being handled: with CartShelf's own key file the brightness mark tells it (mark_kind);
    else the running program's argument, else the brightness mark (the brightness program often ends before the
    check)."""
    if own_keys():
        return mark_kind(held_ns)
    kind = _scan()
    if kind is None and brightness_marked():
        return "brightness"
    return kind


def parse_disp(text: str):
    """The backlight (0 to 255) out of the display driver's text, or None: exactly one "lcd output" line with
    exactly one backlight(N), N within 0 to 255."""
    lines = [ln for ln in text.splitlines() if "lcd output" in ln]
    if len(lines) != 1:
        return None
    found = re.findall(r"backlight\(\s*(-?\d+)\s*\)", lines[0])        # the driver pads small ones: "backlight(  3)" (SP operator, 2026-11-28)
    if len(found) != 1:
        return None
    value = int(found[0])
    return value if 0 <= value <= DISP_TOP else None


class Backlight:
    """The screen's backlight as (raw, top), or None. Its ways, in this order: /sys/class/backlight (most devices),
    the display driver's text (the RG SP), Knulli's `brightness get` (a program: 3.5 ms). The way that answers is kept
    and tried first next time; when it stops answering, all of them are tried again."""

    def __init__(self, classes: str = "/sys/class/backlight/*/brightness", disp: Path = DISP_SYS, program=None):
        self.classes, self.disp = classes, disp
        self.program = program if program is not None else (["brightness", "get"] if shutil.which("brightness") else [])
        self.way = None

    def _class(self):
        for path in glob.glob(self.classes):
            try:
                return int(Path(path).read_text()), int(Path(path).with_name("max_brightness").read_text())
            except (OSError, ValueError):
                pass
        return None

    def _disp(self):
        try:
            value = parse_disp(Path(self.disp).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return None
        return None if value is None else (value, LIGHT_TOP)

    def _program(self):
        if not self.program:
            return None
        try:
            out = subprocess.run(self.program, capture_output=True, text=True, timeout=1).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
        return (int(out), LIGHT_TOP) if out.isdigit() and int(out) <= DISP_TOP else None

    def read(self):
        if self.way is not None:
            got = self.way()
            if got is not None:
                return got
        for way in (self._class, self._disp, self._program):
            if way == self.way:
                continue
            got = way()
            if got is not None:
                self.way = way
                return got
        self.way = None
        return None

    def raw(self):
        got = self.read()
        return None if got is None else got[0]

    def percent(self):
        """(raw * 100 + top // 2) // top, as knulli-brightness works it out, at most 100 (the RG SP's top is LIGHT_TOP: 255 is 100 % too)."""
        got = self.read()
        return None if got is None else min(100, (got[0] * 100 + got[1] // 2) // max(1, got[1]))


BACKLIGHT = Backlight()


def read_backlight_percent() -> int | None:
    """Brightness in %, worked out the way knulli-brightness does (value * 100 / max,
    rounded), from the screen itself (Backlight): never locked."""
    return BACKLIGHT.percent()


def read_backlight() -> int | None:
    """Raw backlight value (only to notice changes), or None without a backlight."""
    return BACKLIGHT.raw()


class LevelWatcher:
    """Notices volume / brightness changes made with the device's keys.

    `get_volume` / `get_brightness` return 0-100 (Device.volume / Device.brightness).
    `latest` is (kind, value, time.monotonic()) of the newest change, or None."""

    FAST = 1 / 30           # s between checks while a key is down or the card is up
    VOLUME_WAIT = 0.4       # s: a volume press is read again until it has changed, at most this long
    VOLUME_STEP = 0.05
    # After a volume press (and its release) the volume is read again for a moment and a late change is shown (owner,
    # 2026-11-27: "the volume ... cant hit 100%"). A press read against a level that was already old (a tap missed
    # before it) stopped at the first different value, one step behind, and nothing read it again: the card stayed
    # at 95 while the sound was at 100. ~3 reads of ~70 ms each, in this thread only.
    VOLUME_FOLLOW = 0.8     # s after the last volume press or release
    VOLUME_EVERY = 0.25     # s between those reads
    # A press counts for this long after it, or after the last change it made, whatever the held file says: older Knulli can
    # leave that file behind, and the light was then followed for minutes (2026-12-22). A held key steps every 0.15 s.
    LIVE = 1.5

    def __init__(self, get_volume, get_brightness, held: Path | None = None, backlight=read_backlight,
                 interval: float = 0.1, which=None, light_percent=read_backlight_percent, sleep=time.sleep,
                 key_up: Path = KEY_UP, let_go=None, key_down=volume_key_down):
        self.get_volume, self.get_brightness = get_volume, get_brightness
        self.light_percent = light_percent
        self.which = which or which_key
        self.held, self.backlight, self.interval = (held or knulli_held()), backlight, interval
        self.key_up = key_up
        self.let_go = let_go or knulli_let_go
        self.key_down = key_down
        self.sleep = sleep
        self.latest = None
        self.on_post = None   # called (this thread) when a new level is shown: App ends a resting wait (rest.wake)
        self.paused = False   # while a game runs
        self.own_light = None # () -> bool: CartShelf is moving the backlight itself just now (idle_light.moving): not a key's change
        self._stop = False
        self.thread = None

    def start(self) -> "LevelWatcher":
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="levels", daemon=True)
            self.thread.start()
        return self

    def stop(self) -> None:
        self._stop = True

    def _held_stamp(self, state: dict):
        """The held file's time while a key is down, else None. Older Knulli never removes the file: its release writes "0" into it (a
        number stands there while the key is down; read on the RG35XX SP, 2026-12-22). That was taken for one more press, so a volume
        card followed every held MENU + volume. A new "0" with no press seen before it is a tap between two checks: it counts once."""
        stamp = self._stamp(self.held)
        try:
            up = stamp is not None and self.held.read_bytes()[:8].strip() == b"0"
        except OSError:
            up = False
        if not up:
            return stamp
        last, state["zero"] = state.get("zero", stamp), stamp
        return stamp if stamp != last and state.get("stamp") is None else None

    @staticmethod
    def _stamp(path: Path):
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None

    def _let_go(self, state: dict) -> bool:
        """Was a volume key let go since the last check (volume-key.sh's up file is newer)? Also a quick tap whose held file
        came and went between two checks. The first look only notes the file."""
        up = self._stamp(self.key_up)
        last = state.get("up", up)
        state["up"] = up
        return up is not None and up != last

    def _follow_volume(self, state: dict, now: float) -> None:
        """For VOLUME_FOLLOW after a volume press: read it again now and then, and show a change."""
        if now >= state.get("volume_until", 0) or now - state.get("volume_read", 0) < self.VOLUME_EVERY:
            return
        state["volume_read"] = now
        value = self.get_volume()
        if value is not None and value != state.get("volume"):
            state["volume"] = value
            self._post("volume", value, "read again after a press")

    def _post(self, kind: str, value, why: str) -> None:
        if value is not None:
            now, last = time.monotonic(), self.latest
            if last is None or last[0] != kind or now - last[2] >= SHOW + FADE:      # a new card, not a step of the one shown
                log.info("%s card: %d %% (%s)", kind, value, why)
            self.latest = (kind, int(value), now)
            if kind == "volume":
                from . import sound_guard
                sound_guard.note(int(value))
            if self.on_post is not None:
                self.on_post()

    def _own(self) -> bool:
        return self.own_light is not None and self.own_light()

    @staticmethod
    def _told(state: dict, kind: str, now: float) -> None:
        """An unsure press is told now. If the key was let go meanwhile no release comes any more, so it ends here: kept, the
        light was followed for good, and the next idle and wake showed the brightness card (2026-12-22)."""
        if state.get("stamp") is not None:
            state["kind"] = kind
            return
        state["kind"] = None
        if kind == "brightness":
            state["follow_until"] = now + 0.6    # let the fade finish on the bar

    def brightness_now(self):
        """Brightness in %, from the backlight itself when there is one. Not from
        knulli-brightness: it locks itself while it fades (~250 ms) and then answers
        nothing, and the bar used to jump to a default 80% (owner: "funky", 2026-11-20)."""
        value = self.light_percent()
        return value if value is not None else self.get_brightness()

    def _volume_after_press(self, before):
        """A volume press: read until the level differs from `before` (knulli-audio and volume-key.sh's own 0.1 s
        wait make it late: 60 to 250 ms), at most VOLUME_WAIT; at the ends (0 or 100 %) the same value."""
        value, waited = None, 0.0
        while waited < self.VOLUME_WAIT - 1e-9:
            self.sleep(self.VOLUME_STEP)
            waited += self.VOLUME_STEP
            value = self.get_volume()
            if value is not None and value != before:
                break
        return value

    def active(self, state: dict, now: float) -> bool:
        """Check often: a key is down, the bar follows a fade, a press is not told yet, the volume is followed, or the card is up."""
        latest = self.latest
        return (state.get("stamp") != state.get("spent") or state.get("kind") is not None or now < state.get("follow_until", 0)
                or now < state.get("volume_until", 0)
                or (latest is not None and now - latest[2] < SHOW + FADE))

    def step(self, state: dict) -> None:
        """One check. `state` carries what the last check saw (kept by _run; tests call
        this directly)."""
        now = time.monotonic()
        if state.get("kind") in ("brightness", "volume") and now >= state.get("live_until", 0):
            state["kind"] = None                    # nothing has changed for a while: this press is over
            state["spent"] = state.get("stamp")     # (and its held file, if still there, says nothing more)
            state.pop("unread", None)
        unsure = state.get("kind") == "unsure"
        following = (state.get("kind") == "brightness" or unsure
                     or now < state.get("follow_until", 0))
        # the light is read only while it is followed (on the RG SP a read is ~0.7 ms of the driver's text)
        own = following and self._own()
        light = self.backlight() if following else None
        own = own or following and self._own()      # (asked on both sides of the read)
        changed = following and state.get("light") is not None and light is not None and light != state["light"]
        if changed and own:
            # CartShelf's own light, going down for idle or coming back: never a card. Only the card of a brightness key
            # pressed meanwhile goes on showing the level
            if state.get("own_press") and self.latest is not None and self.latest[0] == "brightness" and now - self.latest[2] < SHOW:
                self._post("brightness", self.brightness_now(), "its key")
        elif changed:
            # a brightness key's change, fading in: follow it every check. Only then: Knulli
            # also undims the screen when any key (volume too) wakes it, and that used to
            # pop up the brightness bar instead of the volume one (owner, 2026-11-20)
            state["live_until"] = now + self.LIVE
            self._post("brightness", self.brightness_now(), "the light changed after a press")
            if unsure:                  # the screen changed: it was a brightness press
                self._told(state, "brightness", now)
                unsure = False
        elif state.get("unread") and state.get("kind") == "brightness" and light is not None:
            # a brightness press whose level couldn't be read then (nothing was shown): its first readable value
            value = self.brightness_now()
            if value is not None:
                state.pop("unread", None)
                self._post("brightness", value, "its key, read late")
        state["light"] = light
        if unsure and now >= state.get("unsure_until", 0):
            # nothing changed on screen: a volume press after all (e.g. already at 100 %): read now, not the
            # value of before the wait (it was one step old: SP operator, 2026-11-25)
            self._told(state, "volume", now)
            value = self.get_volume()
            if value is not None:
                state["volume"] = value
            self._post("volume", state.get("volume"), "a press that changed nothing")
            state["volume_read"] = now
            state["volume_until"] = now + self.VOLUME_FOLLOW

        stamp = self._held_stamp(state)
        before = state.get("stamp")
        pressed = stamp is not None and stamp != before
        released = before is not None and stamp is None
        holding = stamp is not None and stamp != state.get("spent") and now - state.get("asked", 0) > 0.2
        state["stamp"] = stamp
        if self._let_go(state) and state.get("kind") != "brightness":
            state["volume_until"] = now + self.VOLUME_FOLLOW     # (also a tap whose held file was never seen)
        if released and before == state.get("spent"):
            released = False        # a file left behind goes: no key was let go
        if stamp is None:
            state["spent"] = None
        if pressed:
            state["live_until"] = now + self.LIVE
            state["own_press"] = self._own()
        if not (pressed or released or holding):
            self._follow_volume(state, now)
            return
        # Which key? volume-button is still running while the key is down, with "volup",
        # "voldown", "briup" or "bridown" as its argument (2026-11-19: guessing from the
        # backlight showed the volume bar for brightness, because knulli-brightness fades
        # the change in over ~250 ms, after the check)
        if pressed:
            state["light"] = self.backlight()      # where a brightness change starts from
        kind = self._which(stamp) if (pressed or holding) else None
        if kind is None and state.get("kind") == "unsure":
            return       # still waiting to see what this press changes (even if let go already)
        kind = kind or state.get("kind")
        state["asked"] = now
        if kind is None and pressed:
            # 2026-11-21 (owner: the volume bar kept showing for brightness): when the press
            # can't be told, don't assume volume. If the volume changed it was a volume press;
            # else wait UNSURE_WAIT for the screen's brightness to change (followed above)
            self.sleep(0.05)   # let knulli-audio finish setting it
            value = self.get_volume()
            before_volume = state.get("volume")
            state["volume"] = value
            if value is not None and before_volume is not None and value != before_volume:
                kind = "volume"
            else:
                state["kind"] = "unsure"
                state["unsure_until"] = now + UNSURE_WAIT
                return
        kind = kind or "volume"
        state["kind"] = kind
        if kind == "brightness":
            if pressed:   # show the bar at once; the backlight checks above follow the fade
                value = self.brightness_now()
                if value is None:
                    state["unread"] = True      # shown when it can be read (never a stored value meanwhile)
                self._post("brightness", value, "its key")
        else:
            value = self._volume_after_press(state.get("volume")) if pressed else self.get_volume()
            if value is not None and (pressed or value != state.get("volume")):
                self._post("volume", value, "its key")
            if value is not None:
                if value != state.get("volume"):
                    state["live_until"] = time.monotonic() + self.LIVE
                state["volume"] = value
            state["volume_read"] = time.monotonic()
            state["volume_until"] = state["volume_read"] + self.VOLUME_FOLLOW
        if released:
            if state.get("kind") == "brightness":
                state["follow_until"] = now + 0.6    # let the fade finish on the bar
            state["kind"] = None
            state.pop("unread", None)

    def _which(self, stamp):
        """The press's kind; which_key takes the held file's time (the mark beside it), a test's stand-in may not."""
        try:
            return self.which(stamp)
        except TypeError:
            return self.which()

    def _seed(self) -> dict:
        """The starting state: the volume now, so a press can be told by whether it changed, and a held file that is there
        already (left behind, or a press made in the game), which is no new press."""
        state: dict = {}
        stamp = self._held_stamp(state)
        state.update(stamp=stamp, spent=stamp)
        try:
            state["volume"] = self.get_volume()
        except Exception:
            pass
        return state

    def _let_stuck_go(self, state: dict, now: float) -> None:
        """The held file stays with no volume key down (or for STUCK_S, should the kernel not say): Knulli's volume-button still repeats
        a press nobody makes (SP 1 2026-12-22: two hours, ~85 new processes a second, the processor at full speed). Knulli's own
        release ends it, once per press. volume-key.sh does the same during a game; this also finds one left from before a start."""
        stamp = state.get("stamp")
        if stamp is None or stamp != state.get("held_stamp"):
            state["held_stamp"], state["held_from"], state["held_ask"] = stamp, now, now + STUCK_ASK_S
        elif state["held_from"] is not None and now >= state["held_ask"]:
            state["held_ask"] = now + STUCK_ASK_S
            held = now - state["held_from"]
            if held >= STUCK_S or self.key_down() is False:
                state["held_from"] = None
                log.warning("a volume key counted as down for %.0f s: its release was lost, let go now", held)
                self.let_go()

    def _run(self) -> None:
        state: dict = self._seed()
        while not self._stop:
            if self.paused:
                state = {}          # after a game, start fresh (no pop-up for changes made in it)
            else:
                if not state:
                    state = self._seed()    # back from a game: the volume as it is now
                try:
                    self.step(state)
                    self._let_stuck_go(state, time.monotonic())
                except Exception:   # a check failing must never stop CartShelf
                    pass
            busy = not self.paused and self.active(state, time.monotonic())
            time.sleep(min(self.interval, self.FAST) if busy else self.interval)


def alpha(latest, now: float) -> float:
    """How visible the pop-up is (0..1) for the newest change."""
    if not latest:
        return 0.0
    age = now - latest[2]
    if age < SHOW:
        return 1.0
    if age < SHOW + FADE:
        return 1.0 - (age - SHOW) / FADE
    return 0.0
