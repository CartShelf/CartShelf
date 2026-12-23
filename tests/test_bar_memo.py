"""The bottom bar's two halves are put back in one copy when drawn again with the same pictures over the same pixels (bars.Memo;
owner-approved 2026-12-04). It must give exactly the pixels the layers give, every time: each thing the bar is made of is changed
once here and the result compared, pixel for pixel, with the bar drawn without the memo."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import art, bars, slot_door  # noqa: E402


def pixels(s) -> bytes:
    return pygame.image.tobytes(s, "RGB")


def ground(size=(720, 480), seed=0) -> pygame.Surface:
    """Something busy under the bar (a background, carts), so a wrong copy shows."""
    s = pygame.Surface(size)
    for i in range(48):
        k = (i * 37 + seed * 11) % 255
        s.fill((k, 255 - k, (k * 7) % 255), ((i * 53) % size[0], (i * 29 + 300) % size[1], 90, 40))
    return s


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for sid, ext in (("gba", "gba"), ("psx", "cue"), ("snes", "sfc")):
            (d / "roms" / sid).mkdir(parents=True)
            (d / "roms" / sid / f"Game.{ext}").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.app = App(load_config(str(d / "roms"), str(d / "data"), dry_run=True, windowed=True), headless=True)
        self.r, self.theme = self.app.renderer, self.app.theme
        self.theme.bar_style = "system"
        for name in ("BACK", "FRONT"):
            p = mock.patch.object(bars, name, bars.Memo())
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(bars, "MEMO", [True])
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self.app.renderer.art.stop(5)
        pygame.quit()
        self.tmp.cleanup()

    def back(self, c, sid="gba", **kw):
        bars.draw_bar_back(c, self.theme, kw.pop("y_off", 0), sid, **kw)

    def front(self, c, sid="gba", level=57, charging=False, **kw):
        bars.draw_bar_front(c, self.r, self.theme, level, charging, system_id=sid, **kw)

    @staticmethod
    def reference(draw, under) -> bytes:
        """Drawn without the memo (the memos under test stay as they are)."""
        ref = under.copy()
        with mock.patch.object(bars, "MEMO", [False]), mock.patch.object(bars, "BACK", bars.Memo()), \
                mock.patch.object(bars, "FRONT", bars.Memo()):
            draw(ref)
        return pixels(ref)

    def check(self, draw, under=None) -> bool:
        """Draw over a copy of `under` with the memo and without it: the same pixels. True = the memo put it back."""
        under = under or ground()
        ref = self.reference(draw, under)
        got = under.copy()
        hits = bars.BACK.hits + bars.FRONT.hits
        draw(got)
        self.assertTrue(pixels(got) == ref, "not the pixels the layers give")
        return bars.BACK.hits + bars.FRONT.hits > hits

    def changed(self, draw, change, under=None):
        """Put back while nothing changes; after `change` (which changes the bar's picture, or this test would prove
        nothing) the new picture, pixel for pixel, and put back again after that."""
        under = under or ground()
        self.check(draw, under)
        self.assertTrue(self.check(draw, under))
        before = self.reference(draw, under)
        change()
        self.assertTrue(self.reference(draw, under) != before, "the change doesn't show in the bar")
        self.assertFalse(self.check(draw, under), "put back after a change")
        self.assertTrue(self.check(draw, under))

    def fresh(self):
        bars.BACK, bars.FRONT = bars.Memo(), bars.Memo()           # (put back by setUp's patches)


class SameTests(Base):
    def test_both_halves_put_back(self):
        for draw in (self.back, self.front):
            self.assertFalse(self.check(draw))
            self.assertTrue(self.check(draw))
            self.assertTrue(self.check(draw))

    def test_every_bar_style_and_console(self):
        for style in ("system", "bay_dark", "bay_light", "charcoal"):
            self.theme.bar_style = style
            for sid in ("gba", "psx", "snes", "n64", "megadrive", "nes", "ps2", None):
                with self.subTest(style=style, sid=sid):
                    self.fresh()
                    layered = bars.bar_layers(self.theme, sid) is not None
                    for draw in ((lambda c: self.back(c, sid)) if layered else None, lambda c: self.front(c, sid)):
                        if draw is None:                   # a drawn bar (charcoal ...) has no back half: nothing to keep
                            self.assertFalse(self.check(lambda c: self.back(c, sid)))
                            self.assertIsNone(bars.BACK.out)
                            continue
                        self.assertFalse(self.check(draw))
                        self.assertTrue(self.check(draw))

    def test_what_is_far_from_the_bar_doesnt_matter(self):
        under = ground()
        self.check(self.front, under)
        under.fill((1, 2, 3), (0, 0, 720, 100))            # the header, the carts above: not under the bar
        self.assertTrue(self.check(self.front, under))

    def test_reading_the_pixels_under_it(self):
        """Whole rows from the canvas's memory, a part of a row converted; either way every pixel counts and the canvas
        isn't left locked (a locked canvas can't be drawn on)."""
        for rect in (pygame.Rect(0, 400, 720, 80), pygame.Rect(5, 400, 30, 20)):
            c = ground()
            a = bars._pixels(c, rect)
            self.assertFalse(c.get_locked())
            c.set_at((rect.right - 1, rect.bottom - 1), (1, 2, 3))
            self.assertNotEqual(bars._pixels(c, rect), a)
            c.set_at((rect.right - 1, rect.bottom - 1), ground().get_at((rect.right - 1, rect.bottom - 1)))
            self.assertEqual(bars._pixels(c, rect), a)
            c.set_at((rect.x, rect.y - 1), (1, 2, 3))             # (just outside it)
            self.assertEqual(bars._pixels(c, rect), a)
            c.fill((0, 0, 0), (0, 0, 2, 2))
            self.assertFalse(c.get_locked())

    def test_the_memo_holds_its_pictures(self):
        """(Compared by identity: held, a picture's id can't be given to a new one.)"""
        self.check(self.front)
        parts = [p for p, _, _ in bars.bar_layers(self.theme, "gba", W=720).parts("front")]
        held = [s for s, _, _ in bars.FRONT.key[0]]
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(any(s is p for s in held) for p in parts))


class ChangeTests(Base):
    def under_changed(self, draw, change, under):
        """Any pixel under a half changed: drawn again (whether or not it shows through), and right."""
        self.check(draw, under)
        self.assertTrue(self.check(draw, under))
        change()
        self.assertFalse(self.check(draw, under), "put back over other pixels")
        self.assertTrue(self.check(draw, under))

    def test_the_pixels_under_it(self):
        """A cart in the slot, the background, desk stickers, a video behind: whatever was drawn under the bar."""
        for k, draw in enumerate((self.back, self.front)):
            self.fresh()
            under = ground(seed=k)
            self.under_changed(draw, lambda: under.fill((200, 10 + k, 10), (300, 440, 20, 20)), under)

    def test_a_cart_in_the_opening_shows(self):
        """(The front's opening shows what is under it: there a change is seen, and drawn.)"""
        under = ground()
        layers = bars.bar_layers(self.theme, "gba", W=720)
        top = 480 - layers["front"].get_height()
        self.changed(self.front, lambda: under.fill((250, 250, 0), (340, top, 40, 12)), under)

    def test_a_single_pixel_under_it(self):
        for k, draw in enumerate((self.back, self.front)):
            self.fresh()
            under = ground()
            self.under_changed(draw, lambda: under.set_at((5 + k, 479), (9, 9, 9)), under)

    def test_the_clock_minute(self):
        now = ["12:00"]
        with mock.patch.object(type(self.r), "clock_text", lambda r: now[0]):
            self.changed(self.front, lambda: now.__setitem__(0, "12:01"))

    def test_the_battery_level_and_charging(self):
        state = {"level": 57, "charging": False}

        def draw(c):
            self.front(c, **state)
        self.changed(draw, lambda: state.update(level=56))
        self.changed(draw, lambda: state.update(charging=True))
        self.changed(draw, lambda: state.update(level=None))

    def test_the_bar_style(self):
        for draw in (self.back, self.front):
            self.fresh()
            self.theme.bar_style = "system"
            self.changed(draw, lambda: setattr(self.theme, "bar_style", "bay_light"))
        self.changed(self.front, lambda: setattr(self.theme, "bar_style", "charcoal"))     # (a drawn bar: no back half)

    def test_a_drawn_bars_colour(self):
        self.theme.bar_style = "charcoal"
        self.changed(self.front, lambda: setattr(self.theme, "bar_style", "navy"))

    def test_a_console_colour(self):
        self.theme.console_systems = {}
        for draw in (self.back, self.front):
            self.fresh()
            self.theme.console_systems = {}
            self.changed(draw, lambda: setattr(self.theme, "console_systems", {"gba": {"colour": "#a02040"}}))
        self.theme.console_systems = {}

    def test_the_text_size(self):
        self.addCleanup(art.set_text_scale, 100)
        self.changed(self.front, lambda: art.set_text_scale(120))

    def test_the_opening_width(self):
        w = {"cart_w": 150}
        for draw in (lambda c: self.back(c, **w), lambda c: self.front(c, **w)):
            self.fresh()
            w["cart_w"] = 150
            self.changed(draw, lambda: w.update(cart_w=210))
        sw = {"slot_w": 150}
        self.changed(lambda c: self.front(c, **sw), lambda: sw.update(slot_w=180))

    def test_the_slot_door(self):
        """Its part behind the cart (a NES flap lifted far enough), its part in front (a SNES's opening, shut and open)."""
        for sid, half, steps in (("nes", self.back, (0.0, 1.0)), ("snes", self.front, (0.0, 0.5, 1.0))):
            self.fresh()
            door = {"door": (slot_door.KIND[sid], steps[0])}
            for o in steps[1:]:
                self.changed(lambda c: half(c, sid, **door), lambda: door.update(door=(slot_door.KIND[sid], o)))

    def test_the_bar_sliding_in(self):
        y = {"y_off": 20}
        for draw in (lambda c: self.back(c, **y), lambda c: self.front(c, y_off=y["y_off"])):
            self.fresh()
            y["y_off"] = 20
            self.changed(draw, lambda: y.update(y_off=10))

    def test_closed_and_quiet(self):
        kw = {}
        self.changed(lambda c: self.front(c, **kw), lambda: kw.update(closed=True))
        self.changed(lambda c: self.front(c, **kw), lambda: kw.update(quiet=True))

    def test_a_clip(self):
        clip = {"rect": None}

        def draw(c):
            c.set_clip(clip["rect"])
            self.front(c)
            c.set_clip(None)
        self.changed(draw, lambda: clip.update(rect=pygame.Rect(0, 0, 720, 450)))


class NeverKeptTests(Base):
    def test_a_cross_fade_to_another_console(self):
        for draw in (lambda c: self.back(c, fade_from=("psx", 0.5, None)),
                     lambda c: self.front(c, fade_from=("psx", 0.5, None))):
            self.assertFalse(self.check(draw))
            self.assertFalse(self.check(draw))

    def test_the_click_as_a_cart_seats(self):
        draw = lambda c: self.front(c, flash=0.6)                   # noqa: E731
        self.assertFalse(self.check(draw))
        self.assertFalse(self.check(draw))

    def test_a_canvas_with_its_own_alpha(self):
        under = pygame.Surface((720, 480), pygame.SRCALPHA)
        under.fill((10, 20, 30, 255))
        self.assertFalse(self.check(self.front, under))
        self.assertFalse(self.check(self.front, under))

    def test_switched_off(self):
        bars.MEMO[0] = False
        self.assertFalse(self.check(self.front))
        self.assertFalse(self.check(self.front))
        self.assertIsNone(bars.FRONT.out)

    def test_the_switch_reads_the_environment(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); from cartshelf import bars; print(bars.MEMO[0])"
        for value, want in (("off", "False"), ("", "True")):
            env = dict(os.environ, CARTSHELF_BAR_CACHE=value)
            got = subprocess.run([sys.executable, "-c", code, str(ROOT)], env=env, capture_output=True, text=True,
                                 timeout=60)
            self.assertEqual(got.stdout.strip(), want, got.stderr)


class AppTests(Base):
    def test_a_still_shelf_puts_the_bar_back(self):
        """Through the real frame: a shelf with the bar drawn twice is put back the second time, and looks the same."""
        app = self.app
        app.cfg.animations = False
        self.theme.bar_mode = "all"
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        app.shelf_label = None
        for _ in range(40):
            app.render()
        self.assertTrue(self.r.bar_visible(app))
        hits = bars.BACK.hits, bars.FRONT.hits
        app.render()
        first = pixels(app.canvas)
        app.render()
        self.assertGreater(bars.BACK.hits, hits[0])
        self.assertGreater(bars.FRONT.hits, hits[1])
        self.assertEqual(pixels(app.canvas), first)
        with mock.patch.object(bars, "MEMO", [False]), mock.patch.object(bars, "BACK", bars.Memo()), \
                mock.patch.object(bars, "FRONT", bars.Memo()):
            app.render()
        self.assertEqual(pixels(app.canvas), first)


if __name__ == "__main__":
    unittest.main()
