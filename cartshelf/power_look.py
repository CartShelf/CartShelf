"""The screen while the handheld turns off or restarts (owner 2026-12-24: a slow power off looked like a crash).

One clear full-screen page: the turning ring of dots (the poster search's), "Turning off" / "Restarting" and one line. It is up from the
press until the screen goes dark, in two parts:

  run()    CartShelf's own part. The slow steps (writers ending, the card flush, the shutdown command) run on a thread while this
           one keeps the ring turning, so nothing looks stuck.
  keep()   After CartShelf's window has closed, Knulli still stops its services for a while. A tiny Python of its own (KEEPER, from
           /tmp: no file of the games card stays open for it, so the card can still be unmounted) puts the same page back into the
           framebuffer and turns the ring there until the system ends it. It ends by itself when the shutdown was called off (the
           flag file is gone), after KEEP_S (before the start script would start CartShelf again), or when something else draws there.

Never in the way: no framebuffer, another pixel format or any error just means no picture; the power off goes on.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pygame

from .art import text
from .scale import px as P

log = logging.getLogger(__name__)

BACK = (14, 14, 18)
CREAM = (240, 236, 226)
GREY = (176, 176, 184)
WORDS = {"Powering off": ("Turning off", "The screen goes dark when it's done."),
         "Restarting": ("Restarting", "CartShelf comes back by itself.")}
KEEP_S = 50            # custom.sh starts CartShelf again CARTSHELF_FLAG_WAIT (60 s) after a shutdown that didn't happen
STEPS = 10             # poster_pick._dots: ten dots, so ten pictures of the ring

KEEPER = '''import os, sys, time, signal
fb, page, ring, x, y, w, h, stride, high, pages, fps, keep, flag = sys.argv[1:14]
x, y, w, h, stride, high, pages = (int(v) for v in (x, y, w, h, stride, high, pages))
signal.signal(signal.SIGTERM, signal.SIG_IGN)      # (the system's last SIGKILL ends it: the ring turns until then)
signal.signal(signal.SIGHUP, signal.SIG_IGN)
whole, rings = open(page, "rb").read(), open(ring, "rb").read()
size = w * 4 * h
probe = (high // 2 + high // 8) * stride           # one line across the page, without the padding bytes
def bare(b):
    b = bytearray(b)
    del b[3::4]
    return b
want = bare(whole[probe:probe + stride])
end = time.monotonic() + float(keep)
with open(fb, "r+b", buffering=0) as f:
    def put():
        for p in range(pages):
            f.seek(p * high * stride)
            f.write(whole)
    put()
    k = 0
    while time.monotonic() < end and os.path.exists(flag):
        for p in range(pages):
            f.seek(p * high * stride + probe)
            got = bare(f.read(stride))
            if got != want:
                if any(got):
                    sys.exit(0)                    # something else draws there now: its picture stays
                put()                              # blanked as the window closed: the page again
                break
        n = int(time.time() * float(fps)) % (len(rings) // size)
        for p in range(pages):
            for row in range(h):
                f.seek((p * high + y + row) * stride + x * 4)
                f.write(rings[n * size + row * w * 4:n * size + (row + 1) * w * 4])
        time.sleep(1 / float(fps))
'''


def ring_rect(size) -> pygame.Rect:
    d = P(104)
    return pygame.Rect((size[0] - d) // 2, size[1] // 2 - P(118), d, d)


def draw(c, doing: str, ms: int) -> None:
    from .poster_pick import _dots
    title, line = WORDS.get(doing, (doing, ""))
    c.fill(BACK)
    r = ring_rect(c.get_size())
    _dots(c, r.centerx, r.centery, P(38), ms, P(7))
    for words, size, colour, y in ((title, 40, CREAM, r.bottom + P(22)), (line, 20, GREY, r.bottom + P(82))):
        if words:
            t = text(P(size), words, colour)
            c.blit(t, ((c.get_width() - t.get_width()) // 2, y))


def _paint(app, doing, ms) -> None:
    app._tint_due = None
    draw(app.canvas, doing, ms)
    tint = app.warmth_tint()
    if tint:
        from . import night_light
        night_light.tint(app.canvas, tint)
    app.present()


def _events(what, *args) -> None:
    try:
        what(*args)
    except pygame.error:                         # the window is gone: the power off goes on
        pass


def run(app, doing: str, work):
    """work() on a thread, the page turning meanwhile. What work() returned; what it raised is raised here."""
    from .poster_pick import SPIN_FPS
    got = {}

    def job():
        try:
            got["value"] = work()
        except BaseException as exc:  # noqa: BLE001 - raised again below, on the caller's thread
            got["error"] = exc

    def paint():
        try:
            _paint(app, doing, pygame.time.get_ticks())
        except Exception:  # noqa: BLE001 - a picture never stops the power off
            log.exception("power: the page")
    paint()                                      # up before anything slow begins
    t = threading.Thread(target=job, name="power", daemon=True)
    t.start()
    t.join(1 / SPIN_FPS)
    while t.is_alive():
        _events(pygame.event.pump)
        paint()
        t.join(1 / SPIN_FPS)
    _events(pygame.event.clear, [pygame.KEYDOWN, pygame.KEYUP, pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP, pygame.JOYHATMOTION,
                                 pygame.JOYAXISMOTION])   # presses made meanwhile are for nothing on this page (a QUIT stays)
    if "error" in got:
        raise got["error"]
    return got.get("value")


def _raw(s) -> bytes:
    """BGRX, the framebuffer's bytes."""
    return pygame.image.tostring(s, "BGRA")


def prepare(app, doing: str, flag: str, geometry=None, folder=None) -> list | None:
    """keep()'s command, its pictures written to /tmp while pygame still runs. None: no framebuffer to draw in."""
    from . import fail_screen, night_light
    from .poster_pick import SPIN_FPS
    try:
        geo = geometry or fail_screen.fb_geometry()
        if geo is None:
            return None
        w, high, virtual = geo
        size = app.canvas.get_size()
        if size != (w, high):                    # (a canvas of another size than the panel: the scaling isn't known here)
            log.info("power: canvas %s, framebuffer %dx%d: the page ends with CartShelf", size, w, high)
            return None
        folder = Path(folder or tempfile.mkdtemp(prefix="cartshelf-off-"))
        tint = app.warmth_tint()
        r = ring_rect(size)
        rings = b""
        for k in range(STEPS):
            s = pygame.Surface(size, 0, 32)
            draw(s, doing, int((k + 0.5) * 1000 / SPIN_FPS))
            if tint:
                night_light.tint(s, tint)
            if k == 0:
                (folder / "page").write_bytes(_raw(s))
            rings += _raw(s.subsurface(r))
        (folder / "ring").write_bytes(rings)
        return [sys.executable or "python3", "-I", "-S", "-c", KEEPER, "/dev/fb0", str(folder / "page"), str(folder / "ring"),
                *(str(v) for v in (r.x, r.y, r.w, r.h, w * 4, high, virtual // high, SPIN_FPS, KEEP_S)), flag]
    except Exception:  # noqa: BLE001 - no picture then; the power off goes on
        log.exception("power: the page for after CartShelf")
        return None


def keep(cmd: list | None):
    """After the window has closed: the page stays on the screen until it goes dark. The process, or None."""
    if not cmd:
        return None
    try:
        return subprocess.Popen(cmd, cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True, close_fds=True, env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
    except OSError as exc:
        log.warning("power: the page for after CartShelf: %s", exc)
        return None
