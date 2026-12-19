"""RetroArch's MENU + button shortcuts (save / load state, rewind, ...), seen and changed in CartShelf (owner 2026-12-18: "I don't want
anyone to ever have to open EmulationStation for anything"; his pick A: a Shortcuts tab on This game and in the in-game menu).

Knulli makes the shortcuts itself at every RetroArch launch (configgen libretroControllers.writeControllersConfig): each action has a
default button (`DEFAULTS`, ES's input names) and the option `hotkey_<default button>=<new button>` moves it. The option is read like
every other Knulli option, game over system over global, so CartShelf writes:
    global.hotkey_left=l2                  every game
    snes.hotkey_left=l2                    every game of one system
    snes["Game (USA).zip"].hotkey_left=l2  one game
into knulli.conf (device.BatoceraConf). The same lines are what EmulationStation's own hotkey page writes, so both agree. When a new
button already did another action, Knulli drops that action from it (its "conflict" rule): here the two swap instead, so no
action is ever lost by accident. Only RetroArch games: standalone emulators (DS, PSP, N64 standalone) have their own shortcuts.
"""
from __future__ import annotations

# action -> its default button, as Knulli has them (default_specials). Up / Down move together as "Change slot".
DEFAULTS = {
    "save_state": "y", "load_state": "x", "state_slot_increase": "up", "state_slot_decrease": "down",
    "rewind": "left", "hold_fast_forward": "right", "menu_toggle": "b", "exit_emulator": "start", "reset": "a",
    "screenshot": "pageup", "ai_service": "pagedown", "shader_prev": "l2", "shader_next": "r2",
}
# the rows (owner's mock-up A3): (row key, words, actions it moves)
ROWS = (
    ("save", "Save state", ("save_state",)),
    ("load", "Load state", ("load_state",)),
    ("slot", "Change slot", ("state_slot_increase", "state_slot_decrease")),
    ("rewind", "Rewind", ("rewind",)),
    ("ff", "Fast forward", ("hold_fast_forward",)),
    ("menu", "RetroArch menu", ("menu_toggle",)),
    ("quit", "Quit game", ("exit_emulator",)),
)
SHOWN = tuple(a for _, _, acts in ROWS for a in acts)
# ES's input names -> what the SP's buttons say
BUTTONS = {"a": "A", "b": "B", "x": "X", "y": "Y", "pageup": "L1", "pagedown": "R1", "l2": "L2", "r2": "R2",
           "start": "START", "select": "SELECT", "up": "Up", "down": "Down", "left": "Left", "right": "Right"}
SINGLE = ("a", "b", "x", "y", "pageup", "pagedown", "l2", "r2", "start", "select", "left", "right", "up", "down")
# Change slot moves as a pair (increase, decrease)
PAIRS = (("up", "down"), ("pageup", "pagedown"), ("r2", "l2"), ("right", "left"))
UNSET = ("", "auto", "default")
SCOPES = ("game", "system", "all")


def prefix(scope: str, game=None, system: str = "") -> str:
    """The knulli.conf key's start for a scope: `global.`, `snes.` or `snes["file.zip"].`."""
    if scope == "all":
        return "global."
    sid = system or (game.system.id if game is not None else "")
    if scope == "system":
        return f"{sid}."
    return f'{sid}["{game.path.name}"].'


def _chain(scope: str, game=None, system: str = "") -> list:
    """The scopes that count for `scope`, strongest first (Knulli: game over system over global)."""
    order = list(SCOPES)
    return order[order.index(scope):]


def option(btn: str) -> str:
    """The knulli.conf option that moves the action on default button `btn`: L1 / R1 are pageup / pagedown inside configgen but
    their options are hotkey_l1 / hotkey_r1 (libretroControllers.py); the VALUES stay pageup / pagedown (es_features choices)."""
    return {"pageup": "hotkey_l1", "pagedown": "hotkey_r1"}.get(btn, f"hotkey_{btn}")


def _moves(conf, prefixes: list) -> dict:
    """{default button: new button} as Knulli would read them, the first prefix that sets one winning."""
    out = {}
    for btn in set(DEFAULTS.values()):
        for p in prefixes:
            v = (conf.get(f"{p}{option(btn)}", "") or "").strip().lower()
            if v not in UNSET:
                out[btn] = v
                break
    return out


def resolve(moves: dict) -> dict:
    """{action: button or None} after Knulli's own rules (libretroControllers.writeControllersConfig, 2026): each moved action takes
    its new button, an action that was on that button loses it, and the default button is freed when it still held this action."""
    specials = {btn: act for act, btn in DEFAULTS.items()}
    for btn, act in ((DEFAULTS[a], a) for a in DEFAULTS):
        new = moves.get(btn)
        if not new:
            continue
        for k, v in list(specials.items()):
            if k == new and v != act:
                del specials[k]
        specials[new] = act
        if btn != new and specials.get(btn) == act:
            del specials[btn]
    out = {a: None for a in DEFAULTS}
    for btn, act in specials.items():
        out[act] = btn
    return out


def effective(conf, scope: str = "game", game=None, system: str = "") -> dict:
    """{action: button or None} for a game (scope "game"), a system or every game, as Knulli will set RetroArch up."""
    prefixes = [prefix(s, game, system) for s in _chain(scope)]
    return resolve(_moves(conf, prefixes))


def inherited(conf, scope: str, game=None, system: str = "") -> dict:
    """What `scope` gets from the scopes above it (nothing set at `scope` itself)."""
    above = _chain(scope)[1:]
    return resolve(_moves(conf, [prefix(s, game, system) for s in above]))


def row_buttons(buttons: dict, row: str) -> tuple:
    """The button(s) a row shows: one, or Change slot's pair; None where the action has no button."""
    acts = next(a for k, _, a in ROWS if k == row)
    return tuple(buttons.get(a) for a in acts)


def changed(buttons: dict, row: str) -> bool:
    """The orange ring: the row's button(s) differ from Knulli's defaults."""
    acts = next(a for k, _, a in ROWS if k == row)
    return any(buttons.get(a) != DEFAULTS[a] for a in acts)


def words(buttons: dict, row: str) -> str:
    got = row_buttons(buttons, row)
    if any(b is None for b in got):
        return "None"
    return " / ".join(BUTTONS.get(b, b) for b in got)


def _write(conf, scope, game, system, want: dict) -> None:
    """Make `scope`'s lines give `want` ({action: button}): a line only where the scopes above would give something else."""
    p = prefix(scope, game, system)
    base = inherited(conf, scope, game, system)
    for act, dflt in DEFAULTS.items():
        new = want.get(act, base.get(act))
        if new == base.get(act) or new is None or act not in SHOWN:     # (actions without a row are never moved here)
            conf.set(f"{p}{option(dflt)}", "")
        else:
            conf.set(f"{p}{option(dflt)}", new)
    _keep_start(conf, scope, game, system)


def _keep_start(conf, scope, game, system) -> None:
    """Something must stay on START: Knulli's configgen stops with KeyError 'start' (the game never starts) when no action is on
    it (SP 4, 2026-12-18: Quit moved to R2). Then the AI service (R1, unused on the SP) goes there: hotkey_r1=start."""
    p = prefix(scope, game, system)
    if (conf.get(f"{p}{option('pagedown')}", "") or "").strip().lower() == "start":
        conf.set(f"{p}{option('pagedown')}", "")
    if "start" not in effective(conf, scope, game, system).values():
        conf.set(f"{p}{option('pagedown')}", "start")


def assign(conf, row: str, new, scope: str = "game", game=None, system: str = "") -> dict:
    """Give `row` a new button (Change slot: a pair). An action already on it takes this row's old button (a swap). Returns the
    new {action: button}."""
    now = effective(conf, scope, game, system)
    acts = next(a for k, _, a in ROWS if k == row)
    news = tuple(new) if isinstance(new, (tuple, list)) else (new,)
    olds = tuple(now.get(a) for a in acts)
    want = dict(now)
    for act, old, nb in zip(acts, olds, news):
        for other, ob in now.items():
            if ob == nb and other not in acts and other in SHOWN:
                want[other] = old             # the swap: the other row's action moves to this row's old button
                # (an action without a row here - reset, screenshot, shaders - loses the button, as Knulli does it)
        want[act] = nb
    _write(conf, scope, game, system, want)
    return effective(conf, scope, game, system)


def taken_by_pair(buttons: dict, row: str, new: str):
    """A single row can't take Up / Down while Change slot holds them as a pair: the row's words for the help line, else None."""
    if row == "slot":
        return None
    pair = row_buttons(buttons, "slot")
    return "Change slot" if new in pair else None


def reset(conf, scope: str = "game", game=None, system: str = "") -> None:
    """Every shortcut back to what the scopes above give (at "all": Knulli's defaults)."""
    p = prefix(scope, game, system)
    for btn in set(DEFAULTS.values()):
        conf.set(f"{p}{option(btn)}", "")
    _keep_start(conf, scope, game, system)


def scope_words(scope: str, game=None, system_name: str = "") -> str:
    return {"game": "This game", "system": f"Every {system_name} game" if system_name else "This system",
            "all": "Every game"}[scope]
