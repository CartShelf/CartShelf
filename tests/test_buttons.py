"""Which buttons open the START menu."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402


class MenuButtonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        self.app = App(cfg, headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_only_start_opens_and_closes_the_menu(self):
        # 2026-11-19: the RG SP's Menu (Function) key is Knulli's (Function + volume =
        # brightness); it must not open CartShelf's menu
        self.app.on_action("menu")
        self.assertIsNone(self.app.menu)
        self.app.on_action("start")
        self.assertIsNotNone(self.app.menu)
        self.app.on_action("menu")
        self.assertIsNotNone(self.app.menu)     # Menu doesn't close it either
        self.app.on_action("start")
        self.assertIsNone(self.app.menu)

    def test_menu_and_left_right_change_the_night_light(self):
        app = self.app
        app.mode = "shelf"
        before_index = app.index
        app.input.down.add("menu")             # MENU held
        app.on_action("right")
        app.on_action("right")
        self.assertEqual(app.cfg.warmth, 20)
        self.assertEqual(app.index, before_index)   # the shelf didn't move
        self.assertEqual(app.level_popup[:2], ("warmth", 20))
        tint = app.warmth_tint()
        self.assertEqual(tint[0], 255)                 # red kept,
        self.assertLess(tint[2], tint[1])              # blue turned down more than green
        app.on_action("left")
        self.assertEqual(app.cfg.warmth, 10)
        app.input.down.discard("menu")
        app.on_action("left")                        # Left alone is just Left again
        self.assertEqual(app.cfg.warmth, 10)
        app.cfg.warmth = 0
        self.assertIsNone(app.warmth_tint())

    def test_y_opens_the_cart_studio_and_select_still_favourites(self):
        app = self.app
        app.enter_shelf(0)
        app.fx.clear()
        app.on_action("y")
        self.assertIsNotNone(app.studio)
        app.on_action("b")                      # back out of the studio
        self.assertIsNone(app.studio)
        before = app.state.is_favorite(app.game.key)
        app.on_action("select")
        self.assertNotEqual(app.state.is_favorite(app.game.key), before)

    def test_studio_choices_are_saved_for_the_game(self):
        from cartshelf.art import label_choice, label_hue
        app = self.app
        app.enter_shelf(0)
        app.fx.clear()
        app.on_action("y")
        st = app.studio
        st.page = "printer"
        st.printer = len(st.choices) - 1      # the printed label
        st.action("a")
        self.assertEqual(label_choice(app.theme, st.game), ("text", None))
        st.peel = None
        st.page = "label_colour"
        st.action("right")
        self.assertIsNotNone(label_hue(app.theme, st.game))
        st.page = "list"
        st.sel = st.options().index("finish")
        st.action("a")                        # A cycles the finish (left / right move between tiles)
        self.assertEqual(app.theme.cart_games[st.game.key]["finish"], "glossy")


if __name__ == "__main__":
    unittest.main()
