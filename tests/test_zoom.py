"""Carousel sizes (X) and letter jumps (L2 / R2), owner's request 2026-11-21."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

TITLES = ["Alpha", "Apple", "Avocado", "Banana", "Berry", "Cherry"]


class ZoomAndLetterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        for t in TITLES:
            (roms / "gb" / f"{t}.gb").write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"
        self.roms = roms
        self.app = self._app()

    def _app(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)
        cfg.animations = False
        return App(cfg, headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def _open_shelf(self):
        self.app.mode = "home"
        self.app.enter_shelf(0)
        self.app.set_index(0)

    def test_x_cycles_each_page_separately_and_is_saved(self):
        app = self.app
        app.mode = "home"
        app.on_action("x")
        self.assertEqual((app.cfg.systems_zoom, app.cfg.games_zoom), ("large", "normal"))
        self._open_shelf()
        app.on_action("x")
        app.on_action("x")
        self.assertEqual(app.cfg.games_zoom, "largest")
        app.on_action("x")
        self.assertEqual(app.cfg.games_zoom, "smallest")  # wraps round to the smallest (owner, 2026-11-25)
        app.on_action("x")
        app.on_action("x")
        self.assertEqual(app.cfg.games_zoom, "normal")
        saved = json.loads((self.data / "config.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["systems_zoom"], saved["games_zoom"]), ("large", "normal"))

    def test_zoom_makes_carts_and_consoles_bigger(self):
        from cartshelf.config import zoom_factor
        from cartshelf.ui import box_height
        self.assertAlmostEqual(box_height("gb", zoom_factor("largest")), box_height("gb") * 1.3)
        self.assertEqual(zoom_factor("nonsense"), 1.0)
        self.assertAlmostEqual(box_height("gb", zoom_factor("smallest")), box_height("gb") * 0.7)
        self.assertAlmostEqual(box_height("gb", zoom_factor("small")), box_height("gb") * 0.85)
        for page, key in (("home", "systems_zoom"), ("shelf", "games_zoom")):
            sizes = []
            for z in ("smallest", "small", "normal", "largest"):
                setattr(self.app.cfg, key, z)
                if page == "shelf":
                    self._open_shelf()
                else:
                    self.app.mode = "home"
                self.app.render()   # draws at the chosen size without errors
                sizes.append(z)
            self.assertEqual(sizes, ["smallest", "small", "normal", "largest"])

    def test_r2_and_l2_jump_letters(self):
        app = self.app
        self._open_shelf()
        titles = [g.title for g in app.shelf.games]
        self.assertEqual(titles, TITLES)
        app.on_action("r2")
        self.assertEqual(app.index, 3)     # Banana
        app.on_action("r2")
        self.assertEqual(app.index, 5)     # Cherry
        app.on_action("l2")
        self.assertEqual(app.index, 3)     # back to the B's
        app.set_index(4)                   # Berry: first L2 goes to the start of the B's
        app.on_action("l2")
        self.assertEqual(app.index, 3)
        app.on_action("l2")
        self.assertEqual(app.index, 0)     # the A's
        app.on_action("x")
        self.assertEqual(app.index, 0)     # X no longer jumps letters

    def test_old_button_map_is_asked_for_l2_r2_once(self):
        app = self.app
        app.state.joy_map = {"b0": "a", "b1": "b", "b4": "l"}
        self.assertTrue(app.needs_trigger_setup())
        app.start_trigger_setup()
        self.assertEqual([s[0] for s in app.wizard.steps], ["l2", "r2"])
        self.assertEqual(app.wizard.map, {"b0": "a", "b1": "b", "b4": "l"})   # the rest is kept
        app.state.asked_triggers = True
        self.assertFalse(app.needs_trigger_setup())
        app.state.asked_triggers = False
        app.state.joy_map["b6"] = "l2"
        self.assertFalse(app.needs_trigger_setup())

    def test_full_setup_asks_for_l2_r2(self):
        from cartshelf.app import Wizard
        steps = [s[0] for s in Wizard().steps]
        self.assertIn("l2", steps)
        self.assertIn("r2", steps)

    def test_interface_menu_has_both_sizes(self):
        from cartshelf.menus import controllers, look
        labels = [i.label for i in look(self.app).items]
        self.assertIn("Games size", labels)
        self.assertIn("Systems size", labels)
        for label in ("Games size", "Systems size"):
            row = next(i for i in look(self.app).items if i.label == label)
            self.assertEqual([v for v, _ in row.options], ["smallest", "small", "normal", "large", "largest"])
        from unittest import mock
        with mock.patch("cartshelf.menus.on_device", return_value=True):     # the RG SP's menu
            self.assertIn("Set up L2 / R2", [i.label for i in controllers(self.app).items])
        self.assertIn("Set up controller", [i.label for i in controllers(self.app).items])   # a PC


if __name__ == "__main__":
    unittest.main()
