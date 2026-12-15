"""Animation timing tests: easing, effects, and the launch sequence in the app."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import anim  # noqa: E402


class EasingTests(unittest.TestCase):
    def test_endpoints(self):
        for fn in (anim.ease_out_cubic, anim.ease_in_cubic, anim.ease_in_out, anim.ease_out_back, anim.bounce):
            self.assertAlmostEqual(fn(0), 0, places=6, msg=fn.__name__)
            self.assertAlmostEqual(fn(1), 1, places=6, msg=fn.__name__)

    def test_back_overshoots(self):
        self.assertGreater(max(anim.ease_out_back(x / 100) for x in range(101)), 1.0)

    def test_shake_settles(self):
        self.assertAlmostEqual(anim.damped_shake(0), 0)
        self.assertAlmostEqual(anim.damped_shake(1), 0)

    def test_span(self):
        self.assertEqual(anim.span(0.1, 0.2, 0.4), 0)
        self.assertAlmostEqual(anim.span(0.3, 0.2, 0.4), 0.5)
        self.assertEqual(anim.span(0.9, 0.2, 0.4), 1)

    def test_kinds(self):
        self.assertEqual(anim.kind_of("disc"), "disc")
        self.assertEqual(anim.kind_of("port"), "cart")       # owner 2026-12-11: the Deck goes into the bay like the DS cart
        self.assertEqual(anim.kind_of("plain"), "box")
        self.assertEqual(anim.kind_of("port"), anim.kind_of("nds"))
        self.assertEqual(anim.kind_of("gba"), "cart")


class EffectsTests(unittest.TestCase):
    def test_get_prune_blocking(self):
        fx = anim.Effects()
        fx.add("insert", 1.0, 0.5, key="a")
        fx.add("hop", 1.0, 0.2, key="b")
        self.assertIsNotNone(fx.get("insert", 1.2, "a"))
        self.assertIsNone(fx.get("insert", 1.2, "b"))
        self.assertTrue(fx.blocking(1.2))
        fx.prune(1.3)
        self.assertIsNone(fx.get("hop", 1.3))
        self.assertTrue(fx.blocking(1.3))
        self.assertFalse(fx.blocking(1.6))

    def test_same_effect_replaces(self):
        fx = anim.Effects()
        fx.add("hop", 0, 1, key="a")
        fx.add("hop", 0.5, 1, key="a")
        self.assertEqual(len(fx.items), 1)


class LaunchSequenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Test Game.gba").write_bytes(b"x")
        (roms / "gba" / "Other Game.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True, scale=1)
        cfg.start_on = "home"
        self.app = App(cfg, headless=True)
        self.app.enter_shelf(0)
        self.run_for(1.0)

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def run_for(self, seconds):
        for _ in range(int(seconds * 60)):
            self.app.update(1 / 60, 0)
            self.app.render()

    def test_launch_waits_for_insert_then_ejects(self):
        app = self.app
        game = app.game
        app.on_action("a")
        self.assertIsNotNone(app.pending)
        self.assertEqual(app.state.recents, [])          # not launched yet
        app.on_action("right")                           # ignored mid-animation
        self.assertEqual(app.game.key, game.key)
        self.run_for(anim.INSERT["cart"] + 0.05)
        self.assertIsNone(app.pending)
        self.assertEqual(app.state.recents, [game.key])  # launched (dry run)
        self.assertIsNotNone(app.fx.get("eject", app.t, game.key))
        self.run_for(anim.EJECT["cart"] + 0.05)
        self.assertFalse(app.fx.blocking(app.t))

    def test_animations_off_launches_at_once(self):
        app = self.app
        app.cfg.animations = False
        app.on_action("a")
        self.assertIsNone(app.pending)
        self.assertEqual(len(app.state.recents), 1)

    def test_bump_at_the_end(self):
        app = self.app
        app.on_action("left")
        self.assertIsNotNone(app.fx.get("bump", app.t))


class ShelfNameTests(unittest.TestCase):
    def test_fades_in_holds_and_fades_out(self):
        from cartshelf.anim import LABEL_IN, LABEL_HOLD, LABEL_TOTAL, label_alpha
        self.assertEqual(label_alpha(0), 0.0)
        self.assertAlmostEqual(label_alpha(LABEL_IN / 2), 0.5)
        self.assertEqual(label_alpha(LABEL_IN + LABEL_HOLD / 2), 1.0)
        self.assertLess(label_alpha(LABEL_TOTAL - 0.1), 0.2)
        self.assertEqual(label_alpha(LABEL_TOTAL + 0.01), 0.0)
        self.assertEqual(label_alpha(-1), 0.0)


if __name__ == "__main__":
    unittest.main()
