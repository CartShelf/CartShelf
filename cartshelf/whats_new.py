"""What's new: a short card after CartShelf updates (owner, 2026-12-15: "a toast-style pop-up of the new features ... not too wordy ...
fit on the SP ... multiple slides").

Once, on the first start of a newer version (a Wi-Fi update, PortMaster or a copied folder alike), a toast at the bottom (the update
pop-up's look, owner, 2026-12-15) says "Updated to CartShelf X" with See what's new / Skip. See what's new turns it into the slides: each new
feature on its own slide (an icon, a headline, one short line and where to find it). A or Right = next (done on the last), Left = back,
B or START skips all the rest. Never on a fresh install, never over a menu, a game or the start-up screen (it waits).

Which versions are new: <data>/update/seen holds the last version whose notes were shown (written when the card closes, or at once
when there is nothing to show). Without it (the first version with this file): the start script's trial note ("X from Y") or the
newest ok-<version> mark self_update left (mark_ok, every start since 0.9.x) says what ran before; none of them = a fresh install.

Source (owner, 2026-12-15): each GitHub release's "Notable changes" list. tools/release_notes.py sync reads them from the releases at build
time into whats_new.json next to this file (no network on the handheld: every older release is already out when a version is built).
tests/test_whats_new.py checks each entry fits. Keep each headline to ~3 words and each line to one short sentence (a 3.5" screen).
"""
from __future__ import annotations

import json
import logging
import re
from collections import namedtuple
from pathlib import Path

import pygame

from . import __version__

log = logging.getLogger(__name__)


# (collections.namedtuple, not typing.NamedTuple: the same tuple without importing typing, which was part of a 200-230 ms start-up
# frame on SP 4 2026-12-19; as scale.py did 2026-12-05)
# icon: menu_look icon name ("" = a coloured dot); head: ~3 words; line: one short sentence; where: where to find it, "" = nothing;
# rank: 1 big (most users care), 2 notable, 3 small (shown only after a one-version update);
# importance: 1-100 across ALL versions (owner, 2026-12-16: a long jump shows the 6 most important); 0 = from rank
Slide = namedtuple("Slide", "icon head line where rank importance", defaults=("", 2, 0))


def score(s: Slide) -> int:
    """How important a slide is, comparable across versions: its own importance, else one from its rank (big 60, notable 50, small 20)."""
    return s.importance if s.importance > 0 else {1: 60, 2: 50}.get(s.rank, 20)


SOURCE = Path(__file__).with_name("whats_new.json")     # made from the GitHub releases' notes (tools/release_notes.py sync)


def load(path: Path = SOURCE) -> dict:
    """{version: (Slide, ...)} from whats_new.json; {} when it can't be read (then simply nothing is shown)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("what's new: %s not read: %s", path.name, exc)
        return {}
    out = {}
    for v, items in raw.items():
        if v.startswith("_") or not isinstance(items, list):
            continue
        out[v] = tuple(Slide(str(i.get("icon", "")), str(i["head"]), str(i["line"]), str(i.get("where", "")), int(i.get("rank", 2)),
                             int(i.get("importance", 0)))
                       for i in items if isinstance(i, dict) and i.get("head") and i.get("line"))
    return out


NOTES: dict[str, tuple[Slide, ...]] = load()
MAX_SLIDES = 6                  # after a long jump (several versions): at most this many, newest versions first
SEEN = "seen"                   # in <data>/update/ (self_update.FOLDER)


def version_key(text: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", text or "")[:4])


def _folder(data_dir) -> Path:
    return Path(data_dir) / "update"


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def before(data_dir, version: str = __version__) -> str | None:
    """The version that ran before this one, or None (a fresh install, or nothing older known)."""
    d = _folder(data_dir)
    seen = _read(d / SEEN)
    if seen:
        return seen
    m = re.search(r"\bfrom\s+v?(\d+(?:\.\d+){1,3})", _read(d / "trial"))
    if m:
        return m.group(1)
    older = [p.name[3:] for p in d.glob("ok-*") if version_key(p.name[3:]) and version_key(p.name[3:]) < version_key(version)]
    return max(older, key=version_key) if older else None


def slides_between(old: str, new: str, notes=None) -> list:
    """The slides for an update from `old` to `new`, worked out from whatever versions lie between (owner, 2026-12-15: "cap it at 6
    slides, but choose the most important ones from all the versions"; 2026-12-16: "this card picker should be dynamic"). Every slide
    of every version skipped is a candidate; the MAX_SLIDES with the highest score() win (owner, 2026-12-16, a tie: the newer
    version, then the order in its release's list). The score is never shown: it only picks. Several versions: small ones (rank 3) only when nothing bigger came. One version: all of its
    slides when they fit, else its most important. Shown newest version first, each in its own order, slides about the same thing
    side by side (_together)."""
    notes = NOTES if notes is None else notes
    lo, hi = version_key(old), version_key(new)
    versions = [v for v in sorted(notes, key=version_key, reverse=True) if lo < version_key(v) <= hi and notes[v]]
    every = [(s.rank, n, k, s) for n, v in enumerate(versions) for k, s in enumerate(notes[v])]
    if len(versions) > 1:
        every = [e for e in every if e[0] < 3] or every
    chosen = sorted(every, key=lambda e: (-score(e[3]), e[1], e[2]))[:MAX_SLIDES]   # importance, then newest version, then its place
    return _together([e[3] for e in sorted(chosen, key=lambda e: (e[1], e[2]))])


def topic(s: Slide) -> str:
    """What a slide is about: where it is found ("Controls & Wi-Fi > File sharing"), else its headline."""
    return (s.where or s.head).strip().lower()


def _together(slides: list) -> list:
    """Slides about the same thing side by side, at the place of the first of them (owner, 2026-12-15, from 0.9.5 to 0.9.10:
    File sharing, something else, then Sharing timer: "there was an update in between the two updates"). Otherwise the order
    stays: newest version first, most important first."""
    out: list = []
    for s in slides:
        same = [i for i, o in enumerate(out) if topic(o) == topic(s)]
        out.insert(same[-1] + 1 if same else len(out), s)
    return out


def mark_seen(data_dir, version: str = __version__) -> None:
    d = _folder(data_dir)
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / SEEN).write_text(version + "\n", encoding="utf-8")
    except OSError as exc:
        log.warning("what's new: seen mark not written: %s", exc)


def pending(data_dir, version: str = __version__, notes=None) -> list:
    """The slides to show on this start ([] = none; then the version is marked seen at once). Call before self_update.mark_ok."""
    old = before(data_dir, version)
    got = slides_between(old, version, notes) if old else []
    if not got:
        mark_seen(data_dir, version)          # a fresh install, the same version again, or nothing written for it
    return got


class Card:
    """The open card: its slides and which one shows. App.whats_new holds it until it closes."""

    def __init__(self, slides, version: str = __version__, data_dir=None, since: str | None = None):
        self.slides, self.version, self.data_dir, self.i = list(slides), version, data_dir, 0
        self.since = since          # the version before, after a jump over several versions with news ("since 0.9.5"), else None
        self.asking = True          # first the toast "Updated to X / See what's new?"; A opens the slides, B skips them
        self.sel = 0                # the toast's chosen button: 0 See what's new, 1 Skip

    def showing(self, app) -> bool:
        """Only over a still home / shelf: no menu, page, keyboard, launch, loading screen or other pop-up. Until then it waits."""
        return (getattr(app, "mode", None) in ("home", "shelf") and getattr(app, "menu", None) is None
                and getattr(app, "page", None) is None and getattr(app, "entry", None) is None
                and not getattr(app, "loading", None) and getattr(app, "pending", None) is None
                and getattr(app, "scanning", None) is None
                and getattr(app, "resume_prompt", None) is None)     # (also update_check's "X is out" pop-up: one card at a time)

    def action(self, a: str) -> bool:
        """A press on the card. True = it closed."""
        if self.asking:
            if a in ("left", "right"):
                self.sel = 1 - self.sel
                return False
            if a == "a":
                if self.sel == 1:
                    return self.close()
                self.asking = False
                return False
            if a in ("b", "start"):
                return self.close()
            return False
        if a in ("a", "right"):
            if self.i + 1 < len(self.slides):
                self.i += 1
                return False
            return self.close()
        if a == "left":
            self.i = max(0, self.i - 1)
            return False
        if a in ("b", "start"):
            return self.close()                    # skip the rest
        return False                               # any other button: nothing (the card stays until A or B)

    def close(self) -> bool:
        if self.data_dir is not None:
            mark_seen(self.data_dir, self.version)
        log.info("what's new: %s closed %s", self.version,
                 "on the toast (skipped)" if self.asking else f"on slide {self.i + 1} of {len(self.slides)}")
        return True


def start(app, data_dir, version: str = __version__) -> None:
    """At start-up (self_update.after_start, before mark_ok): open the card if this version has news for this user."""
    try:
        old = before(data_dir, version)
        got = pending(data_dir, version)
        jumped = old and sum(version_key(old) < version_key(v) <= version_key(version) and bool(NOTES[v]) for v in NOTES) > 1
    except Exception as exc:  # noqa: BLE001 - never in the way of the start
        log.warning("what's new: not read: %s", exc)
        return
    if got:
        app.whats_new = Card(got, version, data_dir, old if jumped else None)
        log.info("what's new: %d slide(s) for %s", len(got), version)


def action(app, a: str) -> bool:
    """App.on_action: True when the card took the press."""
    card = getattr(app, "whats_new", None)
    if card is None or not card.showing(app):
        return False
    if card.action(a):
        app.whats_new = None
    return True


# -- the look (owner, 2026-12-15: the bottom toast like the update pop-up, then "See what's new" slides you can skip) ---------------

CARD_W, CARD_H = 620, 118           # like update_check's pop-up: at the bottom, the shelf stays in view (no dimmed screen)
FILL, EDGE = (18, 19, 26, 255), (84, 88, 104)   # solid: the shelf name under it must not show through
HEAD, LINE, WHERE = 20, 16, 14      # letter sizes (handheld units)
TEXT_X = 84                         # the words' left edge in the card, after the icon (slides)


def text_room() -> int:
    """How wide a slide's words may be (handheld units): the tests check every slide against it."""
    return CARD_W - TEXT_X - 130


def _card_rect(c) -> pygame.Rect:
    from .scale import px as Px
    w, h = c.get_size()
    cw = min(w - Px(40), Px(CARD_W))
    return pygame.Rect((w - cw) // 2, h - Px(CARD_H) - Px(26), cw, Px(CARD_H))


def draw(c, app) -> None:
    card = getattr(app, "whats_new", None)
    if card is None or not card.showing(app) or not card.slides:
        return
    from . import menu_look as ml
    from .art import ellipsize, font, text
    from .scale import px as Px
    r = _card_rect(c)
    surf = pygame.Surface(r.size, pygame.SRCALPHA)
    pygame.draw.rect(surf, FILL, surf.get_rect(), border_radius=Px(14))
    pygame.draw.rect(surf, EDGE, surf.get_rect(), max(1, Px(2)), border_radius=Px(14))
    bar = ml.colour(3) if card.asking else ml.colour(card.i)
    pygame.draw.rect(surf, bar, (Px(10), Px(14), Px(5), r.h - Px(28)), border_radius=Px(2))
    c.blit(surf, r.topleft)
    pad = Px(16)
    if card.asking:
        x = r.x + pad + Px(12)
        c.blit(text(Px(20), f"Updated to CartShelf {card.version}", ml.CREAM), (x, r.y + pad - Px(2)))
        n = len(card.slides)
        since = f" since {card.since}" if card.since else ""
        c.blit(text(Px(15), f"{n} new thing{'s' if n != 1 else ''}{since}. Take a look?", ml.GREY), (x, r.y + pad + Px(26)))
        bw, bh, by = Px(170), Px(36), r.bottom - pad - Px(36)
        for i, word in enumerate(("See what's new", "Skip")):
            b = pygame.Rect(x + i * (bw + Px(12)), by, bw, bh)
            chosen = i == card.sel
            pygame.draw.rect(c, ml.colour(3) if chosen else (52, 55, 70), b, border_radius=Px(10))
            t = text(Px(17), word, ml.INK if chosen else ml.CREAM)
            c.blit(t, t.get_rect(center=b.center))
        hint = text(Px(13), "A choose    B skip", ml.GREY)
        c.blit(hint, hint.get_rect(bottomright=(r.right - pad, r.bottom - pad)))
        return
    s = card.slides[card.i]
    col = ml.colour(card.i)
    if s.icon:
        ic = ml.icon(s.icon, col)
        c.blit(ic, ic.get_rect(center=(r.x + Px(50), r.centery - Px(6))))
    else:
        pygame.draw.circle(c, col, (r.x + Px(50), r.centery - Px(6)), Px(8))
    x, room = r.x + Px(TEXT_X), Px(text_room())
    y = r.y + pad - Px(2)
    c.blit(text(Px(HEAD), ellipsize(s.head, font(Px(HEAD)), room), ml.CREAM), (x, y))
    y += Px(28)
    for ln in ml.wrap(s.line, font(Px(LINE)), room, 2):
        c.blit(text(Px(LINE), ln, ml.WORDS), (x, y))
        y += Px(20)
    if s.where:
        c.blit(text(Px(WHERE), ellipsize(s.where, font(Px(WHERE)), room), ml.GREY), (x, y + Px(2)))
    n = len(card.slides)
    right = r.right - pad
    p = text(Px(14), f"{card.i + 1} / {n}", ml.GREY)
    c.blit(p, p.get_rect(topright=(right, r.y + pad)))
    if n > 1:
        cy = r.y + pad + Px(32)
        for j in range(n):
            dx = right - Px(4) - (n - 1 - j) * Px(14)
            pygame.draw.circle(c, ml.colour(j) if j == card.i else ml.LINE, (dx, cy), Px(5) if j == card.i else Px(4))
    last = card.i == n - 1
    hint = text(Px(13), "A done" if last else "A next    B skip all", ml.GREY)
    c.blit(hint, hint.get_rect(bottomright=(right, r.bottom - pad)))
