"""The 3D room's game shadows (room.py): batched blits draw the same pixels as one game after another, a faded game's kept
pieces come back unfaded, and a game off the screen adds nothing."""
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import room  # noqa: E402


def cart(w=120, h=80, colour=(200, 60, 60)):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, (*colour, 255), s.get_rect(), border_radius=10)
    return s


class Shadows(unittest.TestCase):
    def setUp(self):
        pygame.init()
        room.forget()

    def canvas(self):
        c = pygame.Surface((720, 480))
        c.fill((150, 170, 190))
        return c

    def test_batched_same_as_one_by_one(self):
        games = [(cart(), ("gba", False, 150), 200, 0.0, 1.0), (cart(140, 90), ("snes", False, 156), 330, 3.0, 0.6),
                 (cart(), ("gba", False, 150), 460, 0.0, 1.0)]
        a, b = self.canvas(), self.canvas()
        for surf, key, x, lift, alpha in games:
            room.shadow(a, surf, key, x, lift, alpha=alpha, mirror=(key, x))
        wall, floor = [], []
        for surf, key, x, lift, alpha in games:
            room.shadow(b, surf, key, x, lift, alpha=alpha, mirror=(key, x), out=(wall, floor))
        room._flush(b, wall, floor, room._px()[2])
        self.assertEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB"))
        self.assertTrue(floor)                                       # foot lines and reflections were drawn

    def test_a_faded_game_leaves_its_pieces_as_they_were(self):
        surf = cart()
        c = self.canvas()
        room.shadow(c, surf, ("gba", False, 150), 300, 0.0, alpha=0.4)
        pieces = room._shadow(surf, ("gba", False, 150), None)[3]
        self.assertTrue(all(p.get_alpha() in (None, 255) for p, _ in pieces))

    def test_off_the_screen_adds_nothing(self):
        wall, floor = [], []
        room.shadow(self.canvas(), cart(), ("gba", False, 150), -400, 0.0, out=(wall, floor))
        room.shadow(self.canvas(), cart(), ("gba", False, 150), 1200, 0.0, out=(wall, floor))
        self.assertEqual((wall, floor), ([], []))

    def test_pieces_have_no_empty_margins(self):
        for p, _ in room._shadow(cart(), ("gba", False, 150), None)[3]:
            self.assertEqual(p.get_bounding_rect(1).size, p.get_size())

    def test_a_kept_plan_does_not_hold_the_picture(self):
        """art lets go of pictures by its memory limit and before a game: the shadows' fast path must not keep them."""
        import gc
        import weakref
        from types import SimpleNamespace as NS
        from unittest import mock
        surf = cart()
        art = NS(scaled={("g", 80, False): surf}, rest_size=lambda m, dim, real: 80, get=None)
        game = NS(key="g", system=NS(media="gba"))
        st = {"alpha": 1.0, "h": 80, "zoom": 1.0, "dim": False, "lift": 0.0, "x": 300}
        with mock.patch("cartshelf.shells.resolve", return_value=("original", "solid")):
            for _ in range(2):                                       # looked up, then the fast path
                room.games(NS(art=art, theme=None), self.canvas(), [(0, game, "cart", st)], room.P(room.FLOOR))
        self.assertTrue(room._plans)
        gone = weakref.ref(surf)
        art.scaled.clear()
        del surf
        gc.collect()
        self.assertIsNone(gone())

    def test_a_borrowed_shadow_stands_against_the_game(self):
        """The shelf moving: a shadow made for a bigger or smaller game starts at this game's own right side, never beside it."""
        for made in ((200, 134), (90, 60)):
            got = room._shadow(cart(*made), "k%d" % made[0], None)
            wall = []
            room._emit(self.canvas(), cart(), got, 300, 0.0, 1.0, 0, False, False, (wall, []), size=(120, 80))
            sides = [x + p.get_width() for p, (x, y), _ in wall]
            starts = [x for p, (x, y), _ in wall if x > 300]
            self.assertAlmostEqual(min(starts), 360, delta=1.5)
            self.assertLess(max(sides), 360 + room.P(room.DX) + room.P(room.SOFT * 3) + 2)


class Consoles(unittest.TestCase):
    """The Systems page: SP 6 t1 (2026-12-22) made a new shadow for every size a console passed through, on every step."""

    def setUp(self):
        pygame.init()
        room.forget()
        from cartshelf.consoles import ConsoleCache
        self.cache = ConsoleCache()
        for sid in ("a", "b"):
            self.cache.base[sid] = cart(300, 200)
        self.made = []
        real = room.blur
        room.blur = lambda *a: self.made.append(a) or real(*a)
        self.addCleanup(setattr, room, "blur", real)

    def move(self, steps, still=True):
        c = pygame.Surface((720, 480))
        for n in range(steps + 1):
            p = n / steps
            items = [(p, 300 - 200 * p, self.cache.get_exact("a", room.console_rests((160 - 61 * p,))[0], p > .5), 16 * (1 - p), 0),
                     (1 - p, 500 - 200 * p, self.cache.get_exact("b", room.console_rests((99 + 61 * p,))[0], p < .5), 16 * p, 1)]
            room.consoles(c, self.cache, items, lambda i: "ab"[i], lambda i: room.console_rests((160, 99)), still)

    def test_moving_makes_a_shadow_per_rest_size_only(self):
        self.move(20)
        self.assertLessEqual(len(self.made), 2 * 2 * 2)              # 2 consoles, 2 rest sizes, the shadow and the foot line
        self.made.clear()
        self.move(20)
        self.assertEqual(self.made, [])

    def test_the_page_changing_size_makes_none_a_frame(self):
        self.move(20, still=False)
        self.assertLessEqual(len(self.made), 2 * 2)

    def test_warmed_ones_are_ready(self):
        for sid in "ab":
            for h, beside in ((160, False), (99, True)):
                room.warm_console(self.cache, sid, h, beside)
        self.made.clear()
        self.move(20)
        self.assertEqual(self.made, [])

    def test_a_new_icon_gets_its_own_shadow(self):
        self.move(4)
        self.made.clear()
        self.cache.forget("a")
        self.cache.base["a"] = cart(300, 200)
        self.move(4)
        self.assertTrue(self.made)


if __name__ == "__main__":
    unittest.main()
