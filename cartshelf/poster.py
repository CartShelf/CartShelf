"""Posters in the Desk Editor (owner, 2026-11-25: "instead of posters as screensavers I want posters to be added to the desk
editor", then "you should be able to add posters with chosen game art (or auto rotating), or stickers").

A poster is a placement in desk.py like a sticker; its name says what it shows:
    "poster:<game key>"    that game's own art (the picture it has on disk: never AI, never ours)
    "poster:*<n>"          Rotating: it changes on its own through the user's art, one picture every ROTATE seconds with a
                           FADE-second crossfade (no flashing); several rotating posters each show other pictures.
Taped on a wall, pinned on a desk, flat: no shadow (owner). No drawing here (poster_look.py); the art comes from `Source`, made
from the library (app._library_extras). Rotating posters follow motion.now(): while a game runs or CartShelf is in the
background nothing is drawn, so they cost nothing then. PC and phone (landscape) only: not on the handheld, not on an upright
phone's own places.
"""
from __future__ import annotations

import random

PREFIX = "poster:"
ROTATING = PREFIX + "*"
MAX = 4                 # posters on the desk at most (each is a picture kept ready)
ROTATE = 40.0           # s: a rotating poster shows each picture this long
FADE = 2.0              # s: its crossfade
ART_EXTS = (".png", ".jpg", ".jpeg")


def is_poster(name: str) -> bool:
    return isinstance(name, str) and name.startswith(PREFIX)


def is_rotating(name: str) -> bool:
    return isinstance(name, str) and name.startswith(ROTATING)


def game_key(name: str) -> str | None:
    """The game a chosen poster shows; None for a rotating one."""
    return None if not is_poster(name) or is_rotating(name) else name[len(PREFIX):]


def for_game(key: str) -> str:
    return PREFIX + key


def new_rotating(names) -> str:
    """A rotating poster's name: the first number not used yet (each poster is once, like the stickers)."""
    used = set(names)
    n = 1
    while f"{ROTATING}{n}" in used:
        n += 1
    return f"{ROTATING}{n}"


class Source:
    """The user's own pictures, from the library: per game its art (the picture its cart label uses, else its first
    choice), and one shuffled order for the rotating posters."""

    def __init__(self, games=(), seed: int = 7):
        self.art: dict = {}           # game key -> path
        self.titles: dict = {}        # game key -> title
        self.order: list = []         # game keys with art, by title (the picker's order)
        for g in games:
            path = _picture(g)
            key = getattr(g, "key", None)
            if path is None or key is None or key in self.art:
                continue
            self.art[key] = path
            self.titles[key] = getattr(g, "title", "") or ""
        self.order = sorted(self.art, key=lambda k: (self.titles[k].lower(), k))
        self.shuffled = self.order[:]
        random.Random(seed).shuffle(self.shuffled)

    def __bool__(self):
        return bool(self.art)

    def path(self, name: str, t: float = 0.0):
        """(picture now, picture before or None, 0..1 how far the one now has faded in). None when there is nothing to show."""
        key = game_key(name)
        if key is not None:
            p = self.art.get(key)
            return None if p is None else (p, None, 1.0)
        if not self.shuffled or not is_rotating(name):
            return None
        try:
            n = int(name[len(ROTATING):] or 1)
        except ValueError:
            n = 1
        i = int(max(0.0, t) // ROTATE)
        spread = max(1, len(self.shuffled) // max(1, MAX))      # several rotating posters: far apart in the order
        at = lambda k: self.shuffled[(k + (n - 1) * spread) % len(self.shuffled)]
        now = self.art[at(i)]
        f = (max(0.0, t) - i * ROTATE) / FADE
        if f >= 1.0 or len(self.shuffled) == 1:
            return (now, None, 1.0)
        before = self.art[at(i - 1)]
        return (now, None if before == now else before, f)

    def fading(self, names, t: float) -> bool:
        """A rotating poster is crossfading now (the app draws at full speed until it's done)."""
        return any(is_rotating(n) for n in names) and len(self.shuffled) > 1 and (max(0.0, t) % ROTATE) < FADE


def _picture(game):
    """A game's own art on disk: its label picture, else its first choice (scraped / added by the user)."""
    pics = [getattr(game, "label", None)] + [p for _, p in (getattr(game, "choices", ()) or ())]
    for p in pics:
        if p is not None and str(p).lower().endswith(ART_EXTS):
            return p
    return None
