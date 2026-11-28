"""Cart shell colour tests: tinting, finishes, and which colour a game gets."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import shells  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402


def grey_cart(w=60, h=80, level=128):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((level, level, level, 255))
    s.fill((level + 40, level + 40, level + 40, 255), (0, 0, w, 6))  # a highlight edge
    s.fill((0, 0, 0, 0), (w - 8, 0, 8, 8))                            # a notched corner
    return s


def fake_game(key="gb:Game.gb", system="gb"):
    return SimpleNamespace(key=key, system=SimpleNamespace(id=system), title="Game")


class TintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def test_hex_round_trip(self):
        self.assertEqual(shells.parse_hex("#6a48b8"), (106, 72, 184))
        self.assertEqual(shells.to_hex((106, 72, 184)), "#6a48b8")
        back = shells.parse_hex(shells.hsv_to_hex(*shells.hex_to_hsv("#2f6fd8")))
        self.assertTrue(all(abs(a - b) <= 3 for a, b in zip(back, (47, 111, 216))), back)  # whole-number HSV

    def test_tint_turns_mid_grey_into_the_colour_and_keeps_shape(self):
        out = shells.tint(grey_cart(level=100), (200, 50, 50))
        r, g, b, a = out.get_at((30, 40))
        self.assertTrue(abs(r - 200) < 30 and abs(g - 50) < 20 and abs(b - 50) < 20, (r, g, b))
        self.assertEqual(out.get_at((58, 2)).a, 0)                      # corner still cut
        self.assertGreater(sum(out.get_at((30, 2))[:3]), sum(out.get_at((30, 40))[:3]))  # highlight kept

    def test_dark_pictures_are_brightened_to_the_colour(self):
        out = shells.tint(grey_cart(level=50), (60, 160, 200))
        r, g, b, _ = out.get_at((30, 40))
        self.assertTrue(abs(g - 160) < 30, (r, g, b))

    def test_clear_is_see_through_and_glitter_sparkles(self):
        clear = shells.tint(grey_cart(), (100, 70, 180), "clear")
        self.assertLess(clear.get_at((2, 70)).a, 220)                   # at the edge; inside lies its board (#28)
        self.assertEqual(clear.get_at((30, 40)).a, 255)
        disc = shells.tint(grey_cart(), (100, 70, 180), "clear", media="disc")
        self.assertLess(disc.get_at((30, 40)).a, 220)
        glitter = shells.tint(grey_cart(), (40, 90, 200), "glitter", seed=1)
        solid = shells.tint(grey_cart(), (40, 90, 200), "solid")
        diff = sum(1 for x in range(60) for y in range(8, 80) if glitter.get_at((x, y)) != solid.get_at((x, y)))
        self.assertGreater(diff, 10)

    def test_label_colour_is_rich(self):
        label = pygame.Surface((10, 10))
        label.fill((180, 120, 110))
        r, g, b = shells.label_colour(label)
        self.assertGreater(r - b, 70)
        self.assertEqual(len(shells.label_colour(None, "Some Game")), 3)


class OpaqueTests(unittest.TestCase):
    """Nothing behind a solid or glitter cart shows through it (owner, 2026-11-23: a desk sticker did, on a Google TV)."""
    GOLD = (212, 160, 23)

    def setUp(self):
        self.was = shells._alpha_kept[0]
        shells._alpha_kept[0] = None
        shells.SHELLS.clear()

    def tearDown(self):
        shells._alpha_kept[0] = self.was
        shells.SHELLS.clear()

    @staticmethod
    def bad_grey(img, real=shells._grey):
        """As that TV's pygame: every second pixel's alpha becomes its brightness."""
        out = real(img)
        for y in range(out.get_height()):
            for x in range(1, out.get_width(), 2):
                r, g, b, a = out.get_at((x, y))
                out.set_at((x, y), (r, g, b, min(a, r)))
        return out

    def leak(self, media, finish):
        """The most that a black or white desk changes a pixel where the cart itself is whole."""
        from cartshelf import art
        shells.SHELLS.clear()
        label = pygame.Surface((20, 20))
        whole = art.render_media(media, label, "T", "t", 90)
        cart = art.render_media(media, label, "T", "t", 90, (self.GOLD, finish))
        seen = []
        for desk in ((0, 0, 0), (255, 255, 255)):
            s = pygame.Surface(cart.get_size())
            s.fill(desk)
            s.blit(cart, (0, 0))
            seen.append(s)
        w, h = cart.get_size()
        return max(abs(seen[0].get_at((x, y))[k] - seen[1].get_at((x, y))[k]) for y in range(0, h, 2) for x in range(w)
                   if whole.get_at((x, y)).a >= 250 for k in range(3))

    def test_every_cart(self):
        from cartshelf.art import MEDIA
        for media in MEDIA:
            self.assertLessEqual(self.leak(media, "glitter"), 8, media)        # (soft edges; the body is 0)
            self.assertLessEqual(self.leak(media, "solid"), 8, media)        # (a smooth resize's 253 of 255)
        self.assertGreater(self.leak("nes", "clear"), 40)

    def test_a_pygame_that_spoils_the_alpha(self):
        from unittest import mock
        good = {f: self.alphas(f) for f in ("solid", "glitter", "clear")}
        with mock.patch.object(shells, "_grey", self.bad_grey):
            shells._alpha_kept[0] = None
            with self.assertLogs("cartshelf.shells", "WARNING"):
                self.assertFalse(shells.alpha_kept())
            for media in ("nes", "gba", "disc"):
                for finish in ("solid", "glitter"):
                    self.assertLessEqual(self.leak(media, finish), 8, (media, finish))
            for finish, want in good.items():
                got = self.alphas(finish)
                self.assertLessEqual(max(abs(a - b) for a, b in zip(got, want)), 2, finish)
            self.assertGreater(self.leak("nes", "clear"), 40)

    def alphas(self, finish):
        img = pygame.Surface((32, 8), pygame.SRCALPHA)
        for x in range(32):
            for y in range(8):
                img.set_at((x, y), (40 + 6 * x, 90, 30 + 20 * y, 255 if x > 4 else 60 * x))
        return list(pygame.image.tobytes(shells.tint(img, self.GOLD, finish), "RGBA")[3::4])

    def test_here_nothing_is_put_back(self):
        from unittest import mock
        self.assertTrue(shells.alpha_kept())
        with mock.patch.object(shells, "with_alpha", side_effect=AssertionError):
            self.alphas("solid")
            self.alphas("clear")


class ResolveTests(unittest.TestCase):
    def test_game_beats_system_beats_original(self):
        t = Theme()
        game = fake_game()
        self.assertEqual(shells.resolve(t, game), ("original", "solid"))
        t.cart_systems["gb"] = {"colour": "#111111", "finish": "clear"}
        self.assertEqual(shells.resolve(t, game), ("#111111", "clear"))
        t.cart_games[game.key] = {"colour": "#222222"}
        self.assertEqual(shells.resolve(t, game), ("#222222", "clear"))  # finish still from system

    def test_presets_keep_cart_colours(self):
        t = Theme()
        t.cart_systems["gba"] = {"colour": "label"}
        t.apply_preset("arcade")
        self.assertEqual(t.cart_systems, {"gba": {"colour": "label"}})


if __name__ == "__main__":
    unittest.main()
