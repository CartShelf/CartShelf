"""Private mode (owner 2026-12-19): settings meant only for the owner's handhelds, his friends' and the gift handhelds ride in the
public build, hidden behind one flag ("They're pretty harmless": readable in the code is fine; the ports they serve stay private).

On = a port-store key is saved here AND the store accepted it (port_store.accepted): only those handhelds have a key. A refused
or removed key turns it off again. Nothing is shown or said about it anywhere when it is off.

What it turns on (add each new private-only piece here, and gate it with `enabled`):
  - PRIVATE_HOLDS: in-game Controls tab hold rows of private ports (ingame/controls.for_game).
  - the in-game Bugs tab, which also needs config.json "dev_bug_reports": true (the owner's test handhelds only, never gifts).
Plain Python, no pygame; never called per frame (read when a page opens or a game starts).
"""
from __future__ import annotations

PRIVATE_HOLDS = frozenset({"pikmin"})


def enabled(data_dir) -> bool:
    if not data_dir:
        return False
    try:
        from . import port_store
        return bool(port_store.accepted(data_dir))
    except Exception:          # (never let a broken store folder take a page down: private mode just stays off)
        return False


def hold_rows_allowed(game, data_dir) -> bool:
    """A port's hold rows may show: public ones always, private ones only in private mode."""
    return bool(game) and (game not in PRIVATE_HOLDS or enabled(data_dir))
