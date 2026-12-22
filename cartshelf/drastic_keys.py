"""DS (advanced_drastic) MENU + button shortcuts, read and moved in DraStic's own drastic.cfg (owner 2026-12-18: shortcuts for the
emulators outside RetroArch too; always MENU + one button, MENU itself never changes).

drastic.cfg's `controls_b[CONTROL_INDEX_HOT_<x>] = <code>` lines are DraStic's MENU-combos (CONTROL_INDEX_HOT = 1035 is MENU on the
SP; SP 4's file, 2026-12-18). Knulli's advanced_drastic generator only rewrites frame skip / 3D lines (configureSettings), never these.
DraStic writes the whole file back when it exits, so a change made while it runs would be lost: CartShelf keeps it in
<data_dir>/drastic_keys.json and `apply()` writes it once DraStic is gone (after the game, and at CartShelf's start).
One file for every DS game: these shortcuts are system-level only.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

CFG = Path("/userdata/system/configs/advanced_drastic/config/drastic.cfg")
PENDING = "drastic_keys.json"
UNSET = 65535
# SP buttons -> DraStic's codes in controls_b (SP 4's file: A 1027 ... MENU 1035, L2 1037, R2 1038)
CODES = {"a": 1027, "b": 1028, "y": 1029, "x": 1030, "pageup": 1031, "pagedown": 1032, "select": 1033, "start": 1034,
         "l2": 1037, "r2": 1038, "up": 1089, "right": 1090, "down": 1092, "left": 1096}
BUTTON_OF = {v: k for k, v in CODES.items()}
HOT = "CONTROL_INDEX_HOT"
# rows: (key, words, DraStic's control names; the first is the one shown)
ROWS = (
    ("save", "Save state", ("CONTROL_INDEX_HOT_SAVE_STATE",)),
    ("load", "Load state", ("CONTROL_INDEX_HOT_LOAD_STATE",)),
    ("ff", "Fast forward", ("CONTROL_INDEX_HOT_TOGGLE_FAST_FORWARD",)),
    ("layout_next", "Next layout", ("CONTROL_INDEX_CHANGE_LAYOUT_INC",)),
    ("layout_prev", "Previous layout", ("CONTROL_INDEX_CHANGE_LAYOUT_DEC",)),
    ("cursor", "Touch cursor on D-pad", ("CONTROL_INDEX_HOT_TOGGLE_DPAD_MOUSE",)),
    ("pixels", "Sharp / smooth pixels", ("CONTROL_INDEX_HOT_TOGGLE_BLUR_PIXEL",)),
    ("menu", "DraStic menu", ("CONTROL_INDEX_HOT_ENTER_MENU",)),
    ("quit", "Quit game", ("CONTROL_INDEX_HOT_QUIT",)),
)
NAMES = tuple(n for _, _, names in ROWS for n in names)
# every MENU-combo in the file (the shown rows plus the ones we don't show), so a move never lands on a taken button silently
ALL_HOT = NAMES + ("CONTROL_INDEX_HOT_CHANGE_THEME", "CONTROL_INDEX_HOT_CUSTOM_SETTING")
_LINE = re.compile(r"^\s*controls_b\[(CONTROL_INDEX_[A-Z0-9_]+)\]\s*=\s*(\d+)\s*$")


def read(path=None) -> dict:
    """{control name: code} of drastic.cfg's controls_b lines ({} when there's no file)."""
    path = Path(path or CFG)
    out = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            out[m.group(1)] = int(m.group(2))
    return out


def buttons(controls: dict) -> dict:
    """{row key: SP button name or None} from read()'s dict."""
    out = {}
    for key, _, names in ROWS:
        code = controls.get(names[0], UNSET)
        out[key] = BUTTON_OF.get(code)
    return out


def usable(controls: dict) -> bool:
    """MENU really is DraStic's hot key in this file (else these rows would lie)."""
    return controls.get(HOT) == 1035


def owner_of(controls: dict, btn: str, but: str = "") -> str:
    """The row (or other MENU-combo) already on MENU + `btn`, '' when free."""
    code = CODES[btn]
    for key, _, names in ROWS:
        if key != but and controls.get(names[0]) == code:
            return key
    for name in ALL_HOT:
        if name not in NAMES and controls.get(name) == code:
            return name
    return ""


def move(controls: dict, row: str, btn: str | None) -> dict:
    """A copy with `row` on MENU + `btn` (None = off). A row already there swaps to `row`'s old button, so nothing is lost."""
    out = dict(controls)
    names = next(n for k, _, n in ROWS if k == row)
    old = controls.get(names[0], UNSET)
    new = CODES[btn] if btn else UNSET
    if btn:
        other = owner_of(controls, btn, but=row)
        if other:
            onames = next((n for k, _, n in ROWS if k == other), (other,))
            for n in onames:
                out[n] = old
    for n in names:
        out[n] = new
    return out


def write(controls: dict, path=None) -> bool:
    """Put `controls` into drastic.cfg, changing only controls_b lines whose value differs (every other line kept byte for byte);
    written to a temp file and renamed."""
    path = Path(path or CFG)
    path = Path(path)
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    except OSError:
        return False
    out = []
    for line in lines:
        m = _LINE.match(line)
        if m and m.group(1) in controls and int(m.group(2)) != controls[m.group(1)]:
            end = "\r\n" if line.endswith("\r\n") else "\n"
            line = f"controls_b[{m.group(1)}] = {controls[m.group(1)]}{end}"
        out.append(line)
    tmp = path.with_suffix(".cfg.cartshelf-tmp")
    try:
        tmp.write_text("".join(out), encoding="utf-8")
        from . import safe_fs
        safe_fs.replace(tmp, path)
    except OSError:
        return False
    return True


# -- changes wait for DraStic to close ---------------------------------------------------------------------------------------------

def pending(data_dir) -> dict:
    try:
        return json.loads((Path(data_dir) / PENDING).read_text())
    except (OSError, ValueError):
        return {}


def current(data_dir, path=None) -> dict:
    """What the rows will be at DraStic's next start: the file plus the changes still waiting."""
    path = Path(path or CFG)
    return {**read(path), **{k: int(v) for k, v in pending(data_dir).items()}}


def queue(data_dir, controls: dict, path=None) -> None:
    """Keep the lines that differ from the file, for apply()."""
    path = Path(path or CFG)
    have = read(path)
    diff = {k: v for k, v in controls.items() if have.get(k) != v}
    p = Path(data_dir) / PENDING
    if diff:
        p.write_text(json.dumps(diff, indent=1))
    else:
        try:
            p.unlink()
        except OSError:
            pass


def drastic_running() -> bool:
    """A process named drastic is up (/proc, by name only)."""
    try:
        pids = [d for d in os.listdir("/proc") if d.isdigit()]
    except OSError:
        return False
    for pid in pids:
        try:
            if "drastic" in Path(f"/proc/{pid}/comm").read_text().strip().lower():
                return True
        except OSError:
            continue
    return False


def apply(data_dir, path=None, running=None) -> bool:
    """Write the waiting changes if DraStic isn't running; True when nothing is left waiting."""
    path = Path(path or CFG)
    want = pending(data_dir)
    if not want:
        return True
    if (running or drastic_running)():
        return False
    if write({k: int(v) for k, v in want.items()}, path):
        queue(data_dir, read(path), path)
        return True
    return False


# the SP's own file's buttons (Knulli's devices/rg34xx-sp copy, SP 4 2026-12-18): the orange ring and Reset go by these
DEFAULTS = {"save": "y", "load": "x", "ff": "right", "layout_next": "up", "layout_prev": "down", "cursor": None, "pixels": "a",
            "menu": "b", "quit": "start"}


def changed(btns: dict, row: str) -> bool:
    return btns.get(row) != DEFAULTS.get(row)


def reset(controls: dict) -> dict:
    """Every row back on its default button (rows only: the file's other lines stay)."""
    out = dict(controls)
    for key, _, names in ROWS:
        code = CODES[DEFAULTS[key]] if DEFAULTS[key] else UNSET
        for n in names:
            out[n] = code
    return out


# -- what CartShelf calls (the This game panel and the in-game menu) ---------------------------------------------------------------

def is_drastic(emulator: str) -> bool:
    return emulator == "advanced_drastic"


def now(data_dir) -> dict:
    """{row: button or None} as DraStic will have them at its next start."""
    return buttons(current(data_dir))


def set_row(data_dir, row: str, btn: str | None) -> str:
    """Move `row` to MENU + `btn`; '' when done, else the words of the shown row already there (owner: never two on one combo)."""
    c = current(data_dir)
    other = owner_of(c, btn, but=row) if btn else ""
    if other in {k for k, _, _ in ROWS}:
        return next(w for k, w, _ in ROWS if k == other)
    queue(data_dir, move(c, row, btn))
    apply(data_dir)
    return ""


def reset_all(data_dir) -> None:
    queue(data_dir, reset(current(data_dir)))
    apply(data_dir)
