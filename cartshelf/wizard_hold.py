"""Button setup: hold START 2 s to leave it with the pad (owner's pick, 2026-12-06, beta batch 2).

The random-press run found that on the handheld only a keyboard key left Button setup. Now:
- START held for HOLD_S leaves it: the old buttons are kept and nothing is saved (as the keyboard's cancel).
- A short press of START still maps as before. It is taken when it is let go, so a hold never maps first.
- "START" is the button the old map (or the new one, once START is set) gives START. On a first setup
  with no map at all, it is known once START has been set.
- A release that comes 2 s or more after its press (a slow frame, before App.update looked) is a hold too: never a mapping.
- While START is down, an optional step doesn't skip itself (a short press maps to the step it was pressed on).
- The card: on a handheld "Hold START to cancel." takes the place of the keyboard's line; on the PC that line stays
  and the hint goes under it. Shown only when there is a START to hold (can_cancel).
App.wizard_event / App.update call press / too_long / leave; ui.py's _wizard calls note / extra_line.
"""
HOLD_S = 2.0
HINT = "Hold START to cancel."


def _old(app, wz, event=None) -> dict:
    """The buttons in use before this setup: that pad's own set-up (PC), the recorded map, else the layout we bring."""
    inp = app.input
    if event is not None:
        return inp.own(event) or inp._map() or inp.known(event)
    pads = inp.pads if wz.guid is not None else None
    return (pads.buttons(wz.guid) if pads is not None else None) or inp._map() or (pads.known(wz.guid) if pads is not None else {})


def start_buttons(app, wz, event=None) -> set:
    """The signatures that are START: in the old map, and in the new one once START is set."""
    return ({s for s, a in (_old(app, wz, event) or {}).items() if a == "start"}
            | {s for s, a in wz.map.items() if a == "start"})


def can_cancel(app, wz) -> bool:
    """Is there a START to hold? (the hint shows only then)"""
    return bool(start_buttons(app, wz))


def _other_pad(app, wz, event) -> bool:
    """PC: a press from a controller this setup isn't for."""
    if app.pads is None or wz.guid is None:
        return False
    pad = app.input.ids.get(getattr(event, "instance_id", None))
    return pad is None or pad[0] != wz.guid


def press(app, wz, event, sig: str, pressed: bool, now: float) -> bool:
    """One raw (signature, pressed) of the setup: True = treat it as a press now (map it, as before).
    START's press waits for its release; let go before HOLD_S it is a press then (if it was in time)."""
    if app.wizard is not wz:
        return False                           # (left already, by an earlier pair of this event)
    held = wz.held
    if held is not None and sig == held[0]:
        if pressed:
            return False                       # (a repeat of the same button)
        wz.held = None
        if now - held[1] >= HOLD_S:            # its release came before the frame that checks (a slow frame):
            leave(app)                         # still a hold, never a mapping
            return False
        return held[1] >= wz.ignore_until     # a short press: maps now, as it would have at its press
    if pressed and not _other_pad(app, wz, event) and sig in start_buttons(app, wz, event):
        wz.held = (sig, now)
        return False
    return pressed


def too_long(wz, now: float) -> bool:
    """START has been held HOLD_S: leave the setup."""
    return wz.held is not None and now - wz.held[1] >= HOLD_S


def leave(app) -> None:
    """Out of the setup: nothing saved, the buttons in use stay (as the keyboard's cancel)."""
    app.wizard = None
    app.notify("Button setup cancelled")


def note(app, wz, optional: bool) -> str:
    """The card's line under "Press ...": on a handheld the hint takes the keyboard's place (owner, 2026-12-06)."""
    if optional:
        return "Not on your device? Wait and it is skipped."
    if app.build != "pc" and can_cancel(app, wz):
        return HINT
    return "Any key on a keyboard cancels setup."


def extra_line(app, wz, optional: bool) -> bool:
    """The hint as a line of its own under the bar: where the step's line says something else."""
    return can_cancel(app, wz) and (optional or app.build == "pc")
