"""Module state that tests tend to leave behind, put back between test modules by tools/dev/test_brief.py (manager, 2026-11-28).

Found when test_program_fit failed only after other modules: test_pc_programs' PC Apps left the PC's 1.5x drawing scale (scale.S / ART), and
every App's Renderer leaves its temporary <data>/carts in art._cart_dirs (177 modules). test_brief snapshots this state once, before the
first module, and puts it back before each next module (only what differs: set_cart_dirs clears the template caches). A plain
`python -m unittest` run is unchanged; tests that depend on this state still set it themselves (test_program_fit sets the handheld's scale).
"""
from __future__ import annotations


def snapshot() -> dict | None:
    """The state as it is now, or None when CartShelf can't be imported here (nothing is guarded then)."""
    try:
        from cartshelf import art, scale
    except Exception:  # noqa: BLE001 - a broken import is the tests' to report, not the guard's
        return None
    return {"S": scale.S, "ART": scale.ART, "cart_dirs": list(art._cart_dirs)}


def restore(snap: dict | None) -> list:
    """Put back what differs from `snap`; the names of what was put back."""
    if snap is None:
        return []
    from cartshelf import art, scale
    fixed = []
    if (scale.S, scale.ART) != (snap["S"], snap["ART"]):
        scale.set_scale(snap["S"], snap["ART"])
        fixed.append("scale")
    if list(art._cart_dirs) != snap["cart_dirs"]:
        art.set_cart_dirs(snap["cart_dirs"])
        fixed.append("cart_dirs")
    return fixed
