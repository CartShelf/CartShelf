"""Carts in their console's colours (owner's #28, 2026-11-23): the known presets of console_colours.PALETTES on carts, and "Match my console" (off):
a cart follows the colour and finish the user chose for its console; a console as drawn = the cart as it is.

Whose console: the cart's SHAPE decides, as for the bottom bars. A game in its own shape: its own system (Game Gear's carts keep Game Gear's presets,
though they are drawn as the Master System's); a game in another shape (Ports, Steam, ...): the console that shape is of. Discs (but the UMD), the C64's
floppy, the Deck shells and PICO-8 have none. A game's own colour wins over its system's; stored where cart colours always were (theme.json).
"""
from __future__ import annotations

from . import console_colours as cc

MATCH = "console"                       # the colour value: follow the console
NONE = ("cd", "disc", "dvd", "gcdisc", "floppy", "port", "stream", "pico8")
PRESET = "preset:"                      # a preset's value on the menu pages (its colour and its finish together)


def console_of(system) -> str | None:
    """The console whose colours carts of this system (as it is shaped now) can have; None = none."""
    from . import shapes
    if system is None or system.media in NONE:
        return None
    if system.media == shapes.base_of(system).media:
        return system.id if not shapes.flexible(system.id) else shapes.shape_console(system.media)
    return shapes.shape_console(system.media)


def presets(system) -> tuple:
    sid = console_of(system)
    return cc.palette(sid) if sid else ()


def matched(theme, system):
    """((r, g, b), finish) of its console, or None = as drawn / none."""
    sid = console_of(system)
    return cc.chosen(theme, sid) if sid else None


def can_match(theme, system) -> bool:
    """Worth offering: the console can have a colour (a bar or a picture of its own)."""
    sid = console_of(system)
    return bool(sid) and (cc.drawn_body(sid) is not None or cc.has_console(sid))


def offered(theme, system) -> bool:
    return bool(presets(system)) or can_match(theme, system)


def items(theme, system) -> list:
    """The Cart Editor's second group: [(name, colour value, finish or None)]."""
    out = [("Auto", "original", None)]
    if can_match(theme, system):
        out.append(("Match my console", MATCH, None))
    return out + list(presets(system))


def preset_name(system, colour, finish) -> str | None:
    return next((n for n, c, f in presets(system) if c == str(colour).lower() and f == finish), None)


DEALT = "dealt"                         # cart_games[key]["dealt"] = {"colour", "finish"}: Shuffle's "Colours too"


def dealt(own: dict):
    """(colour, finish) Shuffle gave this game, or None. Its own colour wins over it, it wins over the shelf's."""
    d = own.get(DEALT)
    if not isinstance(d, dict) or cc.parse(d.get("colour")) is None:
        return None
    return d["colour"], d.get("finish") if d.get("finish") in (cc.SOLID, cc.CLEAR) else cc.SOLID


def deal(shaped: list, rng) -> dict:
    """{key: {"colour", "finish"}} for [(key, the console of its new shape)] in A-Z order: a known preset of that console in its own plastic,
    dealt from a shuffled bag per console, so every one comes up before any does again. No presets (SNES, discs, the Deck) = none."""
    bags, out = {}, {}
    for key, sid in shaped:
        pal = cc.palette(sid) if sid else ()
        if not pal:
            continue
        bag = bags.setdefault(sid, [])
        if not bag:
            bag += rng.sample(list(pal), len(pal))
        _, colour, finish = bag.pop()
        out[key] = {"colour": colour, "finish": finish}
    return out


def in_use(theme) -> bool:
    """Any cart follows its console: the carts are drawn again when a console's colour changes."""
    return any(isinstance(e, dict) and e.get("colour") == MATCH for table in (theme.cart_games, theme.cart_systems) for e in (table or {}).values())
