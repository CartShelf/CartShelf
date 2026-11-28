"""Quick switcher (switcher.py logic + switcher_look.py drawing; owner 2026-11-22: look B, hold START 0.5 s, 6 games)."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import pointer, scale, switcher, switcher_look, systems  # noqa: E402


def setUpModule():
    pygame.init()


def game(i, sid="snes", title=None):
    return NS(key=f"{sid}:G{i}.rom", title=title or f"Game {i}", system=systems.BY_ID[sid])


def state(recents=(), plays=None, hidden=()):
    return NS(recents=list(recents), plays=plays or {}, is_hidden=lambda k: k in hidden)


def library(n=10):
    return {g.key: g for g in (game(i) for i in range(n))}


class Entries(unittest.TestCase):
    def test_recents_order_cap_and_stats(self):
        lib = library()
        st = state([f"snes:G{i}.rom" for i in range(9)], {"snes:G0.rom": {"n": 3, "secs": 600, "last": 5}})
        e = switcher.build_entries(st, lib)
        self.assertEqual([x.game.key for x in e], [f"snes:G{i}.rom" for i in range(6)])
        self.assertEqual((e[0].secs, e[0].plays, e[0].last), (600, 3, 5))
        self.assertEqual((e[1].secs, e[1].plays), (0, 0))
        self.assertEqual(len(switcher.build_entries(st, lib, n=3)), 3)

    def test_hidden_missing_and_duplicates_left_out(self):
        lib = library(3)
        st = state(["snes:G0.rom", "snes:gone.rom", "snes:G1.rom", "snes:G0.rom", "snes:G2.rom"], hidden=("snes:G1.rom",))
        self.assertEqual([x.game.key for x in switcher.build_entries(st, lib)], ["snes:G0.rom", "snes:G2.rom"])

    def test_falls_back_to_plays_by_last(self):
        lib = library(3)
        plays = {"snes:G0.rom": {"n": 1, "last": 10}, "snes:G1.rom": {"n": 1, "last": 30}, "snes:G2.rom": {"n": 1, "last": 20},
                 "snes:G9.rom": "junk"}
        e = switcher.build_entries(state([], plays), lib)
        self.assertEqual([x.game.key for x in e], ["snes:G1.rom", "snes:G2.rom", "snes:G0.rom"])

    def test_nothing(self):
        self.assertEqual(switcher.build_entries(state(), library()), [])
        self.assertEqual(switcher.build_entries(NS(recents=None, plays=None, is_hidden=lambda k: False), {}), [])


class Navigation(unittest.TestCase):
    def sw(self, n=4):
        return switcher.Switcher(switcher.build_entries(state([f"snes:G{i}.rom" for i in range(n)]), library()))

    def test_starts_on_the_last_game_and_clamps(self):
        s = self.sw()
        self.assertEqual(s.index, 0)
        s.handle("left")
        self.assertEqual(s.index, 0)
        for _ in range(9):
            s.handle("right")
        self.assertEqual(s.index, 3)

    def test_actions(self):
        s = self.sw()
        s.handle("right")
        self.assertEqual(s.handle("a"), ("play", s.entries[1].game))
        for a in ("b", "start", "select"):
            self.assertEqual(s.handle(a), "close")
        self.assertIsNone(s.handle("up"))
        self.assertEqual(switcher.Switcher([]).handle("a"), "close")

    def test_pointer(self):
        s = self.sw()
        self.assertIsNone(s.pointer("switcher", 2))
        self.assertEqual(s.index, 2)
        self.assertEqual(s.pointer("switcher", 2), ("play", s.entries[2].game))
        self.assertEqual(s.pointer("switcher-out"), "close")
        self.assertIsNone(s.pointer("switcher", 99))
        self.assertIsNone(s.pointer("switcher", "x"))
        self.assertEqual(s.index, 2)

    def test_wheel_and_swipe(self):
        s = self.sw()
        s.wheel(-1)
        s.wheel(-1)
        self.assertEqual(s.index, 2)
        s.wheel(1)
        self.assertEqual(s.index, 1)
        s.swipe(-200)                 # two cards to the next
        self.assertEqual(s.index, 3)
        s.swipe(-30)                  # under a step: nothing
        self.assertEqual(s.index, 3)
        s.swipe(1000)
        self.assertEqual(s.index, 0)

    def test_easing_reaches_the_index(self):
        s = self.sw()
        s.handle("right")
        s.handle("right")
        for _ in range(120):
            s.update(1 / 60)
        self.assertEqual(s.pos, 2.0)
        s.update(0)                    # dt 0 never moves backwards or blows up
        self.assertEqual(s.pos, 2.0)


class Trigger(unittest.TestCase):
    def test_tap(self):
        h = switcher.StartHold()
        h.press(10.0)
        self.assertIsNone(h.update(10.2))
        self.assertEqual(h.release(10.3), "tap")
        self.assertFalse(h.down)

    def test_hold_opens_once_and_the_release_is_silent(self):
        h = switcher.StartHold()
        h.press(10.0)
        self.assertIsNone(h.update(10.49))
        self.assertEqual(h.update(10.5), "open")
        self.assertIsNone(h.update(10.6))
        self.assertIsNone(h.release(10.7))

    def test_release_without_a_frame_in_between(self):
        h = switcher.StartHold()
        h.press(0)
        self.assertIsNone(h.release(0.8))            # held long but update never ran: still not a tap
        self.assertIsNone(h.release(0.9))            # no press: nothing

    def test_progress_and_cancel(self):
        h = switcher.StartHold()
        self.assertEqual(h.progress(5), 0.0)
        h.press(5.0)
        self.assertEqual(h.progress(5.05), 0.0)       # a tap shows no ring
        self.assertAlmostEqual(h.progress(5.31), 0.5, places=1)
        self.assertEqual(h.progress(9), 1.0)
        h.cancel()
        self.assertFalse(h.down)

    def test_second_press_while_down_is_ignored(self):
        h = switcher.StartHold()
        h.press(1.0)
        h.press(1.4)
        self.assertEqual(h.update(1.5), "open")

    def test_edge_swipe(self):
        self.assertTrue(switcher.edge_swipe(715, 600, 720))
        self.assertFalse(switcher.edge_swipe(715, 700, 720))      # too short
        self.assertFalse(switcher.edge_swipe(500, 300, 720))      # not from the edge
        self.assertFalse(switcher.edge_swipe(715, 600, 0))


def canvas(w=720, h=480):
    s = pygame.Surface((w, h))
    s.fill((60, 42, 28))
    return s


def entries(n=6, **kw):
    return switcher.build_entries(state([f"snes:G{i}.rom" for i in range(n)],
                                        {"snes:G0.rom": {"n": 4, "secs": 80000, "last": 100}}), library(), **kw)


def fake_cart(g, h):
    s = pygame.Surface((int(h * 1.04), int(h)), pygame.SRCALPHA)
    pygame.draw.rect(s, (170, 170, 190), s.get_rect(), border_radius=6)
    return s


class Look(unittest.TestCase):
    def setUp(self):
        if not pygame.font.get_init():
            pygame.init()
        from cartshelf import art
        art.reset_fonts()
        switcher_look.clear()
        pointer.enable(False)
        scale.set_scale(1.0)

    def tearDown(self):
        pointer.enable(False)
        scale.set_scale(1.0)
        switcher_look.clear()

    def test_draws_at_both_sizes_and_changes_the_canvas(self):
        for k, size in ((1.0, (720, 480)), (1.5, (1280, 720))):
            scale.set_scale(k)
            switcher_look.clear()
            c = canvas(*size)
            before = pygame.image.tobytes(c, "RGB")
            switcher_look.draw(c, switcher.Switcher(entries()), fake_cart)
            self.assertNotEqual(pygame.image.tobytes(c, "RGB"), before)
            # the centre cart is drawn at full strength, so its body colour shows left of the middle (right of its label gap)
            hit = any(c.get_at((x, int(size[1] * 0.45)))[:3] == (170, 170, 190) for x in range(size[0] // 2 - 40, size[0] // 2 + 40))
            self.assertTrue(hit)

    def test_works_without_a_cart_getter_and_with_a_failing_one(self):
        sw = switcher.Switcher(entries(2))
        switcher_look.draw(canvas(), sw, None)
        switcher_look.clear()

        def boom(g, h):
            raise RuntimeError("no picture")
        switcher_look.draw(canvas(), sw, boom)

    def test_empty_state(self):
        c = canvas()
        before = pygame.image.tobytes(c, "RGB")
        switcher_look.draw(c, switcher.Switcher([]), fake_cart)
        self.assertNotEqual(pygame.image.tobytes(c, "RGB"), before)

    def test_every_position_while_sliding(self):
        sw = switcher.Switcher(entries())
        for pos in (0.0, 0.3, 1.0, 2.5, 4.9, 5.0):
            sw.pos = pos
            sw.index = min(5, int(round(pos)))
            switcher_look.draw(canvas(), sw, fake_cart)

    def test_long_title_stays_inside(self):
        e = entries(1)
        e[0].game.title = "A very very long game title " * 10
        c = canvas()
        switcher_look.draw(c, switcher.Switcher(e), fake_cart)
        veil = c.get_at((719, 340))[:3]
        self.assertEqual(c.get_at((0, 340))[:3], veil)

    def test_info_line(self):
        e = entries(2)
        self.assertIn("22 h 13 min played", switcher_look.info_line(e[0]))
        self.assertTrue(switcher_look.info_line(e[0]).startswith("SNES"))
        self.assertEqual(switcher_look.info_line(e[1]), "SNES")
        self.assertIn("once", switcher_look.info_line(switcher.Entry(e[1].game, 0, 1, 0)))
        self.assertIn("3 times", switcher_look.info_line(switcher.Entry(e[1].game, 0, 3, 0)))

    def test_pointer_hits_only_when_on(self):
        sw = switcher.Switcher(entries())
        pointer.enable(False)
        switcher_look.draw(canvas(), sw, fake_cart)
        self.assertEqual(pointer._hits, [])
        pointer.enable(True)
        try:
            switcher_look.draw(canvas(), sw, fake_cart)
            kinds = [k for _, k, _ in pointer._hits]
            self.assertEqual(kinds[0], "switcher-out")
            self.assertGreaterEqual(kinds.count("switcher"), 3)
            centre = [r for r, k, a in pointer._hits if k == "switcher" and a == 0][0]
            pointer.begin_frame()
            found = pointer.at(centre.center)
            self.assertEqual((found[1], found[2]), ("switcher", 0))
            self.assertEqual(pointer.at((2, 470))[1], "switcher-out")
        finally:
            pointer.enable(False)

    def test_ring_and_chip(self):
        c = canvas()
        before = pygame.image.tobytes(c, "RGB")
        switcher_look.draw_hold_ring(c, 0)
        self.assertEqual(pygame.image.tobytes(c, "RGB"), before)
        switcher_look.draw_hold_ring(c, 0.6)
        self.assertNotEqual(pygame.image.tobytes(c, "RGB"), before)
        pointer.enable(True)
        try:
            switcher_look.draw_chip(c)
            self.assertEqual(pointer._hits[-1][1], "switcher-chip")
            self.assertTrue(switcher_look.chip_rect(720).right <= 720)
        finally:
            pointer.enable(False)


if __name__ == "__main__":
    unittest.main()
