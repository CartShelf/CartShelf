"""Knulli handhelds size the canvas from their screen (owner 2026-12-15: "CartShelf should be easily dynamic for any
screen size"; the RG35XX SP's 640x480 first). The RG SP's 720x480 must stay exactly as before."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from cartshelf import config, menu_look, profiles, scale
from cartshelf.compact_look import is_compact


class UnitsTests(unittest.TestCase):
    def test_units(self):
        self.assertEqual(profiles.handheld_units(720, 480), ((720, 480), 1.0))     # RG SP / RG34XX
        self.assertEqual(profiles.handheld_units(640, 480), ((640, 480), 1.0))     # RG35XX SP, RG40XX, RG28XX
        self.assertEqual(profiles.handheld_units(1024, 768), ((640, 480), 1.6))    # a bigger 4:3 screen: drawn larger
        self.assertEqual(profiles.handheld_units(1280, 720), ((853, 480), 1.5))    # 16:9
        self.assertEqual(profiles.handheld_units(720, 720), ((640, 480), 1.125))   # square (RG Cube): 4:3 with bars

    def test_screen_from_env_and_framebuffer(self):
        with mock.patch.dict(os.environ, {"CARTSHELF_SCREEN": "640x480"}):
            self.assertEqual(profiles.handheld_screen(sdl=False), (640, 480))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CARTSHELF_SCREEN": ""}):
            self.assertIsNone(profiles.handheld_screen(d, sdl=False))
            Path(d, "modes").write_text("U:640x480p-60\n")
            self.assertEqual(profiles.handheld_screen(d, sdl=False), (640, 480))


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.addCleanup(scale.set_scale, 1.0)
        self.addCleanup(profiles.NORMAL_LAYOUT.__setitem__, 0, False)

    def load(self, screen, profile="rg34xx-sp"):
        with mock.patch.dict(os.environ, {"CARTSHELF_SCREEN": screen}):
            return config.load_config(self.d.name, self.d.name, dry_run=True, profile=profile)

    def test_rg35xx_sp(self):
        cfg = self.load("640x480")
        self.assertEqual((cfg.width, cfg.height, cfg.draw_scale, cfg.layout), (640, 480, 1.0, "wide"))
        self.assertFalse(is_compact(640, 480))          # a d-pad handheld: the normal shelf, never the touch look

    def test_rg_sp_unchanged(self):
        for screen in ("720x480", ""):
            cfg = self.load(screen)
            self.assertEqual((cfg.width, cfg.height, cfg.draw_scale), (720, 480, 1.0), screen)

    def test_other_profiles_ignore_it(self):
        cfg = self.load("640x480", "desktop-dev")
        self.assertEqual((cfg.width, cfg.height), (720, 480))
        self.assertTrue(is_compact(640, 480))           # Android / phones keep the compact look


class MenuTilesTests(unittest.TestCase):
    def test_tiles_fit(self):
        scale.set_scale(1.0)
        r720 = [menu_look.tile_rect(i, 0, 720) for i in range(4)]
        self.assertEqual((r720[0].x, r720[0].w), (35, menu_look.TILE_W))           # the SP: as always
        r640 = [menu_look.tile_rect(i, 0, 640) for i in range(4)]
        self.assertGreaterEqual(r640[0].x, 16)
        self.assertLessEqual(r640[3].right, 640 - 16)
        menu_look.tile_rect(0, 0, 720)


if __name__ == "__main__":
    unittest.main()


class OlderKnulliTests(unittest.TestCase):
    """Knulli Gladiator II (the RG35XX SP's, 2026-12-15): volume-button keeps volume-button-state.flag, not .held."""

    def test_held_file_by_knulli(self):
        from cartshelf import osd
        with tempfile.TemporaryDirectory() as d:
            vb = Path(d, "volume-button")
            vb.write_text("touch /var/run/volume-button-state.flag\n")
            self.assertEqual(osd.knulli_held(vb), osd.OLD_KNULLI_HELD)
            vb.write_text("touch /var/run/volume-button.held\n")
            self.assertEqual(osd.knulli_held(vb), osd.HELD)
            self.assertEqual(osd.knulli_held(Path(d, "missing")), osd.HELD)

    def test_scripts_fall_back_to_batocera_tools(self):
        root = Path(__file__).resolve().parent.parent / "device" / "knulli"
        custom = (root / "custom.sh").read_text(encoding="utf-8")
        self.assertNotIn('"$KB/knulli-settings-', custom)
        self.assertIn("KSG=$KB/batocera-settings-get", custom)
        self.assertIn("KA=batocera-audio", custom)
        self.assertIn("volume-button-state", (root / "volume-key.sh").read_text(encoding="utf-8"))
