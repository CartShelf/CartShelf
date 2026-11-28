"""Key hints that follow the last input (owner, 2026-11-22: "Can the hints at the bottom change when
using keyboard or a controller?").

DEVICE[0] is "pad" (default; the RG SP), "keyboard", or on Android "remote" / "touch" (pad letters): inputs.Input.last_device (set by
Input.actions on every press), copied here once a frame by Renderer.draw. key() draws one key of a hint: a controller button = a rounded badge with the button's
letter (as before); a keyboard key = a square keycap with a darker bottom edge and the real key
(inputs.KEYMAP: Enter, Esc, V, Q / W, Space, Tab, ...).
"""
from __future__ import annotations

import pygame

from .scale import px as P

DEVICE = ["pad"]

# hint label -> the TV remote's key ("remote": the last press was the remote's OK, Android only, A12). Drawn as
# the controller's rounded badge with the remote's word; labels a remote has no key for keep the pad's letter.
REMOTE = {"A": "OK", "B": "Back", "START": "Hold OK", "D-pad": "D-pad"}

# hint label -> what the keyboard key is called (inputs.KEYMAP)
KEYBOARD = {"A": "Enter", "B": "Esc", "X": "C", "Y": "V", "L": "Q", "R": "W", "L / R": "Q / W",
            "L R": "Q W", "LR": "Q W", "L2": "1", "R2": "2", "SELECT": "Space", "START": "Tab",
            "MENU": "Shift", "D-pad": "Arrows", "<>": "< >"}


TV = [False]                # a TV's remote (android/tv.py): hints for keys it hasn't got aren't shown


def shown(items) -> list:
    """The hints of `items` [(label, words)] whose key the last input device has."""
    if not (TV[0] and DEVICE[0] == "remote"):
        return list(items)
    return [it for it in items if it[0] in REMOTE]


def keyboard() -> bool:
    return DEVICE[0] == "keyboard"


def name(label: str) -> str:
    """What to print on the key: the keyboard key's name when a keyboard was used last, the remote's when a remote."""
    if DEVICE[0] == "remote":
        return REMOTE.get(label, label)
    return KEYBOARD.get(label, label) if keyboard() else label


def key(c, x: int, mid: int, label: str, size: int, ink, fill, height: int, pad: int,
        min_w: int) -> int:
    """Draw one key (left edge x, centred on `mid`); returns its width. Sizes come from the caller in real
    pixels (project B: the caller scales them)."""
    from .art import text
    words = text(size, name(label), ink)
    w = max(min_w, words.get_width() + pad)
    top = mid - height // 2
    if keyboard():   # a square keycap with a darker bottom edge
        edge = tuple(max(0, int(v * 0.66)) for v in fill[:3])
        pygame.draw.rect(c, edge, (x, top + P(1), w, height + P(1)), border_radius=P(4))
        pygame.draw.rect(c, fill, (x, top, w, height), border_radius=P(4))
        c.blit(words, (x + (w - words.get_width()) // 2, mid - P(1) - words.get_height() // 2))
    else:            # a controller button: a rounded badge
        pygame.draw.rect(c, fill, (x, top, w, height), border_radius=height // 2)
        c.blit(words, (x + (w - words.get_width()) // 2, mid - words.get_height() // 2))
    return w
