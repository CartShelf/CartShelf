"""The 3D room's game shadows (room.py): batched blits draw the same pixels as one game after another, a faded game's kept
pieces come back unfaded, and a game off the screen adds nothing."""
import os
import threading
import time
import unittest
from unittest import mock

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
            starts = [x for p, (x, y), _ in wall if x > 340]
            self.assertAlmostEqual(min(starts), 360, delta=20)          # (20: round corners, and under the game's edge)
            self.assertLess(max(sides), 360 + room.P(room.DX) + room.P(room.SOFT * 3) + 2)

    def disc(self, d=160):
        s = pygame.Surface((d, d), pygame.SRCALPHA)
        pygame.draw.circle(s, (200, 60, 60, 255), (d / 2, d / 2), d / 2)
        return s

    def dark_beside(self, c, right, foot, d, start=-30):
        """Where the wall is darkened just outside a disc's lower right edge, going round it."""
        import math
        cx, cy, out = right - d / 2, foot - d / 2, []
        for deg in range(start, 46, 5):
            a = math.radians(deg)
            x, y = round(cx + (d / 2 + 4) * math.cos(a)), round(cy + (d / 2 + 4) * math.sin(a))
            if y < room.P(room.BACK) - 1:
                out.append(sum(c.get_at((x, y))[:3]) < 150 + 170 + 190 - 20)
        return out

    def test_a_round_shadow_has_no_straight_edge(self):
        """0.9.18 kept only the shadow outside the game's box: a disc's ended in a straight line (phone build thread, 2026-12-22)."""
        c, disc = self.canvas(), self.disc()
        room.shadow(c, disc, ("disc", False, 100), 300, 0.0, mirror=False)
        dark = self.dark_beside(c, 380, room.P(room.FLOOR), 160)
        self.assertGreater(len(dark), 8)
        self.assertTrue(all(dark), dark)

    def test_a_round_borrowed_shadow_too(self):
        got, small = room._shadow(self.disc(240), "d", None), self.disc(160)
        c, wall, floor = self.canvas(), [], []
        room._emit(c, small, got, 300, 0.0, 1.0, 0, False, False, (wall, floor), size=(160, 160))
        room._flush(c, wall, [], room._px()[2])
        dark = self.dark_beside(c, 380, room.P(room.FLOOR), 160, -20)      # (a bigger disc's edge is flatter: thin right at the top)
        self.assertTrue(all(dark), dark)

    def test_a_turned_game_has_no_light_stripe_beside_it(self):
        """A side cart stands turned, so narrower than its box: the wall there is in its shadow too (0.9.19 thread, 2026-12-22)."""
        for w, h in ((130, 160), (240, 200), (90, 60)):
            c = self.canvas()
            room.shadow(c, cart(w, h), ("turned", w), 300, 0.0, mirror=False)
            y = room.P(room.FLOOR) - h // 3
            row = [sum(c.get_at((x, y))[:3]) for x in range(300 + w // 2 - int(w * .062), 300 + w // 2 + 4)]
            self.assertLess(max(row), 150 + 170 + 190 - 40, (w, h, row))

    def test_a_shadow_is_drawn_once_everywhere(self):
        """The kept parts never lie over each other (a see-through part twice is a darker patch), and none is missing beside
        the game. (Under its foot none is kept: the shelf hides that.)"""
        for surf in (cart(), self.disc(), cart(150, 220)):
            whole = []
            with mock.patch.object(room, "_sides", side_effect=lambda *a, real=room._sides: whole.append(a) or real(*a)), \
                    mock.patch.object(room, "blur", side_effect=lambda s, r, real=room.blur: blurred.append(real(s, r)) or blurred[-1]):
                blurred = []
                _, pad, _, pieces = room._shadow(surf, surf.get_size(), None)
            whole = blurred[0]                                       # (the wall's shadow before it is cut; the second: the foot line)
            seen = pygame.Surface(whole.get_size(), pygame.SRCALPHA)
            for p, at in pieces:
                self.assertEqual(pygame.mask.from_surface(seen, 0).overlap_area(pygame.mask.Mask(p.get_size(), fill=True), at), 0)
                seen.fill((255, 255, 255, 255), (at, p.get_size()))
            hidden = pygame.mask.from_surface(surf, 127)
            left = pygame.mask.from_surface(whole, 1)
            left.erase(hidden, (pad - room.P(room.DX), pad - room.P(room.DZ)))
            left.erase(pygame.mask.from_surface(seen, 0), (0, 0))
            foot = pad - room.P(room.DZ) + surf.get_height()
            left.erase(pygame.mask.Mask((whole.get_width(), whole.get_height()), fill=True), (0, foot))
            self.assertEqual(left.count(), 0)

    def many(self, n):
        """(warm_steps' two lists for `n` games whose pictures all have another shape, their (picture, name)s)."""
        class Game:
            def __init__(self, i):
                self.key = i
                self.surf = cart(60 + i, 40)
        shown = [Game(i) for i in range(n)]
        with mock.patch.object(room, "_outline_of", side_effect=lambda theme, g, surf: ((g.key,), None)):
            now, later = room.warm_steps(mock.Mock(), [(g, g.surf) for g in shown], {g.key for g in shown if g.key < 150})
        return now, later, [(g.surf, (g.key,)) for g in shown]

    def test_a_long_shelf_of_pictures_makes_no_shadow_while_it_moves(self):
        # 66 ports, each picture another shape: those past the first 80 were made in the middle of a scroll (SP 6 2026-12-23)
        now, later, shown = self.many(200)
        self.assertEqual((len(now), len(later)), (room.AHEAD, 150 - room.AHEAD))       # (other shelves': only behind the loading screen)
        for job in now:
            job()
        room.make_ahead(later)
        end = time.monotonic() + 20
        while time.monotonic() < end and any(t.name == "shadows" for t in threading.enumerate()):
            for surf, key in shown[:40]:                                               # (the shelf is used meanwhile)
                room.shadow(self.canvas(), surf, key, 300, 0.0, mirror=False)
        with mock.patch.object(room, "blur", side_effect=AssertionError("a shadow made while the shelf moves")):
            for surf, key in shown[:150]:
                room.shadow(self.canvas(), surf, key, 300, 0.0, mirror=False)

    def test_a_game_about_to_rest_uses_the_picture_it_rests_with(self):
        # up to 4 px off its rest height it was asked for at its own height: another picture, and a shadow made for that one
        # (SP 6 2026-12-23: 20 to 50 ms in the middle of a scroll, on the Ports shelf)
        asked = []

        class Art:
            scaled = {}

            def rest_size(self, media, dim, real):
                return 166.0 if dim else 254.0

            def get(self, g, want, dim=False, real=False):
                asked.append(want)
                return cart(120, max(8, int(round(want / 4)) * 4))
        r, g = mock.Mock(art=Art()), mock.Mock(key="g")
        with mock.patch.object(room, "_outline_of", return_value=(("g",), None)):
            for h in [x / 2 for x in range(320, 344)] + [x / 2 for x in range(496, 520)]:
                room.games(r, self.canvas(), [(0, g, "port", dict(alpha=1.0, h=h, zoom=1.0, lift=0.0, x=300, dim=h < 200))], 400)
        self.assertEqual(set(asked), {166.0, 254.0})
        self.assertEqual(len(room._shadows), 2)

    def test_the_shadow_thread_ends_with_a_new_theme_or_a_game(self):
        ran = []
        room.make_ahead([lambda: (ran.append(1), room.forget())] + [lambda: ran.append(2)] * 50)
        for t in [t for t in threading.enumerate() if t.name == "shadows"]:
            t.join(5)
        self.assertEqual(ran, [1])

    def test_the_shadow_not_asked_for_longest_goes_first(self):
        with mock.patch.object(room, "SHADOWS", 3):
            surfs = [cart(60 + i, 40) for i in range(4)]
            for i in (0, 1, 2, 0, 3):
                room.shadow(self.canvas(), surfs[i], i, 300, 0.0, mirror=False)
        self.assertEqual([k[0] for k in room._shadows], [2, 0, 3])
        self.assertFalse(room._biggest[1, None])

    def test_a_lifted_game_has_its_shadow_under_it(self):
        c, surf = self.canvas(), cart()
        room.shadow(c, surf, "up", 300, room.P(30), mirror=False)
        x, y = 300, room.P(room.FLOOR - 30) + room.P(4)
        self.assertLess(sum(c.get_at((x, y))[:3]), 150 + 170 + 190 - 40)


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
