"""The volume / brightness card over a running game (owner 2026-12-04, "Brightness + volume (Recommended)"): Vol shows the volume,
MENU + Vol the brightness, as the shelf's own card (ui.py _level_base / _level_blocks: the chip, the name, 16 part-lit blocks, the
percentage), in the top right corner, on the display engine's free hardware layer (layer.py) while the game keeps running: no
freeze, the game's picture is never read or written. It fades out SHOW_S after the last change. Knulli (volume-key.sh) still
changes the level itself, as before: this only shows it.

Games first:
- nothing runs while no level key is pressed: the watcher only wakes for a key (its select() on the pad, which already carries
  the volume keys) and this asks to be woken again only while its card is up or a level read is due;
- the brightness is read from the display driver's text (a small file, ~1 ms); the volume, which only knulli-audio knows (~70 ms
  through PipeWire), in a thread beside the game, never in the drawing;
- drawn only when the value changes (a 400 x 48 picture copied into the layer), nothing per frame while it stands;
- the smallest layer that holds the card (400 x 48: 75 KiB of CMA), taken at the first press and given back after the fade;
- the layer refused (or the hidden setting / the boot's failures say fb0): no card at all for this game, never anything drawn
  into the game's own picture.

levels.kit (CartShelf draws it, pygame): each card's still part (volume, muted, brightness) and every piece the values need,
cropped from the shelf's own card drawn by ui.py's own functions, so the composed card is byte for byte the shelf's card for that
value, pre-multiplied (the layer's format). Drawn again only when its look changes (colours, letters' size, fonts: meta "look").
"""
from __future__ import annotations

import os
import time

KIT = "levels.kit"
KIT_LOOK = 1                            # the card's own version: a new one draws levels.kit again
W, H = 400, 48                          # the card (ui.py _level_base), handheld units = pixels on the SP
MARGIN = 14                             # from the screen's top and right edges (the shelf's card sits P(14) from the top)
BG = (18, 19, 26, 236)                  # the card's own background (ui.py _level_base)
BLOCKS, BW, GAP, BX0, BY, BH = 16, 9, 3, 150, 15, 18     # ui.py _level_blocks
PCT_RIGHT = 14                          # the percentage's right edge from the card's
KINDS = ("volume", "brightness")
SHOW_S = 1.5                            # the card stays this long after the last change ...
FADE_S = 0.3                            # ... then fades out in FADE_FRAMES pictures
FADE_FRAMES = 6
TICK_S = 0.05                           # how often the watcher wakes while the card is up (the fade, a read's answer)
LIGHT_EVERY = 0.1                       # s between brightness reads while a key is down and LIGHT_AFTER after the last release
LIGHT_AFTER = 0.5
VOLUME_FIRST = 0.3                      # s after a volume press: its first read (volume-key.sh waits 0.1 s, then knulli-audio)
VOLUME_EVERY = 0.3                      # then this often while the key is down, and once VOLUME_AFTER after the release
VOLUME_AFTER = 0.4
LAND_S = 0.4                            # a read this long after the press is believed even when it equals the old value
STEP = 5


# -- the pieces (CartShelf, pygame) -------------------------------------------------------------------------------------------------

_PREMUL: list = []


def premultiplied(surface) -> bytes:
    """An SRCALPHA surface as the layer wants it: B, G, R, A with the colour pre-multiplied (c * a / 255, rounded)."""
    import pygame
    rgba = pygame.image.tostring(surface, "RGBA")
    if not _PREMUL:
        _PREMUL.extend(bytes((c * a + 127) // 255 for c in range(256)) for a in range(256))
    table = _PREMUL
    out = bytearray(len(rgba))
    for i in range(0, len(rgba), 4):
        a = rgba[i + 3]
        t = table[a]
        out[i], out[i + 1], out[i + 2], out[i + 3] = t[rgba[i + 2]], t[rgba[i + 1]], t[rgba[i]], a
    return bytes(out)


def _renderer():
    from .. import ui
    return ui.Renderer.__new__(ui.Renderer)       # (only its level card methods: no window, no state)


def look_key() -> dict:
    """What levels.kit's pictures depend on: a different one draws it again."""
    from .. import art, menu_look as ml, scale
    return {"v": KIT_LOOK, "colours": [list(ml.colour(1)), list(ml.colour(3)), list(ml.CREAM), list(ml.LINE), list(ml.GREY),
                                         list(ml.INK)],
            "text": art.TEXT_SCALE[0], "s": scale.S, "names": dict(_renderer().LEVEL_NAMES)}


def card(kind: str, value: int):
    """The shelf's card for `kind` at a whole `value` (ui.py's own drawing), as an SRCALPHA surface."""
    r = _renderer()
    c = r._level_base(kind, value).copy()
    r._level_blocks(c, value)
    return c


def lit(value: int) -> tuple:
    """(whole blocks lit, the next one's lit width in px) for a value (ui.py _level_blocks)."""
    reach = BLOCKS * max(0, min(100, value)) / 100
    n = int(reach)
    return n, (round(BW * (reach - n)) if n < BLOCKS else 0)


def pct_rect(value: int) -> tuple:
    """Where the percentage sits on the card: (x, y, w, h)."""
    from .. import menu_look as ml
    from ..art import text
    from ..scale import px as P
    s = text(P(17), f"{value}%", ml.CREAM)
    w, h = s.get_size()
    return W - P(PCT_RIGHT) - w, H // 2 - h // 2, w, h


def _crop(surface, rect) -> tuple:
    x, y, w, h = rect
    return w, h, premultiplied(surface.subsurface((x, y, w, h)).copy())


def draw_pieces() -> tuple:
    """({name: (w, h, pre-multiplied BGRA)}, meta) for levels.kit: "base_volume" / "base_muted" / "base_brightness" (the card
    without blocks or percentage), "on" / "off" / "part_N" blocks, "pct_N" for every value 0-100 (meta "pct": where)."""
    import pygame
    from .. import art
    if not pygame.font.get_init():
        art.reset_fonts()
        pygame.font.init()
    r = _renderer()
    pieces = {"base_volume": (W, H, premultiplied(r._level_base("volume", 50))),
              "base_muted": (W, H, premultiplied(r._level_base("volume", 0))),
              "base_brightness": (W, H, premultiplied(r._level_base("brightness", 50)))}
    pct = {}
    for v in range(101):
        c = card("volume", v)
        n, part = lit(v)
        if n and "on" not in pieces:
            pieces["on"] = _crop(c, (BX0, BY, BW, BH))
        if n < BLOCKS and "off" not in pieces:
            pieces["off"] = _crop(c, (BX0 + (BLOCKS - 1) * (BW + GAP), BY, BW, BH))
        if part >= 1 and f"part_{part}" not in pieces:
            pieces[f"part_{part}"] = _crop(c, (BX0 + n * (BW + GAP), BY, BW, BH))
        rect = pct_rect(v)
        pieces[f"pct_{v}"] = _crop(c, rect)
        pct[str(v)] = list(rect[:2])
    return pieces, {"pct": pct, "look": look_key()}


def prepare(folder) -> None:
    """levels.kit in the in-game folder, drawn when missing or drawn for another look (kit.prepare, before a game). Handheld units
    only (scale 1): elsewhere nothing (no card in a game)."""
    from pathlib import Path
    from .. import scale
    from . import kit
    path = Path(folder) / KIT
    if scale.S != 1:
        return
    pieces, meta = kit.load_kit(path)
    if pieces and meta.get("look") == look_key():
        return
    pieces, meta = draw_pieces()
    kit.write(path, pieces, meta)


# -- the card (the watcher: no pygame) ----------------------------------------------------------------------------------------------

def compose(kind: str, value: int, pieces: dict, meta: dict) -> bytearray | None:
    """The card for `kind` at `value` (0-100) from levels.kit's pieces: pre-multiplied BGRA, W x H; None without them."""
    value = max(0, min(100, int(value)))
    base = pieces.get("base_muted" if kind == "volume" and value == 0 else f"base_{kind}")
    at = (meta.get("pct") or {}).get(str(value))
    if base is None or at is None or f"pct_{value}" not in pieces:
        return None
    out = bytearray(base[2])
    n, part = lit(value)
    for j in range(BLOCKS):
        name = "on" if j < n else (f"part_{part}" if j == n and part >= 1 else "off")
        if name not in pieces:
            return None
        _put(out, BX0 + j * (BW + GAP), BY, pieces[name])
    _put(out, at[0], at[1], pieces[f"pct_{value}"])
    return out


def _put(buf: bytearray, x: int, y: int, piece) -> None:
    w, h, data = piece
    row = w * 4
    for j in range(h):
        at = ((y + j) * W + x) * 4
        buf[at:at + row] = data[j * row:(j + 1) * row]


def faded(picture, k: float) -> bytes:
    """The pre-multiplied card at `k` (0-1) of its strength: every byte (colour and alpha alike) scaled."""
    table = bytes(min(255, (v * int(round(k * 256)) + 128) >> 8) for v in range(256))
    return bytes(picture).translate(table)


def step(value: int, kind: str, up: bool) -> int:
    """The level one press makes (volume-key.sh): 5 % steps; brightness below 5 % goes to 1 % (and from there up to 5 %)."""
    if kind == "brightness":
        if up:
            return 5 if value < 5 else min(100, value + STEP)
        return 1 if value <= STEP else value - STEP
    return max(0, min(100, value + (STEP if up else -STEP)))


def light_percent():
    """The screen's brightness now in % (the display driver's own text, as the shelf's card), or None."""
    from .. import osd
    return osd.read_backlight_percent()


def volume_now():
    """The volume now (knulli-audio, ~70 ms on the SP), or None. Run beside the game (Bar's reader thread), never in drawing."""
    import shutil
    import subprocess
    for prog in ("knulli-audio", "batocera-audio"):
        if shutil.which(prog):
            try:
                out = subprocess.run([prog, "getSystemVolume"], capture_output=True, text=True, timeout=1.0).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                return None
            if not out.isdigit() or int(out) > 100:
                return None
            from .. import sound_guard
            sound_guard.note(out)
            return int(out)
    return None


class Reader:
    """One volume read at a time, in its own thread: `ask()` starts one (if none is running), `take()` gives its answer once."""

    def __init__(self, read):
        self.read, self.busy, self.answer = read, False, None
        self.gen = 0                          # forget() moves it on: a read asked before gives no answer

    def ask(self) -> None:
        if self.busy:
            return
        import threading
        self.busy, self.answer = True, None
        gen = self.gen

        def work():
            try:
                got = self.read()
            except Exception:                 # noqa: BLE001 - no answer: the card keeps what it shows
                got = None
            self.answer, self.busy = ((got,) if gen == self.gen else None), False
        threading.Thread(target=work, name="ingame-volume", daemon=True).start()

    def take(self):
        """(value,) once after a read ended (value may be None), else None."""
        got, self.answer = self.answer, None
        return got

    def forget(self) -> None:
        """The card closed (the menu took the layer): a read still running answers nobody (2026-12-04: its answer, taken after the
        menu closed, showed the card again)."""
        self.gen += 1
        self.answer = None


class Bar:
    """The card over the running game. The watcher calls press / release for the volume keys (kind: "brightness" when MENU is
    down), tick(now) when it wakes, wake_at() for its select() timeout, close() before the menu takes the layer (and at its end)."""

    def __init__(self, data_dir, layer_open, light=light_percent, volume=volume_now, clock=time.monotonic, log=None):
        self.data, self.layer_open, self.light, self.clock = data_dir, layer_open, light, clock
        self.reader = Reader(volume)
        self.log = log
        self.pieces = self.meta = None
        self.lay = None
        self.disabled = False
        self.kind = None                   # what the card shows (or will, at its first value)
        self.value = None                  # the value drawn; None: nothing drawn yet
        self.known = {}                    # kind -> the level now, as far as this knows (read, or read + the presses since)
        self.up = True                     # the last press's way
        self.pressed = self.released = None
        self.down = False
        self.changed = None                # when the card last changed (it fades SHOW_S after)
        self.next_read = None
        self.fading = None                 # the fade's picture number while it fades
        self.picture = None
        self.ticked = None                 # the last tick (the card's next one is TICK_S after it)
        self.logged = False                # the first showing in this game is logged (one line; nothing after it)

    # -- keys ----------------------------------------------------------------------------------------------------------------------

    def press(self, kind: str, up: bool) -> None:
        if self.disabled:
            return
        now = self.clock()
        if kind != self.kind:
            self.kind, self.value = kind, None
        self.down, self.pressed, self.released, self.up = True, now, None, up
        known = self.known.get(kind)
        if kind == "brightness":
            if known is None:
                known = self.light()            # (~1 ms; read before volume-key.sh's change lands)
            self.next_read = now + LIGHT_EVERY
        else:
            self.next_read = now + (VOLUME_FIRST if known is not None else 0.0)   # (unknown: read at once, then the step)
        if known is not None:
            self.known[kind] = step(known, kind, up)
            self.show(self.known[kind])   # at once: the step this press makes; reads put it right if it was another

    def release(self) -> None:
        if self.disabled or not self.down:
            return
        now = self.clock()
        self.down, self.released = False, now
        self.next_read = now + (LIGHT_EVERY if self.kind == "brightness" else VOLUME_AFTER)

    # -- time ------------------------------------------------------------------------------------------------------------------------

    def wake_at(self):
        """When tick() next has something to do, or None (the card is down and nothing is due: the watcher sleeps on the pad)."""
        if self.disabled or (self.lay is None and self.next_read is None and not self.reader.busy):
            return None
        due = [t for t in (self.next_read,) if t is not None]
        if self.reader.busy or self.lay is not None:
            due.append((self.ticked if self.ticked is not None else self.clock()) + TICK_S)
        return min(due) if due else None

    def tick(self) -> None:
        if self.disabled:
            return
        now = self.ticked = self.clock()
        if self.next_read is not None and now >= self.next_read:
            self.next_read = None
            if self.kind == "brightness":
                self._read(self.light(), now)
                if self.down or now - (self.released or now) < LIGHT_AFTER:
                    self.next_read = now + LIGHT_EVERY
            elif self.kind == "volume":
                self.reader.ask()
                if self.down:
                    self.next_read = now + VOLUME_EVERY
        got = self.reader.take()
        if got is not None and self.kind == "volume":
            self._read(got[0], now)
        if self.lay is not None and not self.down and self.changed is not None and self.next_read is None \
                and not self.reader.busy:
            self._fade(now)

    def _read(self, value, now) -> None:
        """A level read. The very first of a kind is the level before the press (shown with the press's step); later ones count
        only LAND_S after the latest press: earlier, the change may not have landed yet (volume-key.sh waits 0.1 s, then
        knulli-audio), and a quick second press's step would be taken back."""
        if value is None:
            return
        if self.known.get(self.kind) is None:
            self.known[self.kind] = step(value, self.kind, self.up)
            self.show(self.known[self.kind])
            return
        if self.pressed is not None and now - self.pressed < LAND_S:
            return
        self.known[self.kind] = value
        if value != self.value:
            self.show(value)                    # (a read that only agrees changes nothing: the fade still comes SHOW_S after
                                                # the last change)

    def _fade(self, now) -> None:
        since = now - self.changed - SHOW_S
        if since < 0:
            return
        if since >= FADE_S:
            self.close()
            return
        frame = min(FADE_FRAMES - 2, int(since / FADE_S * (FADE_FRAMES - 1)))    # (k from 5/6 to 1/6; then it closes)
        if self.fading is None or self.fading != frame:
            self.fading = frame
            self.lay.write(0, faded(self.picture, 1 - (frame + 1) / FADE_FRAMES))

    # -- the layer -------------------------------------------------------------------------------------------------------------------

    def show(self, value: int) -> None:
        """The card at `value`, up for SHOW_S from now (a press, or a new value read)."""
        value = max(0, min(100, int(value)))
        now = self.clock()
        self.changed = now
        if value == self.value and self.lay is not None:
            if self.fading is not None and self.picture is not None:
                self.lay.write(0, self.picture)     # (a press at the end of the range while it fades: back at full strength)
            self.fading = None
            return
        self.fading = None
        if not self._ready():
            return
        pic = compose(self.kind, value, self.pieces, self.meta)
        if pic is None:
            self._off("levels.kit has no card for %s %s" % (self.kind, value))
            return
        try:
            if self.lay is None:
                self.lay = self.layer_open(W, H)
                self.lay.write(0, pic)
                from . import layer
                win = (layer.screen_size()[0] - W - MARGIN, MARGIN, W, H)   # (the screen as read at this open: 640 wide on the RG35XX SP)
                self.lay.show(win=win)
                if not self.logged and self.log is not None:
                    self.logged = True
                    self.log.info("level card: first shown in this game (%s, on the layer at %d,%d %dx%d)", self.kind, *win)
            else:
                self.lay.write(0, pic)
        except Exception as exc:          # noqa: BLE001 - a refused layer: no card for this game, the game untouched
            self._off("the layer was refused: %s" % exc)
            return
        self.value, self.picture = value, pic

    def _ready(self) -> bool:
        if self.pieces is None:
            from . import kit
            self.pieces, self.meta = kit.load_kit(kit.file(self.data, KIT))
            if not self.pieces:
                self._off("no levels.kit")
                return False
        return True

    def _off(self, why: str) -> None:
        self.close()
        self.disabled = True
        if self.log is not None:
            self.log.warning("level card: %s: none in this game", why)

    def close(self) -> None:
        """The card down at once and its layer given back (the menu takes the layer; the game ends). Nothing kept but the levels
        read (two numbers) and the pieces (~0.3 MB, let go here too)."""
        lay, self.lay = self.lay, None
        if lay is not None:
            try:
                lay.close()
            except Exception:                 # noqa: BLE001 - layer.close never raises; belt and braces
                pass
        self.value = self.picture = self.fading = self.changed = None
        self.pieces = self.meta = None
        self.next_read = None
        self.down = False
        self.reader.forget()
