"""Module state that tests tend to leave behind, put back between test modules by tools/dev/test_brief.py (manager, 2026-11-28).

Found when test_program_fit failed only after other modules: test_pc_programs' PC Apps left the PC's 1.5x drawing scale (scale.S / ART), and
every App's Renderer leaves its temporary <data>/carts in art._cart_dirs (177 modules). test_brief snapshots this state once, before the
first module, and puts it back before each next module (only what differs: set_cart_dirs clears the template caches). A plain
`python -m unittest` run is unchanged; tests that depend on this state still set it themselves (test_program_fit sets the handheld's scale).
Also (2026-11-28): the CARTSHELF_PROFILE environment variable and pointer.ACTIVE. tests/test_android_move_data left the profile at "android"
and the pointer on, so every App made after it was the phone's (no systems without an emulator app: 78 tests in seal_stamp, star_sticker,
pointer, theme ... failed).
Also (2026-11-30): safe_fs's memory of failed saves and unreadable files (TELL, _failing, SAYS, _lost, _blocked, _damaged). Tests that make a
save fail on purpose (test_lost_files, the Android emulator tests) left TELL set, and the next App's update() showed "Couldn't save that change"
in a later module (test_demo_games' toast checks failed only in full suites).
"""
from __future__ import annotations

import os

PROFILE = "CARTSHELF_PROFILE"


def snapshot() -> dict | None:
    """The state as it is now, or None when CartShelf can't be imported here (nothing is guarded then)."""
    try:
        from cartshelf import art, pointer, safe_fs, scale
    except Exception:  # noqa: BLE001 - a broken import is the tests' to report, not the guard's
        return None
    return {"S": scale.S, "ART": scale.ART, "cart_dirs": list(art._cart_dirs), "profile": os.environ.get(PROFILE),
            "pointer": bool(pointer.ACTIVE[0]), "saves": _saves(safe_fs)}


def _saves(safe_fs) -> tuple:
    return (bool(safe_fs.TELL[0]), frozenset(safe_fs._failing), tuple(safe_fs.SAYS), frozenset(safe_fs._lost),
            frozenset(safe_fs._blocked), frozenset(safe_fs._damaged))


def restore(snap: dict | None) -> list:
    """Put back what differs from `snap`; the names of what was put back."""
    if snap is None:
        return []
    from cartshelf import art, pointer, safe_fs, scale
    fixed = []
    if (scale.S, scale.ART) != (snap["S"], snap["ART"]):
        scale.set_scale(snap["S"], snap["ART"])
        fixed.append("scale")
    if list(art._cart_dirs) != snap["cart_dirs"]:
        art.set_cart_dirs(snap["cart_dirs"])
        fixed.append("cart_dirs")
    if os.environ.get(PROFILE) != snap["profile"]:
        if snap["profile"] is None:
            os.environ.pop(PROFILE, None)
        else:
            os.environ[PROFILE] = snap["profile"]
        fixed.append("profile")
    if bool(pointer.ACTIVE[0]) != snap["pointer"]:
        pointer.enable(snap["pointer"])
        fixed.append("pointer")
    if "saves" in snap and _saves(safe_fs) != snap["saves"]:
        tell, failing, says, lost, blocked, damaged = snap["saves"]
        safe_fs.TELL[0] = tell
        for now, then in ((safe_fs._failing, failing), (safe_fs._lost, lost), (safe_fs._blocked, blocked), (safe_fs._damaged, damaged)):
            now.clear()
            now.update(then)
        safe_fs.SAYS[:] = list(says)
        fixed.append("saves")
    return fixed
