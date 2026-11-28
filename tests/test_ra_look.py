"""RetroAchievements visuals (ra_look.py): bar, chip, award marks, the account card; drawn headless."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import ra_look, scale  # noqa: E402


def setUpModule():
    pygame.init()


def fresh_pygame():
    """Another test module may have called pygame.quit(): start pygame again and drop fonts / texts made
    with the old one (art caches them)."""
    from cartshelf import art
    pygame.init()
    art.reset_fonts()
    ra_look.clear()


class Base(unittest.TestCase):
    def setUp(self):
        fresh_pygame()
        scale.set_scale(1.0)
        ra_look.clear()

    def tearDown(self):
        scale.set_scale(1.0)
        ra_look.clear()


def filled(surf, colour, y=None):
    """How many pixels of a row are (about) `colour`."""
    y = surf.get_height() // 2 if y is None else y
    n = 0
    for x in range(surf.get_width()):
        c = surf.get_at((x, y))
        if c.a > 200 and all(abs(c[i] - colour[i]) < 8 for i in range(3)):
            n += 1
    return n


class Progress(Base):
    def test_bar_fill_follows_the_fraction_and_award_colour(self):
        empty = ra_look.progress_bar(0, 40, "none", 100, 6)
        self.assertEqual(filled(empty, ra_look.BLUE), 0)
        half = ra_look.progress_bar(20, 40, "none", 100, 6)
        self.assertAlmostEqual(filled(half, ra_look.BLUE), 50, delta=3)
        full = ra_look.progress_bar(40, 40, "mastered", 100, 6)
        self.assertGreater(filled(full, ra_look.GOLD), 95)
        beaten = ra_look.progress_bar(10, 40, "beaten", 100, 6)
        self.assertAlmostEqual(filled(beaten, ra_look.GREEN), 25, delta=3)
        sliver = ra_look.progress_bar(1, 1000, "none", 100, 6)
        self.assertGreater(filled(sliver, ra_look.BLUE), 0)          # one achievement still shows

    def test_odd_numbers_never_overflow(self):
        for e, t in ((50, 40), (-3, 40), (5, 0), (0, 0)):
            bar = ra_look.progress_bar(e, t, "none", 80, 6)
            self.assertEqual(bar.get_size(), (80, 6))
        self.assertEqual(ra_look.fraction(50, 40), 1.0)
        self.assertEqual(ra_look.fraction(5, 0), 0.0)

    def test_chip_hidden_without_achievements_and_wider_with_an_award(self):
        self.assertIsNone(ra_look.progress_chip(0, 0))
        plain = ra_look.progress_chip(23, 40, "none")
        won = ra_look.progress_chip(40, 40, "mastered")
        self.assertGreater(won.get_width(), plain.get_width())        # "Mastered" written after the count
        self.assertIs(ra_look.progress_chip(23, 40, "none"), plain)   # cached

    def test_unknown_award_draws_as_in_progress(self):
        self.assertIsNotNone(ra_look.progress_chip(3, 9, "something-new"))
        self.assertIsNone(ra_look.award_mark("something-new"))


class ShelfLine(Base):
    """The owner's placement (2026-11-22): its own small line under the system name."""

    def test_states(self):
        self.assertIsNone(ra_look.progress_line(0, 0))
        prog = ra_look.progress_line(23, 40, "none")
        mastered = ra_look.progress_line(40, 40, "mastered")
        beaten_open = ra_look.progress_line(12, 18, "beaten")
        beaten_done = ra_look.progress_line(18, 18, "beaten")
        self.assertGreater(beaten_open.get_width(), beaten_done.get_width())   # "12/18" only while unfinished
        for line in (prog, mastered, beaten_open):
            self.assertLessEqual(line.get_height(), 20)                        # a small line

    def test_line_fits_between_the_subtitle_and_the_shelf_name(self):
        """Subtitle text (20 px at 404, lifted LINE_LIFT) above; the shelf name / dots from y 432 below."""
        for s in (1.0, 1.5):
            scale.set_scale(s)
            ra_look.clear()
            line = ra_look.progress_line(12, 18, "beaten")
            centre = scale.px(ra_look.LINE_Y)
            top, bottom = centre - line.get_height() // 2, centre + (line.get_height() + 1) // 2
            sub_bottom = scale.px(404 - ra_look.LINE_LIFT) + scale.px(24)
            self.assertGreaterEqual(top, sub_bottom - scale.px(2), s)
            self.assertLessEqual(bottom, scale.px(432), s)


class Marks(Base):
    def test_a_seal_for_each_award(self):
        self.assertIsNone(ra_look.award_mark("none"))
        for award in ("mastered", "completed", "beaten"):
            m = ra_look.award_mark(award, 30)
            self.assertEqual(m.get_size(), (30, 30), award)
            self.assertGreater(m.get_at((15, 15)).a, 0, award)          # filled middle
            self.assertEqual(m.get_at((0, 0)).a, 0, award)              # round: corners clear

    def test_colours_tell_the_awards_apart(self):
        def has(surf, colour):
            return any(filled(surf, colour, y) for y in range(surf.get_height()))
        self.assertTrue(has(ra_look.award_mark("mastered", 40), ra_look.GOLD))
        self.assertTrue(has(ra_look.award_mark("beaten", 40), ra_look.GREEN))
        self.assertFalse(has(ra_look.award_mark("beaten", 40), ra_look.GOLD))

    def test_seal_sits_on_the_corner_never_over_the_label_middle(self):
        cart = pygame.Rect(200, 150, 300, 180)
        m = ra_look.award_mark("mastered", 30)
        x, y = ra_look.mark_pos(cart, m)
        box = pygame.Rect(x, y, *m.get_size())
        self.assertTrue(box.colliderect(cart))
        self.assertGreater(box.centerx, cart.centerx + cart.w // 3)   # right-hand corner
        self.assertLess(box.centery, cart.top + cart.h // 4)          # top corner


class Scale(Base):
    def test_pc_scale_makes_everything_bigger(self):
        small_chip = ra_look.progress_chip(23, 40, "mastered")
        small_mark = ra_look.award_mark("mastered")
        scale.set_scale(1.5)
        big_chip = ra_look.progress_chip(23, 40, "mastered")
        big_mark = ra_look.award_mark("mastered")
        self.assertEqual(big_mark.get_width(), 45)                     # 30 handheld px x 1.5
        self.assertEqual(small_mark.get_width(), 30)
        self.assertGreater(big_chip.get_width(), small_chip.get_width() * 1.3)
        self.assertGreater(big_chip.get_height(), small_chip.get_height())

    def test_handheld_defaults_unchanged(self):
        self.assertEqual(ra_look.progress_bar(1, 2).get_size(), (90, 6))
        self.assertEqual(ra_look.award_mark("beaten").get_size(), (30, 30))


class Account(Base):
    def test_key_row_never_shows_the_key(self):
        key = "AbCdEf0123456789AbCdEf0123456789"
        self.assertEqual(ra_look.key_value(key), "saved")
        self.assertEqual(ra_look.key_value("  "), "not set")
        self.assertEqual(ra_look.key_value(None), "not set")
        for i in range(4, len(key)):
            self.assertNotIn(key[i - 4:i], ra_look.key_value(key))

    def test_panel_draws_every_state(self):
        c = pygame.Surface((720, 480))
        rect = pygame.Rect(40, 340, 640, 62)
        for info in ({}, {"state": "checking"}, {"state": "ok", "message": "Signed in as P (1 points)", "games": 40,
                                                   "matched": 23, "unsupported": 4, "updated": "5 min ago"},
                     {"state": "error", "message": "x" * 300, "games": 3, "matched": 0}):
            c.fill((0, 0, 0))
            ra_look.account_panel(c, rect, info)
            self.assertEqual(c.get_at((rect.x + 30, rect.bottom - 3))[:3], ra_look.PANEL, info)
            self.assertEqual(c.get_at((rect.x, rect.bottom + 2))[:3], (0, 0, 0))   # stays in its rect

    def test_status_dot_colour(self):
        c = pygame.Surface((720, 480))
        rect = pygame.Rect(40, 340, 640, 62)
        for state, colour in (("ok", ra_look.GREEN), ("error", ra_look.RED), ("untested", ra_look.DIM)):
            c.fill((0, 0, 0))
            ra_look.account_panel(c, rect, {"state": state, "message": "m"})
            found = any(c.get_at((rect.x + 21, y))[:3] == colour for y in range(rect.y, rect.y + 40))
            self.assertTrue(found, state)


class Rules(unittest.TestCase):
    def test_no_images_loaded_and_no_branding(self):
        src = (Path(ra_look.__file__)).read_text(encoding="utf-8")
        self.assertNotIn("image.load", src)
        self.assertNotIn(".png", src)

    def test_sizes_go_through_px(self):
        """Handheld-unit numbers inside the drawing must pass through Px(); a quick guard against a bare
        pixel size slipping in: every font / text size call uses Px()."""
        import re
        src = Path(ra_look.__file__).read_text(encoding="utf-8")
        for m in re.finditer(r"\b(?:font|text)\((\w+|\d+)", src):
            self.assertNotRegex(m.group(1), r"^\d+$", m.group(0))


if __name__ == "__main__":
    unittest.main()
