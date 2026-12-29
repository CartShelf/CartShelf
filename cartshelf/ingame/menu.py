"""The in-game menu's rows and cursor (owner's mock-ups 1 / 2a, 2026-12-01), as data: what is drawn and what a key does. Nothing here
draws or touches the game.

Rows: Resume / Save state / Load state "N min ago" / Rewind (RetroArch games only) / Brightness / Volume / Sleep (when SLEEP) /
RetroArch menu (RetroArch games only) / Quit game. Up / Down move
(and wrap: Up from Resume is Quit game), Left / Right change a slider at once, A does a row, B resumes. Quit game asks once on its own
row ("Press A again"), no extra page (fewest clicks; a quit loses unsaved progress).

Stage 3 (owner's pick C): tabs, L1 / R1: Menu | Achievements (owner: "I just want the first 2 tabs": This game went; its rows
stay on CartShelf's own START menu). Achievements: a badge grid, the D-pad moves the chosen badge. B resumes from any tab.
"""
from __future__ import annotations

from .. import xy_keys
from . import geom, pad

HELP = {
    "resume": "Back to the game, right where you were.",
    "save": "Left / Right: the slot. A saves into it (a state already there is replaced). "
            + xy_keys.words("While playing: MENU + Y."),
    "load": "Left / Right: the slot. A loads it and goes back to the game.",
    # Rewind and RetroArch menu (owner 2026-12-18: "I don't want anyone to ever have to open EmulationStation for anything"; a gift
    # SP's friend opened it to find rewind). The help lines name RetroArch's own shortcuts too, so nobody needs to look them up.
    "rewind": "Left / Right: how far. A goes back that far. While playing: hold MENU + Left.",
    "rewind_off": "Rewind is off for this system. A turns it on: it works from the game's next start.",
    "ra_menu": "RetroArch's own menu. Changes there last until the game closes; to keep one, use Settings here.",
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
CLOSING = "Closing..."      # the Quit row from the press until the game is gone (a port's launcher may clean up for some seconds)
REWIND_S = ((5, "5 seconds"), (10, "10 seconds"), (30, "30 seconds"))   # how far Rewind goes back (owner's mock-up A)
REWIND_START = 10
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


def rewind_row(on: bool = True, seconds: int = REWIND_START) -> Row:
    """Rewind (owner's pick A, 2026-12-18): a choice of how far back when RetroArch was started with rewind on; else one press turns it
    on for the system (RetroArch only rewinds when it was on at the game's start)."""
    if not on:
        return Row("rewind", "Rewind", right="Off", help=HELP["rewind_off"], help_key="rewind_off")
    return Row("rewind", "Rewind", "choice", seconds, options=REWIND_S, help=HELP["rewind"])


def rows(kind: str, slots=None, brightness: int = 50, volume: int = 50, now: float = 0.0, last_loaded=None,
         states: bool = True, notice=None, rewind=True, rewind_s: int = REWIND_START) -> list:
    """The menu's rows. Save / Load state only for a RetroArch game whose core can save states (`states`); ports and standalone
    emulators get none at all (owner: "do not show these options like load and save state for games that dont have states").
    `notice`: a HELP key shown as the first row's line (where the cursor starts), e.g. after a save that missed its slot.
    `rewind`: whether RetroArch runs with rewind on (the Rewind row's choice) or not (its "Off" row turns it on); None = no Rewind row
    (owner 2026-12-18: leave it off for the systems Knulli keeps it off for)."""
    out = [Row("resume", "Resume", help=HELP["resume"])]
    if notice in HELP:
        out[0].help_key, out[0].help = notice, HELP[notice]
    if kind == "retroarch" and states:
        out += slot_rows(list(slots or []), now, last_loaded)
        if rewind is not None:                  # None: Knulli never rewinds this system (PS1, N64, Dreamcast, Saturn ...): no row
            out.append(rewind_row(bool(rewind), rewind_s))
    out += [Row("brightness", "Brightness", "slider", brightness, help=HELP["brightness"]),
            Row("volume", "Volume", "slider", volume, help=HELP["volume"])]
    if SLEEP:
        out.append(Row("sleep", "Sleep", help=HELP["sleep"]))
    if kind == "retroarch":
        out.append(Row("ra_menu", "RetroArch menu", right="Settings", help=HELP["ra_menu"]))
    out.append(Row("quit", "Quit game", right="Back to CartShelf", help=HELP["quit_ra" if kind == "retroarch" else "quit"]))
    return out


def words_of(row: Row) -> str:
    """What a choice row shows: its value's words (the first choice's when the value isn't one of them)."""
    return next((w for v, w in row.options if v == row.value), row.options[0][1]) if row.options else ""


# -- the Controls tab (the button mapper, owner's pick A5 2026-12-17) -----------------------------------------------------------
CTL_HELP = {
    "scope": "Left / Right: this game only, or every game on this system.",
    "pick": "Press A, then the button it should act as.",
    "reset": "Every button back to what it was. Press A.",
    "dpad": "The D-pad stays as it is. Any other button can act as a D-pad way.",
    "next_start": "Changed. This game takes it the next time it starts.",
    "own": "This game has its own Controls page in its menu, so its buttons are changed there.",
    "hold": "Press A, then the button to hold: L1, R1, L2 or R2. Only when the game starts from CartShelf.",
    "press_hold": "Press L1, R1, L2 or R2. A button another row holds: the two swap MENU cancels.",
    "press_hold_none": "Press R1 or R2. Its button again: none MENU cancels.",
    "speed_live": "How fast the pointer moves. Left / Right changes it; the game takes it at once.",
    "speed": "How fast the pointer moves. Left / Right changes it.",
    "speed_port": "How fast the pointer moves. Left / Right changes it; the game takes it at its next start.",
}
# the cursor's walk over the drawing: Up / Down within a column, Left / Right across (mock-up A5)
_LEFT_COL = ("L1", "L2", "SELECT")
_RIGHT_COL = ("R1", "R2", "X", "Y", "A", "B", "START")
_ACROSS = {"L1": "R1", "L2": "R2", "SELECT": "START", "R1": "L1", "R2": "L2", "X": "L2", "Y": "L2", "A": "SELECT",
           "B": "SELECT", "START": "SELECT"}
CODE_NAMES = {pad.A: "A", pad.B: "B", pad.X: "X", pad.Y: "Y", pad.L1: "L1", pad.R1: "R1", pad.SELECT: "SELECT", pad.L2: "L2", pad.R2: "R2",
              pad.START: "START", pad.UP: "UP", pad.DOWN: "DOWN", pad.LEFT: "LEFT", pad.RIGHT: "RIGHT"}


def missing(mapping: dict) -> list:
    """The buttons nothing acts as now (owner 2026-12-17: several may share one; the tab says when one is left out)."""
    from .controls import clean
    m = clean(mapping)
    keys = ("A", "B", "X", "Y", "L1", "R1", "L2", "R2", "SELECT", "START")
    have = {m.get(b, b) for b in keys}
    return [b for b in keys if b not in have]


BASE_TABS = (geom.TAB_MENU, geom.TAB_ACH, geom.TAB_CTL)
# a pad code -> Knulli's input name (shortcuts.BUTTONS); MENU and the volume keys are never a shortcut's button
ES_NAME = {pad.A: "a", pad.B: "b", pad.X: "x", pad.Y: "y", pad.L1: "pageup", pad.R1: "pagedown", pad.L2: "l2", pad.R2: "r2",
           pad.SELECT: "select", pad.START: "start", pad.UP: "up", pad.DOWN: "down", pad.LEFT: "left", pad.RIGHT: "right"}
PAIR_OF = {"up": ("up", "down"), "down": ("up", "down"), "pageup": ("pageup", "pagedown"), "pagedown": ("pageup", "pagedown"),
           "l2": ("r2", "l2"), "r2": ("r2", "l2"), "left": ("right", "left"), "right": ("right", "left")}
SET_HELP = {"scope": "Left / Right: this game only, or every game of its system. Changes take effect next time it starts.",
            "sc_scope": "Left / Right: this game only, or every game of its system. Takes effect next time it starts.",
            "sc_row": "A, then hold MENU and press the new button. Only the second button changes.",
            "sc_wait": "Hold MENU and press the new button. B: keep it as it is.",
            "sc_pair": "Change slot needs a pair: hold MENU and press Up, Left, L1 or L2.",
            "sc_reset": "Every shortcut back to the level above's. Press A.",
            "sc_pair_taken": "That button is Change slot's: change Change slot first, or pick another.",
            "sc_taken": "Another shortcut has that button: change that one first, or pick another."}


def row_help(words: str) -> str:
    """A Settings row's help in the game: Knulli reads knulli.conf when a game starts."""
    return f"{words} From the next start." if words else ""


def sc_button_words(btns) -> str:
    """A shortcut row's button(s) as its chip says them: "L2", "Up / Down"; "None" when the action has no button."""
    from ..shortcuts import BUTTONS
    got = [b for b in btns if b]
    return " / ".join(BUTTONS.get(b, b) for b in got) if got and len(got) == len(btns) else "None"


class Menu(_Plain):
    _FIELDS = ("rows", "sel", "armed", "changed", "tab", "ach", "asel", "ctl", "csel", "capture")

    def __init__(self, rows: list, sel: int = 0, armed: bool = False, changed: list | None = None, tab: int = geom.TAB_MENU,
                 ach: list | None = None, asel: int = 0, ctl: dict | None = None, csel: str = "A", capture: bool = False):
        self.ctl = ctl if ctl is not None else {"own": False, "map": {}, "scope": "game"}
        self.csel = csel                # the Controls tab's cursor: "scope", a button's name, "reset"
        self.capture = capture          # A pressed on a button: the next button pressed is what it acts as
        self.rows, self.sel = rows, sel
        self.armed = armed              # Quit game asked once
        self.closing = False            # Quit was chosen: the game is being closed (show_closing)
        self.changed = [] if changed is None else changed
        self.tab = tab
        self.ach = [] if ach is None else ach           # the achievements (extras.achievements' items)
        self.asel = asel
        self.tabs = BASE_TABS           # the tabs this game has (watcher.more_tabs: Settings, Shortcuts)
        self.sets = None                # Settings: {"scope", "short", "rows" (emu_rows.model), "sel" (0 = Change for), "top"}
        self.sc = None                  # Shortcuts: {"scope", "short", "rows" ({"key", "label", "btns", "changed"}), "sel", "top",
        #                                  "capture" (the row waiting for MENU + its button), "note" (help: why not)}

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

    def key(self, code: int, held: bool = False):
        """One key down (`held`: MENU is down). Returns what to do: None, ("set", key, value), ("slot", key, value), ("tab", n),
        ("conf", knulli.conf key, value), ("set_scope", scope), ("sc_scope", scope), ("sc_assign", row, button), ("sc_reset",), or
        "resume" / "save" / "load" / "rewind" / "rewind_on" / "ra_menu" / "sleep" / "quit"."""
        if self.tab == geom.TAB_CTL and self.capture:
            return self._ctl_capture(code)
        if self.tab == geom.TAB_SC and self.sc and self.sc.get("capture"):
            return self._sc_capture(code, held)
        if code in (pad.L1, pad.R1):
            self._disarm()
            tabs = list(self.tabs)
            i = tabs.index(self.tab) if self.tab in tabs else 0
            self.tab = tabs[(i + (1 if code == pad.R1 else -1)) % len(tabs)]
            return ("tab", self.tab)
        if code == pad.B:
            return "resume"
        if self.tab == geom.TAB_ACH:
            return self._ach_key(code)
        if self.tab == geom.TAB_CTL:
            return self._ctl_key(code)
        if self.tab == geom.TAB_SET:
            return self._set_key(code)
        if self.tab == geom.TAB_SC:
            return self._sc_key(code)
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
            if r.key == "rewind" and r.kind == "action":
                return "rewind_on"
            return r.key
        return None

    # -- Settings and Shortcuts (owner 2026-12-18: the This game panel's tabs in the game too) -----------------------------------

    @staticmethod
    def _walk(d: dict, code: int, n: int) -> None:
        """Up / Down over n rows (row 0 = Change for), the page scrolled so the chosen one shows."""
        d["sel"] = (d.get("sel", 0) + (1 if code == pad.DOWN else -1)) % n
        top = d.get("top", 0)
        if d["sel"] < top:
            top = d["sel"]
        elif d["sel"] >= top + geom.SET_ROWS:
            top = d["sel"] - geom.SET_ROWS + 1
        d["top"] = top

    def _set_key(self, code: int):
        s = self.sets
        if not s:
            return None
        rows = s["rows"]
        if code in (pad.UP, pad.DOWN):
            self._walk(s, code, len(rows) + 1)
            return None
        if code not in (pad.LEFT, pad.RIGHT):
            return None
        if s["sel"] == 0:
            return ("set_scope", "system" if s.get("scope", "game") == "game" else "game")
        r = rows[s["sel"] - 1]
        values = [""] + [v for v, _ in r["options"]]
        i = values.index(r["value"]) if r["value"] in values else 0
        i = max(0, min(len(values) - 1, i + (1 if code == pad.RIGHT else -1)))
        if values[i] == r["value"]:
            return None
        r["value"] = values[i]
        return ("conf", r["here"], values[i])

    def _sc_key(self, code: int):
        c = self.sc
        if not c:
            return None
        n = len(c["rows"]) + 2                  # Change for, the rows, Reset to default
        c["note"] = ""
        if code in (pad.UP, pad.DOWN):
            self._walk(c, code, n)
            return None
        if code in (pad.LEFT, pad.RIGHT) and c["sel"] == 0:
            return ("sc_scope", "system" if c.get("scope", "game") == "game" else "game")
        if code == pad.A and c["sel"] == n - 1:
            return ("sc_reset",)
        if code == pad.A and c["sel"] > 0:
            c["capture"] = c["rows"][c["sel"] - 1]["key"]
        return None

    def _sc_capture(self, code: int, held: bool):
        """A shortcut row waits: MENU held + a button = its new button (Change slot: a pair); B alone gives up; never MENU itself."""
        c = self.sc
        if not held:
            if code == pad.B:
                c["capture"], c["note"] = None, ""
            return None
        name = ES_NAME.get(code)
        if name and xy_keys.turned() and not xy_keys.knulli_turned() and not c.get("ds"):
            name = xy_keys.name(name)           # (Knulli's entry put right: x is the key printed X)
        if name is None:
            return None
        row = c["capture"]
        if row == "slot":
            pair = PAIR_OF.get(name)
            if pair is None:
                c["note"] = "sc_pair"
                return None
            c["capture"] = None
            return ("sc_assign", row, pair)
        c["capture"] = None
        return ("sc_assign", row, name)

    def set_help(self) -> str:
        """The help line's key on Settings / Shortcuts (SET_HELP, or "row_<key>": that row's own help)."""
        if self.tab == geom.TAB_SET and self.sets:
            sel = self.sets.get("sel", 0)
            return "scope" if sel == 0 else "row_" + self.sets["rows"][sel - 1]["key"]
        if self.tab == geom.TAB_SC and self.sc:
            c = self.sc
            if c.get("note"):
                return c["note"]
            if c.get("capture"):
                return "sc_wait"
            sel = c.get("sel", 0)
            return "sc_scope" if sel == 0 else "sc_reset" if sel == len(c["rows"]) + 1 else "sc_row"
        return ""

    def set_view(self) -> dict | None:
        s = self.sets
        if not s:
            return None
        from ..emu_rows import scope_words, words_of
        rows = [{"key": "scope", "label": "Change for", "words": scope_words(s.get("scope", "game"), s.get("short", "")),
                 "dot": False}]
        for r in s["rows"]:
            rows.append({"key": r["key"], "label": r["label"],
                         "words": words_of(r["options"], r["value"]) if r["value"] else r["inherit"], "dot": bool(r["value"])})
        h = self.set_help()
        return {"rows": rows, "sel": s.get("sel", 0), "top": s.get("top", 0), "help": h, "help_words": self.help_words(h)}

    def sc_view(self) -> dict | None:
        c = self.sc
        if not c:
            return None
        from ..emu_rows import scope_words
        rows = [{"key": "scope", "label": "Change for", "words": scope_words(c.get("scope", "game"), c.get("short", ""))}]
        rows += [{"key": r["key"], "label": r["label"], "btns": [(xy_keys.name if c.get("ds") else xy_keys.knulli)(b) for b in r["btns"]],
                  "changed": bool(r.get("changed")),
                  "wait": c.get("capture") == r["key"]} for r in c["rows"]]
        rows.append({"key": "reset", "label": "Reset to default", "words": "All shortcuts"})
        h = self.set_help()
        return {"rows": rows, "sel": c.get("sel", 0), "top": c.get("top", 0), "help": h, "help_words": self.help_words(h)}

    def help_words(self, key: str) -> str:
        if key.startswith("row_") and self.sets:
            return row_help(next((r["help"] for r in self.sets["rows"] if r["key"] == key[4:]), ""))
        return SET_HELP.get(key, "")

    def ctl_extras(self) -> list:
        """The rows on the page under the drawing (G3 / G4): the hold modes, a port's on / off rows, then the pointer's speed."""
        out = ["hold:" + r[0] for r in self.ctl.get("hold_rows") or []]
        out += ["tog:" + r[0] for r in self.ctl.get("toggle_rows") or []]
        if self.ctl.get("speed") is not None:
            out.append("speed")
        return out

    def ctl_first(self) -> str:
        """Where the Controls tab's cursor starts: a port's own on / off rows when it has them (owner: fewest presses), else A."""
        rows = [] if self.ctl.get("own") else self.ctl.get("toggle_rows") or []
        return "tog:" + rows[0][0] if rows else "A"

    def _ctl_key(self, code: int):
        """The Controls tab: returns ("ctl", the tab's data) after a change, else None."""
        if self.ctl.get("own"):
            return None
        c = self.csel
        extras = self.ctl_extras()
        if code in (pad.UP, pad.DOWN):
            down = code == pad.DOWN
            if c == "scope":
                self.csel = "L1" if down else "reset"
            elif c == "reset":
                self.csel = "scope" if down else (extras[-1] if extras else "START")
            elif c in extras:
                i = extras.index(c) + (1 if down else -1)
                self.csel = extras[i] if 0 <= i < len(extras) else ("reset" if down else "START")
            else:
                col = _LEFT_COL if c in _LEFT_COL else [xy_keys.name(b) for b in _RIGHT_COL]
                i = col.index(c) + (1 if down else -1)
                self.csel = col[i] if 0 <= i < len(col) else ((extras[0] if extras else "reset") if down else "scope")
            return None
        if c.startswith("tog:") and code in (pad.A, pad.LEFT, pad.RIGHT):      # one press: on / off
            toggles = dict(self.ctl.get("toggles") or {})
            toggles[c[4:]] = not toggles.get(c[4:])
            self.ctl["toggles"] = toggles
            return ("ctl", self.ctl)
        if code in (pad.LEFT, pad.RIGHT):
            if c == "speed":
                lo, hi, step = (list(self.ctl.get("speed_range") or [1, 15, 1]) + [1])[:3]
                new = max(lo, min(hi, int(self.ctl["speed"]) + (step if code == pad.RIGHT else -step)))
                if new == self.ctl["speed"]:
                    return None
                self.ctl["speed"] = new
                return ("ctl", self.ctl)
            if c == "scope":
                new = "system" if self.ctl.get("scope", "game") == "game" else "game"
                if not self.ctl.get("system"):
                    return None
                self.ctl["scope"] = new
                return ("ctl", self.ctl)
            if c in _ACROSS:
                self.csel = _ACROSS[c]
            return None
        if code == pad.A:
            if c == "reset":
                from .controls import default_holds
                was = (dict(self.ctl.get("map") or {}), self.ctl.get("holds"), self.ctl.get("toggles"), self.ctl.get("speed"))
                self.ctl["map"] = {}
                if isinstance(self.ctl.get("holds"), dict):
                    self.ctl["holds"] = default_holds(self.ctl)
                if isinstance(self.ctl.get("toggles"), dict):
                    self.ctl["toggles"] = dict.fromkeys(self.ctl["toggles"], False)
                if self.ctl.get("speed") is not None:
                    self.ctl["speed"] = self.ctl.get("speed_default", self.ctl["speed"])
                if (self.ctl["map"], self.ctl.get("holds"), self.ctl.get("toggles"), self.ctl.get("speed")) == was:
                    return None
                if self.ctl["map"] != was[0]:
                    self._ctl_pending()
                return ("ctl", self.ctl)
            if c in ("scope", "speed"):
                return None
            self.capture = True
            return ("capture", c)
        return None

    def ctl_cancel(self) -> bool:
        """MENU while the Controls tab waits for a button: nothing changes (owner 12-19: B and the D-pad are real choices there,
        so they can't cancel; MENU is never remapped). True when a wait was cancelled (drawn again)."""
        if self.tab == geom.TAB_CTL and self.capture:
            self.capture = False
            return True
        return False

    def _ctl_capture(self, code: int):
        """A button pressed after A: the chosen button now acts as it (itself = back to normal). Anything else: nothing yet."""
        name = CODE_NAMES.get(code)
        if name is None:
            return None
        if self.csel.startswith("hold:"):
            from .controls import choices
            holds, row = dict(self.ctl.get("holds") or {}), self.csel[5:]
            allowed = choices(row, self.ctl)
            if name not in allowed:
                return None
            self.capture = False
            if name == holds.get(row) and "NONE" in allowed:
                holds[row] = "NONE"             # its button again: no button (Galaxy's Collect star bits)
                self.ctl["holds"] = holds
                return ("ctl", self.ctl)
            other = next((k for k, v in holds.items() if v == name and k != row), None)
            if other is not None:               # held by another row: the two swap (Galaxy thread's rule)
                give = holds.get(row)
                if give not in choices(other, self.ctl):          # (None for a row that must hold something: its first free button)
                    used = {v for k, v in holds.items() if k != other} | {name}
                    give = next((b for b in choices(other, self.ctl) if b not in used), give)
                holds[other] = give
            holds[row] = name
            self.ctl["holds"] = holds
            return ("ctl", self.ctl)
        self.capture = False
        m = dict(self.ctl.get("map") or {})
        if name == self.csel:
            m.pop(self.csel, None)
        else:
            m[self.csel] = name
        self.ctl["map"] = m
        self._ctl_pending()
        return ("ctl", self.ctl)

    def _ctl_pending(self) -> None:
        """A changed button with no layer under this game (watcher: "live"): the tab says it comes at the next start."""
        if not self.ctl.get("live", True):
            self.ctl["pending"] = True

    def ctl_help(self) -> str:
        """The Controls tab's line under the drawing (a key of CTL_HELP, or "press_<button>" / "none_<button>")."""
        if self.ctl.get("own"):
            return "own"
        c = self.csel
        if c.startswith("hold:"):
            from .controls import choices
            if self.ctl.get("hold_info"):               # a port's own rows bring their own lines (kit.draw_port_pieces)
                return ("ask_" if self.capture else "row_") + c[5:]
            if not self.capture:
                return "hold"
            return "press_hold_none" if "NONE" in choices(c[5:]) else "press_hold"
        if c.startswith("tog:"):
            return "tog_" + c[4:]
        if c == "speed":
            return "speed_live" if self.ctl.get("speed_kind") == "galaxy" else "speed_port"
        if self.capture:
            return f"press_{c}"
        if c in ("scope", "reset"):
            return c
        if self.ctl.get("pending"):
            return "next_start"
        gone = missing(self.ctl.get("map") or {})
        return f"none_{gone[0]}" if gone else "pick"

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

    def _ctl_shown(self) -> dict:
        """The Controls tab's parts that name buttons, as printed on this pad (xy_keys.py)."""
        n = xy_keys.name
        head, _, last = self.ctl_help().rpartition("_")
        return {"map": {n(k): n(v) for k, v in (self.ctl.get("map") or {}).items()}, "sel": n(self.csel),
                "help": f"{head}_{n(last)}" if head in ("press", "none") else self.ctl_help(),
                "holds": {k: n(v) for k, v in (self.ctl.get("holds") or {}).items()}}

    def show_closing(self) -> bool:
        """Quit was chosen: its row says so at once (MENU + START can choose it from any tab). False: this menu has no such row."""
        i = next((i for i, r in enumerate(self.rows) if r.key == "quit"), None)
        if i is None:
            return False
        self.tab, self.sel, self.closing, self.rows[i].right = geom.TAB_MENU, i, True, CLOSING
        return True

    def view(self) -> dict:
        """What the drawing needs, as plain data (sent to draw.py)."""
        return {"sel": self.sel, "armed": self.armed, "tab": self.tab, "asel": self.asel, "tabs": list(self.tabs),
                "set": self.set_view() if self.tab == geom.TAB_SET else None,
                "sc": self.sc_view() if self.tab == geom.TAB_SC else None,
                "closing": self.closing,
                "ctl": {"own": bool(self.ctl.get("own")), **self._ctl_shown(),
                        "scope": self.ctl.get("scope", "game"), "capture": self.capture, "extras": self.ctl_extras(),
                        "page": "extra" if self.csel in self.ctl_extras() or (self.csel == "reset" and self.ctl_extras())
                        else "main",
                        "hold_rows": list(self.ctl.get("hold_rows") or []),
                        "toggles": dict(self.ctl.get("toggles") or {}), "toggle_rows": list(self.ctl.get("toggle_rows") or []),
                        "speed": self.ctl.get("speed"), "speed_default": self.ctl.get("speed_default"),
                        "speed_kind": self.ctl.get("speed_kind", "gptk"), "hold_game": self.ctl.get("hold_game"),
                        "hold_info": dict(self.ctl.get("hold_info") or {}), "hold_x": self.ctl.get("hold_x")},
                "rows": [{"key": r.key, "label": r.label, "kind": r.kind, "value": r.value, "right": r.right, "help": r.help,
                          **({"help_key": r.help_key} if r.help_key else {}),
                          "off": r.off, "words": (f"< {words_of(r)} >" if i == self.sel and r.kind == "choice" else words_of(r))}
                         for i, r in enumerate(self.rows)]}

    def value_of(self, key: str):
        return next((r.value for r in self.rows if r.key == key), None)
