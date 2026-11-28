"""New folder: the folder as it will look and one big button (owner, 2026-11-25); Change picture: one row, A = Windows' picker, Y = type it."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import folders, menus, pointer, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.pc import custom, custom_menus  # noqa: E402


class Base(unittest.TestCase):
    profile = "pc"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "roms" / "nes").mkdir(parents=True)
        (self.base / "roms" / "nes" / "Alpha.nes").write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible"),
                  mock.patch.object(custom_menus, "refresh"), mock.patch.object(custom, "program_icon", lambda p: None)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        self.a = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.cfg.animations = False

    def draw(self):
        for _ in range(2):
            self.a.render()


class NewFolder(Base):
    def test_the_page(self):
        self.a.menu = page = menus.new_folder_page(self.a).load()
        self.draw()
        self.assertTrue(page.form)
        self.assertEqual(page.items[-1].says(), "Make My folder")
        page.items[0].change("Couch co-op")
        self.assertEqual(page.items[-1].says(), "Make Couch co-op")
        self.assertIsNotNone(page.picture(70))
        self.draw()
        if pointer.ACTIVE[0]:                                 # (the handheld has no mouse)
            button = max((r for r, k, a in pointer._shown if k == "row"), key=lambda r: r.y)
            self.assertLess(button.bottom, self.a.canvas.get_height() - 60)
        page.sel = 2
        self.a.on_action("a")
        self.assertEqual(([f["name"] for f in folders.load(self.a.cfg.data_dir)["folders"]], self.a.menu), (["Couch co-op"], None))


class OnTheHandheld(NewFolder):
    profile = "rg34xx-sp"


class Picture(Base):
    def setUp(self):
        super().setUp()
        self.prog = self.base / "Paint.exe"
        self.prog.write_bytes(b"MZ")
        key = custom.add_program(self.a.cfg.data_dir, None, self.prog)
        self.game = next(g for g in custom.games(self.a.cfg.data_dir)["user-programs"] if g.key == key)
        self.page = next(i for i in custom_menus.game_items(self.a, self.game) if i.label == "Change picture").action()
        self.a.menu = self.page
        self.pic = self.base / "mine.png"
        pygame.image.save(pygame.Surface((8, 8)), str(self.pic))

    def kept(self):
        return custom.load(self.a.cfg.data_dir)["shelves"][0]["programs"][0]["picture"]

    def test_one_row(self):
        self.assertEqual([i.label for i in self.page.items], ["Its own icon", "My picture..."])
        self.page.sel = 1
        self.draw()
        self.assertIn("Y", [a for _, k, a in pointer._shown if k == "hint"])

    def test_picked(self):
        self.page.sel = 1
        with mock.patch.object(custom_menus, "pick_file", lambda *a: str(self.pic)):
            self.a.on_action("a")
        self.assertEqual((self.kept(), self.a.menu), (str(self.pic), None))

    def test_typed_and_refused(self):
        self.page.sel = 1
        for text, kept in ((str(self.base / "gone.png"), None), (str(self.prog), None), ("", None), (f'"{self.pic}"', str(self.pic))):
            self.a.menu = self.page
            self.a.on_action("y")
            self.a.entry.value = text
            self.a.on_action("start")
            self.assertEqual(self.kept(), kept, text)
        self.assertIsNone(self.a.menu)

    def test_cancelled(self):
        self.page.sel = 1
        with mock.patch.object(custom_menus, "pick_file", lambda *a: None):
            self.a.on_action("a")
        self.assertEqual((self.kept(), self.a.menu), (None, self.page))


del Base

if __name__ == "__main__":
    unittest.main()
