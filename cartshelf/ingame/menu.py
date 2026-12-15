"""The in-game menu's rows and cursor (owner's mock-ups 1 / 2a, 2026-12-01), as data: what is drawn and what a key does. Nothing here
draws or touches the game.

Rows: Resume / Save state / Load state "N min ago" (RetroArch games only) / Brightness / Volume / Sleep (when SLEEP) / Quit game. Up / Down move
(and wrap: Up from Resume is Quit game), Left / Right change a slider at once, A does a row, B resumes. Quit game asks once on its own
row ("Press A again"), no extra page (fewest clicks; a quit loses unsaved progress).

Stage 3 (owner's pick C): tabs, L1 / R1: Menu | Achievements (owner: "I just want the first 2 tabs": This game went; its rows
stay on CartShelf's own START menu). Achievements: a badge grid, the D-pad moves the chosen badge. B resumes from any tab.
"""
from __future__ import annotations

from . import geom, pad

HELP = {
    "resume": "Back to the game, right where you were.",
    "save": "Left / Right: the slot. A saves into it (a state already there is replaced) and goes back to the game.",
    "load": "Left / Right: the slot. A loads it and goes back to the game.",
    "brightness": "Left / Right: the screen's brightness.",
    "volume": "Left / Right: the sound.",
    "sleep": "Puts the handheld to sleep, as the power button does. The game carries on when it wakes.",
    "quit": "Closes the game and goes back to CartShelf. Progress you haven't saved is lost.",
    "quit_ra": "Closes the game the way RetroArch does (it keeps its auto save) and goes back to CartShelf.",
    # the first row's line once, after a save that missed its slot (watcher.check_save); never a row of its own
    "save_moved": "Your last save went into another slot than the one you chose: it is the newest in Load state.",
    "save_missing": "Your last save may not have been written: check Load state, or save again.",
}
AGAIN = "Press A again"
# Sleep (fix 2026-12-03, owner's OK): the menu closes and the game runs again first, then Knulli's own suspend, as the power
# button during play (watcher.sleep). Before the fix, Sleep suspended with the game still frozen, and with a Weston port the SP
# neither slept nor woke. False = the stopgap: no Sleep row (the power button still sleeps the SP).
SLEEP = True


class _Plain:
    """What @dataclass gave Row and Menu (fields compared in order, a repr), without importing dataclasses (+ inspect): the watcher
    imports this module inside the tap wait (2026-12-04)."""
    _FIELDS: tuple = ()
    __hash__ = None

    def _values(self) -> tuple:
        return tuple(getattr(self, f) for f in self._FIELDS)

    def __eq__(self, other):
        if other.__class__ is not self.__class__:
            return NotImplemented
        return self._values() == other._values()

    def __repr__(self) -> str:
        return "%s(%s)" % (type(self).__name__, ", ".join(f"{f}={getattr(self, f)!r}" for f in self._FIELDS))


class Row(_Plain):
    _FIELDS = ("key", "label", "kind", "value", "right", "help", "off", "options", "help_key")

    def __init__(self, key: str, label: str, kind: str = "action", value: int = 0, right: str = "", help: str = "",
                 off: bool = False, options: tuple = (), help_key: str = ""):
        self.key, self.label = key, label
        self.kind = kind                # "action" | "slider" | "choice"
        self.value, self.right, self.help = value, right, help
        self.off = off                  # shown dimmed, the cursor passes over it
        self.options = options          # a choice's ((value, words), ...): Save / Load state's slots
        self.help_key = help_key        # the help line drawn for this row, when not its own (a notice: HELP["save_moved"])


def light_step(value: int, way: int) -> int:
    """Brightness steps as the MENU + volume keys and the Display slider: 5 % steps, 1 % the last step down."""
    if way > 0:
        return min(100, 5 if value < 5 else (value // 5 + 1) * 5)
    if value <= 5:
        return 1
    return max(5, (value + 4) // 5 * 5 - 5)


def sound_step(value: int, way: int) -> int:
    """5 % steps, 0 to 100 (off the grid: to the next step that way)."""
    if way > 0:
        return min(100, (value // 5 + 1) * 5)
    return max(0, ((value + 4) // 5 - 1) * 5)


def slot_rows(slots: list, now: float, last_loaded=None) -> list:
    """Save state and Load state as choices of slot (owner 2026-12-01). slots = [(slot, file time)] (retroarch.slots).
    Save starts on the newest slot (owner: "Newest slot"); one Right past the last is "New slot" (the next number, as RetroArch's
    own MENU + Y makes). Load starts on the slot loaded last in this game, else the newest; each choice shows its age."""
    from .retroarch import age_words
    have = [n for n, _ in slots]
    newest = max(slots, key=lambda s: s[1])[0] if slots else None
    new = (max(have) + 1) if have else 1
    save = Row("save", "Save state", "choice", newest if newest is not None else new,
               options=tuple((n, f"Slot {n}") for n in have) + ((new, "New slot"),), help=HELP["save"])
    if not slots:
        load = Row("load", "Load state", right="None yet", help=HELP["load"], off=True)
    else:
        start = last_loaded if last_loaded in have else newest
        load = Row("load", "Load state", "choice", start,
                   options=tuple((n, f"Slot {n}  ·  {age_words(t, now)}") for n, t in slots), help=HELP["load"])
    return [save, load]


def rows(kind: str, slots=None, brightness: int = 50, volume: int = 50, now: float = 0.0, last_loaded=None,
         states: bool = True, notice=None) -> list:
    """The menu's rows. Save / Load state only for a RetroArch game whose core can save states (`states`); ports and standalone
    emulators get none at all (owner: "do not show these options like load and save state for games that dont have states").
    `notice`: a HELP key shown as the first row's line (where the cursor starts), e.g. after a save that missed its slot."""
    out = [Row("resume", "Resume", help=HELP["resume"])]
    if notice in HELP:
        out[0].help_key, out[0].help = notice, HELP[notice]
    if kind == "retroarch" and states:
        out += slot_rows(list(slots or []), now, last_loaded)
    out += [Row("brightness", "Brightness", "slider", brightness, help=HELP["brightness"]),
            Row("volume", "Volume", "slider", volume, help=HELP["volume"])]
    if SLEEP:
        out.append(Row("sleep", "Sleep", help=HELP["sleep"]))
    out.append(Row("quit", "Quit game", right="Back to CartShelf", help=HELP["quit_ra" if kind == "retroarch" else "quit"]))
    return out


def words_of(row: Row) -> str:
    """What a choice row shows: its value's words (the first choice's when the value isn't one of them)."""
    return next((w for v, w in row.options if v == row.value), row.options[0][1]) if row.options else ""


class Menu(_Plain):
    _FIELDS = ("rows", "sel", "armed", "changed", "tab", "ach", "asel")

    def __init__(self, rows: list, sel: int = 0, armed: bool = False, changed: list | None = None, tab: int = geom.TAB_MENU,
                 ach: list | None = None, asel: int = 0):
        self.rows, self.sel = rows, sel
        self.armed = armed              # Quit game asked once
        self.changed = [] if changed is None else changed
        self.tab = tab
        self.ach = [] if ach is None else ach           # the achievements (extras.achievements' items)
        self.asel = asel

    @property
    def row(self) -> Row:
        return self.rows[self.sel]

    def _move(self, way: int) -> None:
        n = len(self.rows)
        for _ in range(n):
            self.sel = (self.sel + way) % n
            if not self.rows[self.sel].off:
                return

    def _disarm(self) -> None:
        if self.armed:
            self.armed = False
            q = next(r for r in self.rows if r.key == "quit")
            q.right = "Back to CartShelf"

    def key(self, code: int):
        """One key down. Returns what to do: None, ("set", key, value), ("slot", key, value), ("tab", n), or "resume" / "save" /
        "load" / "sleep" / "quit"."""
        if code in (pad.L1, pad.R1):
            self._disarm()
            self.tab = (self.tab + (1 if code == pad.R1 else -1)) % len(geom.TABS)
            return ("tab", self.tab)
        if code == pad.B:
            return "resume"
        if self.tab == geom.TAB_ACH:
            return self._ach_key(code)
        if code in (pad.UP, pad.DOWN):
            self._disarm()
            self._move(-1 if code == pad.UP else 1)
            return None
        if code in (pad.LEFT, pad.RIGHT) and self.row.kind == "choice" and self.row.options:
            values = [v for v, _ in self.row.options]
            i = values.index(self.row.value) if self.row.value in values else 0
            i = max(0, min(len(values) - 1, i + (1 if code == pad.RIGHT else -1)))
            if values[i] == self.row.value:
                return None
            self.row.value = values[i]
            return ("slot", self.row.key, values[i])
        if code in (pad.LEFT, pad.RIGHT) and self.row.kind == "slider":
            way = -1 if code == pad.LEFT else 1
            step = light_step if self.row.key == "brightness" else sound_step
            new = step(self.row.value, way)
            if new == self.row.value:
                return None
            self.row.value = new
            return ("set", self.row.key, new)
        if code == pad.B:
            return "resume"
        if code == pad.A:
            r = self.row
            if r.off or r.kind not in ("action", "choice"):
                return None
            if r.key == "quit":
                if not self.armed:
                    self.armed, r.right = True, AGAIN
                    return None
                return "quit"
            self._disarm()
            return r.key
        return None

    def _ach_key(self, code: int):
        n = len(self.ach)
        if not n:
            return None
        step = {pad.LEFT: -1, pad.RIGHT: 1, pad.UP: -geom.COLS, pad.DOWN: geom.COLS}.get(code)
        if step is None:
            return None
        new = self.asel + step
        if 0 <= new < n:
            self.asel = new
        elif code == pad.DOWN and self.asel // geom.COLS < (n - 1) // geom.COLS:
            self.asel = n - 1                       # the last row is short: go to its last badge
        return None

    def view(self) -> dict:
        """What the drawing needs, as plain data (sent to draw.py)."""
        return {"sel": self.sel, "armed": self.armed, "tab": self.tab, "asel": self.asel,
                "rows": [{"key": r.key, "label": r.label, "kind": r.kind, "value": r.value, "right": r.right, "help": r.help,
                          **({"help_key": r.help_key} if r.help_key else {}),
                          "off": r.off, "words": (f"< {words_of(r)} >" if i == self.sel and r.kind == "choice" else words_of(r))}
                         for i, r in enumerate(self.rows)]}

    def value_of(self, key: str):
        return next((r.value for r in self.rows if r.key == key), None)
