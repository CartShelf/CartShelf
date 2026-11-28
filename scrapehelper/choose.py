"""Which games the Choose page lists, and what it says about each (no window here: ui.py shows it).

Listed: games with no picture at all, and ROM hacks (their cover can only be a guess), on the shelves of the run, minus
the ones already picked or marked "Nothing for this one". "Show all games" lists every game of those shelves. Never
Ports, Steam, Epic, programs (their art comes another way) or a game whose art the user put there (it has art).
"""
from __future__ import annotations

from dataclasses import dataclass

from cartshelf.library import rom_stem, scan_system

from . import match, names
from .boxart import has_art
from .cards import systems_for
from .picks import Picks

SKIP = {"ports"}


@dataclass
class Row:
    game: object
    status: str            # "No art" | "ROM hack" | "Has art" | "Picked" | "Nothing"
    has_art: bool

    @property
    def key(self) -> str:
        return self.game.key

    @property
    def title(self) -> str:
        return names.own(self.game) or match.shown_title(rom_stem(self.game.path), self.game.title)


def rows(card, sids=None, every: bool = False, picks: Picks | None = None) -> list:
    picks = picks or Picks(card)
    done = picks.picked_keys()
    own = names.load(card)
    out = []
    for s in systems_for(card):
        if s.id in SKIP or (sids and s.id not in sids):
            continue
        for g in names.apply(card, scan_system(s, card.roms, card.data / "labels"), own):
            art = has_art(g)
            stem = rom_stem(g.path)
            e = picks.get(g.key)
            if e.get("none"):
                status = "Nothing"
            elif e.get("file"):
                status = "Picked"
            elif not art:
                status = "No art"
            elif match.is_hack(stem) and not _users_own(g):
                status = "ROM hack"
            else:
                status = "Has art"
            if every or (status in ("No art", "ROM hack") and g.key not in done):
                out.append(Row(g, status, art))
    order = {"No art": 0, "ROM hack": 1, "Picked": 2, "Has art": 3, "Nothing": 4}
    return sorted(out, key=lambda r: (order[r.status], r.game.system.id, r.title.casefold()))


def _users_own(game) -> bool:
    """A hack's art that the user chose (in a gamelist / Skraper's folders) is theirs: not listed. Only the helper's own
    downloads of a hack are a guess worth a look: we can't tell them apart from here without the manifest, so a hack with
    a label scan or cart photo counts as the user's."""
    return any(kind in ("label", "cart") for kind, _ in getattr(game, "choices", ()))
