"""Every start-up setting on one page (owner, 2026-11-25): System > Start-up (PC, phone), System > Advanced > Start-up on the handheld; Shelf name in
Theme > Shelf; on the PC Emulators beside ROM folder in Games & Library."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf import menus, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class Base(unittest.TestCase):
    def app(self, profile):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "roms" / "nes").mkdir(parents=True)
        with mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]), \
                mock.patch.object(rom_setup, "candidates", lambda: []):
            a = App(load_config(str(Path(tmp.name) / "roms"), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, profile=profile), headless=True)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        return a

    def labels(self, menu):
        return [i.label for i in menu.items]

    def where(self, a, label):
        """The pages, START down, that have a row `label`."""
        return [" > ".join(menus.page_path(m)[1:]) for m, it in menus.walk_items(a) if it.label == label]


class Places(Base):
    def test_pc(self):
        a = self.app("pc")
        self.assertIn("Start-up", self.labels(menus.system_menu(a)))
        self.assertEqual(self.labels(menus.startup_page(a)), ["Start on", "Fast start-up", menus.AUTOSTART])
        for label in ("Start on", "Fast start-up", menus.AUTOSTART):
            self.assertEqual(self.where(a, label), ["System > Start-up"], label)
        self.assertEqual(self.where(a, "Shelf name"), ["Look > Theme > Background > Shelf"])
        lib = self.labels(menus.library_page(a))
        self.assertEqual(lib, ["Random game", "Rescan games", "ROM folder", "Emulators", "Art & trailers", "Play stats", "Shelves"])
        for page in (menus.system_menu(a), menus.advanced(a), menus.library_page(a)):
            self.assertLessEqual(len(page.items), 7, page.title)

    def test_handheld(self):
        a = self.app("rg34xx-sp")
        with mock.patch.object(menus, "on_device", lambda: True), mock.patch.object(menus, "boot_script_installed", lambda: True):
            self.assertNotIn("Start-up", self.labels(menus.system_menu(a)))
            self.assertEqual(self.labels(menus.advanced(a))[-1], "Start-up")
            self.assertEqual(self.labels(menus.startup_page(a)), ["Start on", "Fast start-up", "Start at power-on",
                                                                   "Never sleep (testing)"])   # (testing, off: knulli_saver.py, 2026-12-01)
            for page in (menus.system_menu(a), menus.advanced(a), menus.library_page(a)):
                # owner 2026-12-01: "we can allow scrolling on sp menus if we must, I just want to avoid it where possible";
                # Advanced on the handheld may have 8 ("Allow 8 rows": In-game menu under While playing)
                self.assertLessEqual(len(page.items), 8 if page.title == "Advanced" else 7, page.title)
        self.assertEqual(self.where(a, "Fast start-up"), ["System > Advanced > Start-up"])
        self.assertNotIn("Start-up", self.labels(menus.library_page(a)))

    def test_a_remembered_place_from_before(self):
        a = self.app("pc")
        menu = menus.reopen(a, ["Games & Library", "Start-up", "Shelf name"])
        self.assertEqual(menu.title, "Games & Library")


del Base

if __name__ == "__main__":
    unittest.main()
