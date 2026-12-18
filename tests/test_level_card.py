"""Volume / brightness / night-light pop-up (2026-11-21, owner chose option C): a card centred
at the top with a coloured icon chip, the level's name, 16 blocks and the percentage."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        roms = base / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Cart.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(base / "data"), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)

    def tearDown(self):
        self.tmp.cleanup()


class LevelCardTests(Base):
    def test_blocks_light_up_with_the_level(self):
        from cartshelf import menu_look as ml
        r = self.app.renderer
        for kind in ("volume", "brightness", "warmth"):
            for value, lit in ((0, 0), (50, 8), (100, 16)):
                card = r._level_card(kind, value)
                self.assertEqual(card.get_size(), (400, 48))
                shown = sum(1 for j in range(16)
                            if card.get_at((150 + j * 12 + 4, 24))[:3] == ml.CREAM)
                self.assertEqual(shown, lit, (kind, value))

    def test_the_last_block_part_lit(self):
        # owner's pick 2026-11-30, "Part-lit": the block the level ends in is lit from the left as far as it reaches, at rest too
        from cartshelf import menu_look as ml
        r = self.app.renderer

        def block(card, j):
            """How many of block j's 9 columns are cream (its middle row)."""
            return sum(1 for x in range(9) if card.get_at((150 + j * 12 + x, 24))[:3] == ml.CREAM)
        card = r._level_card("volume", 55)                     # 16 x 55 % = 8.8 blocks
        self.assertEqual([block(card, j) for j in (7, 8, 9)], [9, 7, 0])
        self.assertEqual(block(r._level_card("volume", 97), 15), 5)      # (it used to round up to all 16)
        self.assertEqual(block(r._level_card("brightness", 3), 0), 4)    # (it used to show none)
        for v, lit in ((0, 0), (25, 4), (75, 12), (100, 16)):            # on a block's edge: whole blocks, as before
            card = r._level_card("brightness", v)
            self.assertEqual([block(card, j) for j in range(16)], [9] * lit + [0] * (16 - lit), v)

    def test_part_lit_while_it_glides_and_the_percentage_whole(self):
        from unittest import mock
        r = self.app.renderer
        r._level_value("volume", 50, 0.0)
        r._level_value("volume", 55, 1.0)                      # the press
        v = r._level_value("volume", 55, 1.05)                 # a frame on its way
        self.assertTrue(50 < v < 55 and v != int(v))
        with mock.patch("cartshelf.ui.text", wraps=__import__("cartshelf.ui", fromlist=["text"]).text) as words:
            r._level_card("volume", v)
        self.assertIn(f"{round(v)}%", [c.args[1] for c in words.call_args_list])
        self.assertIs(r._level_card("volume", 55.0), r._level_card("volume", 55))   # at rest: the same card, not built again

    def test_card_is_drawn_top_right(self):
        """Top right since 2026-12-18 (centred, it covered the page title on the 640-wide RG35XX SP)."""
        app, r = self.app, self.app.renderer
        app.mode = "home"
        app.level_popup = ("brightness", 70, time.monotonic())
        r.draw(app.canvas, app)
        from cartshelf import menu_look as ml
        # the yellow brightness chip sits inside the card's left end
        got = app.canvas.get_at((720 - 400 - 14 + 14, 14 + 14))[:3]
        for a, b in zip(got, ml.colour(1)):
            self.assertAlmostEqual(a, b, delta=12)


class GlideTests(Base):
    """SP level plan step d (owner 2026-11-24: "the slider animation still stutters on several presses in a row"): the
    same 0.2 s to each new value whatever the frames, a new value mid-way goes on from where the card is, and the card is
    built from parts made once (a card at rest is pixel for pixel as before: checked by hash of every value)."""

    def test_the_same_time_to_each_value_whatever_the_frames(self):
        r, g = self.app.renderer, self.app.renderer.LEVEL_GLIDE
        self.assertEqual(r._level_value("volume", 50, 10.0), 50)          # a new card: at once
        for frames in ([0.0, 0.05, 0.1, 0.15, 0.2], [0.0, 0.19, 0.2], [0.0, 0.2]):
            r._level_glide = None
            r._level_value("volume", 50, 10.0)
            seen = [r._level_value("volume", 75, 11.0 + t) for t in frames]
            self.assertEqual(seen[0], 50)
            self.assertEqual(seen[-1], 75, frames)                       # there after g, never later
            self.assertEqual(seen, sorted(seen))
        self.assertAlmostEqual(r._level_value("volume", 75, 11.0 + g), 75)

    def test_a_new_value_mid_way_goes_on_from_where_it_is(self):
        r = self.app.renderer
        r._level_value("brightness", 50, 0.0)
        r._level_value("brightness", 55, 1.0)
        mid = r._level_value("brightness", 55, 1.1)
        self.assertTrue(50 < mid < 55)
        self.assertAlmostEqual(r._level_value("brightness", 60, 1.1), mid)   # the next press: no jump back or ahead
        self.assertTrue(r.level_moving(1.2))
        self.assertEqual(r._level_value("brightness", 60, 1.3), 60)
        self.assertFalse(r.level_moving(1.31))
        r._level_value("volume", 30, 1.4)                                    # another kind: its own value at once
        self.assertEqual(r._level_value("volume", 30, 1.4), 30)

    def test_parts_made_once_and_the_card_at_rest_kept(self):
        from unittest import mock
        r = self.app.renderer
        with mock.patch.object(type(r), "_level_base", autospec=True, side_effect=type(r)._level_base) as base:
            for v in range(101):
                r._level_card("volume", v)
            self.assertEqual(base.call_count, 2)                          # sound on, sound off (its icon differs)
        card = r._level_card("volume", 40)
        self.assertIs(r._level_card("volume", 40), card)                  # nothing changed: the same card, not built again
        self.assertIsNot(r._level_card("volume", 45), card)


if __name__ == "__main__":
    unittest.main()
