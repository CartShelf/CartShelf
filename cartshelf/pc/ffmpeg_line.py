"""CartShelf PC's one line for FFmpeg (owner, 2026-11-28: public downloads don't bundle it; fewest clicks: no page).

The first time a video feature needs ffmpeg on a shelf (a video preview, a Steam trailer) and none is found, a card along the bottom of the
shelf, over the chosen cart's label (where its video would play), says ffmpeg_get.ASK with two buttons: A "Get it", B "Not now" (and the mouse). While it asks, A and B are its own; everything else
is the shelf's as ever. "Get it" downloads it (ffmpeg_get.Fetch, a thread) and the same card shows "N of 78 MB" until it is done, then a
toast says how it went (ffmpeg_get's own sentences); video.ffmpeg() finds the copy at once. "Not now" is remembered (ffmpeg_get.set_choice):
no videos, nothing else changes, never asked again. Asked at most once a run. Never downloads without the user's Get it.
"""
from __future__ import annotations

import pygame

from .. import ffmpeg_get, hint_keys, pointer
from ..art import font, text
from ..scale import px as P

INK = (240, 238, 230)
DIM = (170, 172, 180)
CARD = (18, 19, 26, 236)
EDGE = (92, 132, 232)
STEPS = {"checking": "Checking FFmpeg...", "unpacking": "Unpacking FFmpeg..."}


class Line:
    def __init__(self):
        self.state = None            # None, "ask" (the question is up) or "getting" (downloading)
        self.fetch = None
        self.asked = False           # once a run

    def offer(self, app) -> None:
        """A video feature needs ffmpeg and none was found: ask, the first time (unless the user said Not now)."""
        if self.asked or self.state is not None:
            return
        self.asked = True
        if ffmpeg_get.should_ask():
            self.state = "ask"

    def answer(self, app, yes: bool) -> None:
        if self.state != "ask":
            return
        if yes:
            ffmpeg_get.set_choice("yes")
            self.fetch = ffmpeg_get.Fetch()
            self.fetch.start()
            self.state = "getting"
        else:
            ffmpeg_get.set_choice("not now")
            self.state = None

    def action(self, app, a: str) -> bool:
        """A button while the question is up on a shelf: A = Get it, B = Not now. True = taken."""
        if self.state == "ask" and here(app) and a in ("a", "b"):
            self.answer(app, a == "a")
            return True
        return False

    def tick(self, app) -> None:
        f = self.fetch
        if self.state == "getting" and f is not None and f.state in ("done", "failed"):
            app.notify(f.message, 6)
            self.state, self.fetch = None, None

    def draw(self, c, app) -> None:
        if self.state is None or not here(app):
            return
        w = min(c.get_width() - P(40), P(660))
        size = P(15)
        if self.state == "ask":
            lines = wrap(ffmpeg_get.ASK, size, w - P(32))
        else:
            f = self.fetch
            got = STEPS.get(getattr(f, "state", ""), None)
            lines = [got or f"Getting FFmpeg: {mb(getattr(f, 'done', 0))} of {mb(getattr(f, 'total', ffmpeg_get.SIZE))} MB"]
        row = font(size).get_linesize()
        h = P(16) + row * len(lines) + (P(32) if self.state == "ask" else P(22))
        card = pygame.Rect(0, 0, w, h)
        card.center = (c.get_width() // 2, P(236))         # over the chosen cart's label: where its video would play
        s = pygame.Surface(card.size, pygame.SRCALPHA)
        pygame.draw.rect(s, CARD, s.get_rect(), border_radius=P(12))
        pygame.draw.rect(s, (*EDGE, 255), s.get_rect(), 1, border_radius=P(12))
        c.blit(s, card)
        y = card.y + P(10)
        for line in lines:
            t = text(size, line, INK)
            c.blit(t, (card.centerx - t.get_width() // 2, y))
            y += row
        if self.state == "ask":
            self._buttons(c, app, card, y + P(4), size)
        else:
            f = self.fetch
            bar = pygame.Rect(card.x + P(24), y + P(6), card.w - P(48), P(6))
            pygame.draw.rect(c, (60, 62, 74), bar, border_radius=P(3))
            total = max(1, getattr(f, "total", 0) or 1)
            done = pygame.Rect(bar.x, bar.y, round(bar.w * min(1.0, getattr(f, "done", 0) / total)), bar.h)
            if done.w:
                pygame.draw.rect(c, EDGE, done, border_radius=P(3))

    def _buttons(self, c, app, card, y, size) -> None:
        """"(A) Get it   (B) Not now", centred; each one clickable."""
        parts = [("A", "Get it", True), ("B", "Not now", False)]
        widths, gap = [], P(28)
        for key, words, _ in parts:
            widths.append(P(30) + text(size, words, INK).get_width())
        x = card.centerx - (sum(widths) + gap) // 2
        mid = y + P(14)
        for (key, words, yes), wd in zip(parts, widths):
            kw = hint_keys.key(c, x, mid, key, P(13), (20, 20, 24), (225, 225, 230), P(20), P(10), P(20))
            t = text(size, words, INK if yes else DIM)
            c.blit(t, (x + kw + P(8), mid - t.get_height() // 2))
            pointer.hit(pygame.Rect(x - P(4), mid - P(14), kw + P(12) + t.get_width(), P(28)), "press",
                        lambda yes=yes: self.answer(app, yes))
            x += max(wd, kw + P(8) + t.get_width()) + gap


def here(app) -> bool:
    """On a shelf with nothing else up: where the videos play."""
    return (app.mode == "shelf" and app.menu is None and app.page is None and not app.entry and not app.search
            and not app.studio and not app.wizard)


def mb(n: int) -> int:
    return round((n or 0) / 1e6)


def wrap(words: str, size: int, width: int) -> list:
    f, out, line = font(size), [], ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if line and f.size(trial)[0] > width:
            out.append(line)
            line = word
        else:
            line = trial
    return out + ([line] if line else [])
