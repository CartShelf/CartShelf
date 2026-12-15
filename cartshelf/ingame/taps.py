"""When a MENU press is a tap (the SP proof test, 2026-12-01). MENU is Knulli's hotkey, held with other keys for brightness,
RetroArch's states, quitting ...; only a short press of MENU on its own opens the in-game menu.

What the SP showed: quick taps are 40-160 ms; a held MENU can bounce (down, up 60 ms later, down again) and must never open the
menu (owner: "wait I held it I lie"); the pad sends key 354 by itself just after every MENU release; a release can come without
its press (after a grab started mid-press). So:
1. A press starts at MENU down. A release followed by a new MENU down within BOUNCE_S is a bounce: the same press goes on.
2. It is decided only once MENU has stayed up SETTLE_S after the last release.
3. A tap = the whole press (first down to last up) lasted at most TAP_MAX_S, and no other key was down at any time in it
   (354 never counts). Anything else (a hold, a chord) does nothing.
4. A release without its press is ignored.
The watcher also checks the real key state before it opens (pad.keys_down): a key still down means no tap.
"""
from __future__ import annotations

MENU = 312            # BTN_TL2 on the RG34XX-SP's pad
AFTER_MENU = 354      # sent by the pad itself 0-180 ms after every MENU release: never a key press
BOUNCE_S = 0.1
SETTLE_S = 0.1
TAP_MAX_S = 0.4


class TapRule:
    """Feed it the pad's key events (`feed`), ask it when time has passed (`due`)."""

    def __init__(self):
        self.held: set = set()        # other keys down now
        self._reset()

    def _reset(self):
        self.start = None             # the press's first MENU down
        self.last_up = None           # its last MENU release
        self.down = False             # MENU down now
        self.other = False            # another key was down during the press

    def feed(self, t: float, code: int, value: int) -> None:
        if value == 2 or code == AFTER_MENU:            # key repeats; the pad's own after-MENU key
            return
        if code != MENU:
            if value == 1:
                self.held.add(code)
                if self.start is not None:
                    self.other = True
            else:
                self.held.discard(code)
            return
        if value == 1:
            if self.start is not None and not self.down and self.last_up is not None and t - self.last_up <= BOUNCE_S:
                self.down, self.last_up = True, None     # a bounce: the same press
                return
            self._reset()
            self.start, self.down, self.other = t, True, bool(self.held)
        elif self.down:
            self.down, self.last_up = False, t
        # (a release without its press: ignored)

    def candidate(self) -> bool:
        """Right after a MENU release: could this press still turn out to be a tap? (The watcher reads ahead only then.)"""
        return (self.start is not None and not self.down and self.last_up is not None and not self.other
                and self.last_up - self.start <= TAP_MAX_S)

    def wake_at(self):
        """When `due` can next say something (for select's timeout), or None."""
        return None if self.last_up is None or self.down else self.last_up + SETTLE_S

    def due(self, now: float) -> bool:
        """True once, when the press that just ended was a tap."""
        if self.start is None or self.down or self.last_up is None or now - self.last_up < SETTLE_S:
            return False
        tap = not self.other and self.last_up - self.start <= TAP_MAX_S
        self._reset()
        return tap
