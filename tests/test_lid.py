"""Display & Sound > Closing the lid (owner, 2026-12-16): Knulli's system.lid, shown only on a handheld with a lid."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import lid  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402


class LidTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.conf_path = d / "knulli.conf"
        self.conf_path.write_text("# Knulli\nsystem.hostname=KNULLI\n", newline="\n")
        self.app = SimpleNamespace(device=SimpleNamespace(conf=BatoceraConf(self.conf_path)))
        self.cap = d / "cap"
        self.cap.write_text("hud bluetooth rumble adb analogstick pwrled lid wifi hdmi\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_on_a_handheld_with_a_lid(self):
        self.assertEqual(lid.items(self.app, self.tmp_path("missing")), [])
        no_lid = self.tmp_path("nolid")
        no_lid.write_text("bluetooth rumble wifi hdmi pwrled\n")      # "pwrled" etc. must not count as "lid"
        self.assertEqual(lid.items(self.app, no_lid), [])
        self.assertEqual([i.label for i in lid.items(self.app, self.cap)], ["Closing the lid"])

    def test_knulli_name_first_then_batocera_name(self):
        from unittest import mock
        d = Path(self.tmp.name)
        new, old = d / "knulli.board.capability", d / "batocera.board.capability"
        with mock.patch.object(lid, "CAPABILITIES", new), mock.patch.object(lid, "OLD_CAPABILITIES", old):
            self.assertFalse(lid.has_lid())
            old.write_text("lid wifi\n")
            self.assertTrue(lid.has_lid())
            new.write_text("wifi hdmi\n")                   # the Knulli file wins when it is there
            self.assertFalse(lid.has_lid())
            new.write_text("hud bluetooth rumble adb analogstick pwrled lid wifi hdmi\n")
            self.assertTrue(lid.has_lid())

    def test_default_is_sleep_and_nothing_is_written_until_chosen(self):
        row = lid.items(self.app, self.cap)[0]
        self.assertEqual(row.get(), "suspend")
        self.assertEqual([o[1] for o in row.options], ["Sleep", "Power off"])
        self.assertNotIn("system.lid", self.conf_path.read_text())       # the gift SPs keep Knulli's default untouched

    def test_choice_writes_knullis_key_and_keeps_other_lines(self):
        row = lid.items(self.app, self.cap)[0]
        for value in ("shutdown", "suspend"):
            row.set(value)
            self.assertEqual(self.app.device.conf.get("system.lid"), value)
            self.assertEqual(row.get(), value)
            self.assertEqual(row.help, lid.HELP[value])
        text = self.conf_path.read_text()
        self.assertIn("# Knulli\n", text)
        self.assertIn("system.hostname=KNULLI", text)
        self.assertEqual(text.count("system.lid="), 1)

    def test_unknown_or_none_reads_as_sleep(self):
        for raw in ("none", "bogus", "", "dispoff"):
            self.app.device.conf.set("system.lid", raw)
            self.assertEqual(lid.value(self.app.device.conf), "suspend")

    def test_display_and_sound_row_under_sleep_after(self):
        from unittest import mock
        import pygame
        from cartshelf import menus
        from cartshelf.app import App
        from cartshelf.config import load_config
        roms = Path(self.tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "Game.nes").write_bytes(b"x")
        with mock.patch("cartshelf.menus.on_device", return_value=True), mock.patch.object(lid, "CAPABILITIES", self.cap):
            cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True, profile="rg34xx-sp")
            app = App(cfg, headless=True)
            try:
                labels = [i.label for i in menus.display_sound(app).items]
                self.assertEqual(labels[-2:], ["Sleep after", "Closing the lid"])
                self.assertLessEqual(len(labels), 9)          # (the control row, 2026-12-21: test_menu_layout's NINE_ROW_PAGES)
                app.menu = menus.display_sound(app).load()
                app.menu.sel = len(labels) - 1
                app.render()                       # draws, help line included
            finally:
                app.menu = None
                pygame.quit()

    def test_old_screen_off_becomes_sleep(self):
        self.app.device.conf.set("system.lid", "dispoff")
        row = lid.items(self.app, self.cap)[0]
        self.assertEqual(row.get(), "suspend")
        self.assertEqual(self.app.device.conf.get("system.lid"), "suspend")

    def tmp_path(self, name):
        return Path(self.tmp.name) / name


if __name__ == "__main__":
    unittest.main()
