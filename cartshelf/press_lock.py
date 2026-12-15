"""Press-code lock (owner, 2026-12-08, mock pick A): a security option, OFF by default, that asks for a code of 4 to 6 button
presses when CartShelf starts after a power-on and when the handheld wakes from sleep.

No drawing here (press_lock_look.py), no pygame. The app keeps one PressLock (`App.press_lock`) and a CodeEntry while a code is
being chosen (`App.code_entry`).

What locks it:
    - CartShelf starting in a new boot of the device (power-on, reboot). A restart of CartShelf in the same boot without a sleep
      in between (Close CartShelf while playing, handoff.py) stays unlocked: <data_dir>/lock-state.json keeps the boot id and the
      sleep clock at the last unlock.
    - A sleep of more than SLEPT_S seconds: CLOCK_BOOTTIME counts sleep and CLOCK_MONOTONIC doesn't, so their difference grows by
      exactly the time asleep. Checked once a second in the menus (nothing during a game: games first). A sleep during a game
      shows the lock when the game ends.
    - "Lock now" on its page.
PC (Windows) has no such clocks: there it locks at every start only (the row is the handheld's anyway, menus.security_page).

Never locked out (owner's rule): two ways back that need no code.
    1. An empty file called cartshelf-unlock.txt at the top of the SD card's games partition (next to the roms folder), or in
       CartShelf's own folder: at the next start the lock is switched off and the file deleted.
    2. Over SSH: set "press_lock": false in /userdata/system/cartshelf/config.json and restart CartShelf.
The code itself is stored as a salted SHA-256, not as the presses, so a look at config.json doesn't give it away. This lock keeps
people out of CartShelf; it does not encrypt the SD card (said in the README).
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import sys
import time
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)

PAGE = "Security"
TOGGLE = "Lock with a press code"
MIN_PRESSES, MAX_PRESSES = 4, 6
TRIES, WAIT_S = 5, 30            # 5 wrong codes in a row: 30 s before the next try
SLEPT_S = 5.0                    # asleep longer than this: locked when it wakes
CHECK_EVERY = 1.0                # seconds between sleep-clock reads
STATE_FILE = "lock-state.json"
UNLOCK_FILE = "cartshelf-unlock.txt"

# Buttons a code may use: the d-pad and the face / shoulder buttons. Not START (it finishes a new code), SELECT (clears it),
# MENU / Function (Knulli's hotkey) or the power button (sleep).
BUTTONS = ("up", "down", "left", "right", "a", "b", "x", "y", "l", "r", "l2", "r2")
NAMES = {"up": "Up", "down": "Down", "left": "Left", "right": "Right", "a": "A", "b": "B", "x": "X", "y": "Y",
         "l": "L1", "r": "R1", "l2": "L2", "r2": "R2"}


# -- clocks and files ------------------------------------------------------------------------------------------------

def slept_total() -> float | None:
    """Seconds this device has been asleep since it was switched on (Linux / Android), else None."""
    if not sys.platform.startswith("linux") or not hasattr(time, "CLOCK_BOOTTIME"):
        return None
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)
    except OSError:
        return None


def boot_id() -> str:
    from .handoff import boot_id as _boot
    return _boot()


def hash_code(code, salt: str) -> str:
    return hashlib.sha256((salt + ":" + "-".join(code)).encode("ascii")).hexdigest()


def make_code(code) -> dict:
    """What config.json keeps for a code: its length (the dots) and a salted hash."""
    salt = secrets.token_hex(8)
    return {"n": len(code), "salt": salt, "hash": hash_code(code, salt)}


def valid_code(stored) -> bool:
    return (isinstance(stored, dict) and isinstance(stored.get("salt"), str) and isinstance(stored.get("hash"), str)
            and isinstance(stored.get("n"), int) and MIN_PRESSES <= stored["n"] <= MAX_PRESSES)


def unlock_files(cfg) -> list:
    """Where the recovery file may be: the top of the games partition (next to roms) and CartShelf's own folder."""
    out = []
    roms = getattr(cfg, "roms_dir", None)
    if roms is not None:
        out.append(Path(roms).parent / UNLOCK_FILE)
    out.append(Path(cfg.data_dir) / UNLOCK_FILE)
    return out


# -- the lock -------------------------------------------------------------------------------------------------------

class PressLock:
    def __init__(self, enabled: bool = False, code=None, data_dir=None):
        self.code = code if valid_code(code) else None
        self.enabled = bool(enabled) and self.code is not None     # on without a usable code = off (nobody locked out)
        self.data_dir = Path(data_dir) if data_dir is not None else None
        self.locked = False
        self.typed: list = []
        self.wrong = 0
        self.wait_until = 0.0
        self.message = ""
        self.base = None             # slept_total() at the last unlock (or start)
        self._next_check = 0.0
        self.notice = ""             # a toast for the app to show once (the unlock file was used)

    @property
    def length(self) -> int:
        return self.code["n"] if self.code else 0

    # -- start / sleep -----------------------------------------------------------------------------------------------
    def start(self, slept=None, boot=None) -> None:
        """CartShelf just started: locked unless this boot was unlocked before and the device hasn't slept since."""
        slept = slept_total() if slept is None else slept
        boot = boot_id() if boot is None else boot
        self.base = slept
        if not self.enabled:
            return
        st = self._read_state()
        same = bool(boot) and st.get("boot") == boot
        try:
            awake = slept is not None and slept - float(st.get("slept")) <= SLEPT_S
        except (TypeError, ValueError):
            awake = False
        if same and awake:
            self.base = float(st["slept"])
            return
        self.lock()

    def tick(self, now: float, slept=None) -> bool:
        """Once a frame (reads the clock once a second). True = it has just locked (the device slept)."""
        if not self.enabled or self.locked or now < self._next_check:
            return False
        self._next_check = now + CHECK_EVERY
        slept = slept_total() if slept is None else slept
        if slept is None:
            return False
        if self.base is None:
            self.base = slept
            return False
        if slept - self.base > SLEPT_S:
            log.info("press lock: slept %.0f s, locked", slept - self.base)
            self.lock()
            return True
        return False

    def lock(self) -> None:
        if self.enabled:
            self.locked = True
            self.typed = []
            self.message = ""

    def _unlock(self) -> None:
        self.locked = False
        self.typed = []
        self.wrong = 0
        self.message = ""
        self.base = slept_total()
        self._write_state()

    # -- typing the code ---------------------------------------------------------------------------------------------
    def press(self, button: str, now: float) -> str:
        """A button on the lock screen: "open" (right code), "wrong", "more", "wait" or "" (not a code button)."""
        if not self.locked or button not in BUTTONS:
            return ""
        if now < self.wait_until:
            self.message = f"Too many tries. Wait {int(self.wait_until - now) + 1} seconds."
            return "wait"
        self.typed.append(button)
        self.message = ""
        if len(self.typed) < self.length:
            return "more"
        if hash_code(self.typed, self.code["salt"]) == self.code["hash"]:
            self._unlock()
            return "open"
        self.typed = []
        self.wrong += 1
        if self.wrong % TRIES == 0:
            self.wait_until = now + WAIT_S
            self.message = f"Too many tries. Wait {WAIT_S} seconds."
        else:
            self.message = "Wrong code. Try again."
        return "wrong"

    # -- settings ----------------------------------------------------------------------------------------------------
    def set_code(self, code) -> None:
        """A new code (already checked by CodeEntry); turns the lock on. Unlocked right now: the owner just typed it twice."""
        self.code = make_code(code)
        self.enabled = True
        self._unlock()

    def turn_off(self) -> None:
        self.enabled = False
        self.locked = False
        self.typed = []

    def to_config(self) -> dict:
        return {"press_lock": self.enabled, "press_lock_code": self.code or {}}

    def recover(self, cfg) -> bool:
        """The unlock file is there: lock off (the app saves it), file deleted. True when it was used."""
        for f in unlock_files(cfg):
            try:
                if not f.is_file():
                    continue
            except OSError:
                continue
            try:
                f.unlink()
            except OSError:
                log.warning("press lock: could not delete %s", f)
            was = self.enabled
            self.turn_off()
            log.info("press lock: unlock file %s found, lock off", f)
            if was:
                self.notice = "Press-code lock turned off (unlock file found)"
            return True
        return False

    # -- lock-state.json ---------------------------------------------------------------------------------------------
    def _read_state(self) -> dict:
        if self.data_dir is None:
            return {}
        try:
            data = json.loads((self.data_dir / STATE_FILE).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_state(self) -> None:
        if self.data_dir is None:
            return
        path = self.data_dir / STATE_FILE
        try:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"boot": boot_id(), "slept": self.base}), encoding="utf-8")
            safe_fs.replace(tmp, path)
        except OSError:
            log.warning("press lock: could not write %s", path)

    # -- its page (System > Advanced > Security) --------------------------------------------------------------------
    def menu_items(self, app) -> list:
        from .menus import Item

        def turn(on):
            if on and not self.enabled:
                app.ask_press_code()             # on only once a code has been typed twice
                return
            if not on and self.enabled:
                self.turn_off()
                app.save_press_lock()
            self.rows_again(app)

        rows = [Item(TOGGLE, "toggle", get=lambda: self.enabled, set=turn,
                     help="Asks for a code of 4 to 6 button presses at power-on and after sleep. Off by default.")]
        if self.enabled:
            rows += [Item("Change press code", action=app.ask_press_code,
                          help=f"Now {self.length} presses. Type a new one twice."),
                     Item("Lock now", action=self.lock, close=True, help="Shows the lock screen right away.")]
        return rows

    def rows_again(self, app) -> None:
        """The Security page, if it is open (or under the code entry), with this state's rows."""
        menu = getattr(app, "menu", None)
        while menu is not None and menu.title != PAGE:
            menu = menu.parent
        if menu is not None:
            from .menus import security_items
            menu.items = security_items(app)
            menu.sel = min(menu.sel, len(menu.items) - 1)
            menu.load()


class CodeEntry:
    """Choosing a code: press 4 to 6 buttons, START; the same again, START. SELECT clears the presses (with none: cancels)."""

    def __init__(self, lock: PressLock):
        self.lock = lock
        self.first: list | None = None
        self.typed: list = []
        self.message = ""
        self.done = False
        self.saved = False

    @property
    def again(self) -> bool:
        return self.first is not None

    def press(self, button: str) -> None:
        if button in BUTTONS and len(self.typed) < MAX_PRESSES:
            self.typed.append(button)
            self.message = ""

    def confirm(self) -> bool:
        """START. True = saved (screen done)."""
        if len(self.typed) < MIN_PRESSES:
            self.message = f"Press at least {MIN_PRESSES} buttons, then START."
            return False
        if self.first is None:
            self.first, self.typed = self.typed, []
            return False
        if self.typed != self.first:
            self.first, self.typed = None, []
            self.message = "Those didn't match. Start again."
            return False
        self.lock.set_code(self.typed)
        self.done = self.saved = True
        return True

    def clear(self) -> None:
        """SELECT: the presses so far go; with none, it cancels."""
        if self.typed:
            self.typed = []
            self.message = ""
        else:
            self.done = True


def from_config(cfg) -> PressLock:
    get = (lambda k, d=None: cfg.get(k, d)) if isinstance(cfg, dict) else (lambda k, d=None: getattr(cfg, k, d))
    data = cfg.get("data_dir") if isinstance(cfg, dict) else getattr(cfg, "data_dir", None)
    return PressLock(enabled=bool(get("press_lock", False)), code=get("press_lock_code", None), data_dir=data)


def names(buttons) -> list:
    return [NAMES.get(b, b.upper()) for b in buttons]
