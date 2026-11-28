"""PC window modes and "Start CartShelf when Windows starts" hooked into app / menus / self-test (owner,
2026-11-22; logic in display_mode.py and pc/autostart.py, PC/Lite session). The handheld path is unchanged
and the self-test never writes the Windows start-up value."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import display_mode, menus, selftest  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class DisplayModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name) / "roms"
        (self.roms / "nes").mkdir(parents=True)
        (self.roms / "nes" / "A.nes").write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, profile="desktop-dev", **kw):
        return App(load_config(str(self.roms), str(self.data), dry_run=True, profile=profile, **kw), headless=True)

    def saved(self):
        return json.loads((self.data / "config.json").read_text(encoding="utf-8"))

    def test_menu_choice_and_f11_switch_and_remember(self):
        a = self.app(profile="pc", windowed=True)
        opened = []
        real = display_mode.open_window
        with mock.patch.object(display_mode, "open_window",
                               side_effect=lambda m, size: (opened.append(m), real(m, size))[1]):
            menus.find_item(a, "Window").change("borderless")
            self.assertEqual(opened[-1], "borderless")
            self.assertEqual((self.saved()["display_mode"], self.saved()["fullscreen"]), ("borderless", True))
            self.assertTrue(a.cfg.fullscreen)
            a.toggle_fullscreen()                                  # F11: back to a window
            self.assertEqual((opened[-1], self.saved()["display_mode"]), ("windowed", "windowed"))
            self.assertEqual(self.saved()["last_full_mode"], "borderless")
            self.assertFalse(a.cfg.fullscreen)
            a.toggle_fullscreen()                                  # and back to the same full-screen kind
            self.assertEqual(opened[-1], "borderless")
            a.render()
            a.present()

    def test_resize_reopens_only_a_window(self):
        a = self.app(windowed=True)
        with mock.patch.object(a, "_open_display") as reopen:
            a.cfg.display_mode = "borderless"
            a.resize_display()
            reopen.assert_not_called()
            a.cfg.display_mode = "windowed"
            a.resize_display()
            reopen.assert_called_once_with()

    def test_command_line_windowed_wins_for_this_run_only(self):
        self.data.mkdir(parents=True)
        (self.data / "config.json").write_text('{"display_mode": "fullscreen", "fullscreen": true}', encoding="utf-8")
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)
        self.assertEqual(display_mode.mode_of(cfg), "windowed")
        self.assertEqual(self.saved()["display_mode"], "fullscreen")

    def test_the_handheld_keeps_its_own_path(self):
        with mock.patch("cartshelf.app.on_device", return_value=True), \
                mock.patch("cartshelf.menus.on_device", return_value=True), \
                mock.patch.object(display_mode, "open_window") as ow:
            a = self.app(profile="rg34xx-sp", windowed=True)
            a.toggle_fullscreen()
            ow.assert_not_called()
            self.assertNotIn("Window", [i.label for i in menus.display_sound(a).items])
        self.assertFalse((self.data / "config.json").exists() and "display_mode" in self.saved())


class AutostartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "A.nes").write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True,
                                   profile="pc"), headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def item(self):
        return next(i for i in menus.startup_page(self.app).items if i.label == menus.AUTOSTART)

    def test_a_python_run_shows_why_it_cannot(self):
        from cartshelf.pc import autostart
        with mock.patch.object(autostart, "available", return_value=False):
            it = self.item()
        self.assertEqual(it.kind, "info")
        self.assertEqual(it.get(), "only in the installed CartShelf")

    def test_the_installed_exe_has_the_switch_and_only_the_user_turns_it_on(self):
        from cartshelf.pc import autostart
        with mock.patch.object(autostart, "available", return_value=True), \
                mock.patch.object(autostart, "is_on", return_value=False), \
                mock.patch.object(autostart, "set_on") as set_on:
            it = self.item()
            self.assertEqual(it.kind, "toggle")
            self.assertFalse(it.get())                        # never on by default
            set_on.assert_not_called()                         # building the page writes nothing
            it.change(True)
            set_on.assert_called_once_with(True)
        with mock.patch.object(autostart, "available", return_value=True), \
                mock.patch.object(autostart, "set_on", side_effect=ValueError("Only on Windows")):
            self.item().change(True)
        self.assertEqual(self.app.toast[0], "Only on Windows")
        self.assertLessEqual(len(menus.system_menu(self.app).items), 7)

    def test_the_self_test_never_switches_it(self):
        from cartshelf.pc import autostart
        page = menus.Menu("System", [])
        with mock.patch.object(autostart, "available", return_value=True), \
                mock.patch.object(autostart, "is_on", return_value=False):
            it = self.item()
        self.assertFalse(selftest.settable(page, it))
        data = Path(self.tmp.name) / "st"
        data.mkdir()
        with mock.patch.object(autostart, "available", return_value=True), \
                mock.patch.object(autostart, "is_on", return_value=False), \
                mock.patch.object(autostart, "set_on") as set_on, \
                mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "pc"}):
            selftest.run(data, Path(self.tmp.name) / "roms", profile="pc")
        set_on.assert_not_called()
        self.assertIn(f"PASS  Start-up > {menus.AUTOSTART}: read only",
                      (data / selftest.REPORT).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
