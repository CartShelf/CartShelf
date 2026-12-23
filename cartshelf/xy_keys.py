"""X and Y on a pad whose keys are the other way round from the RG SP's (the RG35XX SP: X = 306, Y = 307; its own key table, read
2026-12-23). CartShelf's stored button changes, DraStic's codes and Knulli's shortcut names all go by the key, with X = 307: they stay
as they are, so nothing saved changes what it does. Only what is shown, and the button someone presses for one, is turned round here.
No pygame, and nothing imported: the in-game menu's watcher loads it at the first opening."""
from __future__ import annotations

DEVICES = "/proc/bus/input/devices"
# Knulli's key names, the user's own file first (knulli_pads.FILES)
ES_FILES = ("/userdata/system/configs/emulationstation/es_input.cfg", "/usr/share/emulationstation/es_input.cfg")
PADS = ("Anbernic RG35XX-SP Controller",)
TURN = {"X": "Y", "Y": "X", "x": "y", "y": "x"}
_known: dict = {}


def _text(path) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def pad() -> str:
    """The name of this handheld's own pad, if it is one of PADS, else ""."""
    if "pad" not in _known:
        text = _text(DEVICES)
        _known["pad"] = next((n for n in PADS if f'N: Name="{n}"' in text), "")
    return _known["pad"]


def turned() -> bool:
    """X and Y are the other way round on this pad."""
    return bool(pad())


def knulli_turned() -> bool:
    """Knulli's names for the two are the wrong way round as well: its entry for this pad says x = the key printed Y. (Not when the entry
    was put right, by Knulli or in the user's own file.)"""
    if not pad():
        return False
    if "knulli" not in _known:
        entry = next((e for path in ES_FILES for e in _text(path).split("<inputConfig")[1:]
                      if f'deviceName="{pad()}"' in e.split(">")[0]), "")
        x = next((p.split("/>")[0] for p in entry.split("<input ")[1:] if 'name="x"' in p.split("/>")[0]), "")
        _known["knulli"] = 'id="6"' in x        # SDL button 6 = key 307, printed Y
    return _known["knulli"]


def name(button: str, on: bool | None = None) -> str:
    """The button printed on the pad for a stored one, and back (X, Y, x, y; any other as it is). `on`: turned() unless given."""
    return TURN.get(button, button) if (turned() if on is None else on) else button


def knulli(button: str) -> str:
    """The same for Knulli's names (es_input.cfg, the hotkey_ options)."""
    return name(button, knulli_turned())


def words(text: str) -> str:
    """A line that names RetroArch's own MENU + X / MENU + Y, as this pad has them."""
    if not knulli_turned():
        return text
    return text.replace("MENU + Y", "MENU + \0").replace("MENU + X", "MENU + Y").replace("\0", "X")
