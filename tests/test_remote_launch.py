"""Remote launch hook (2026-11-21): test sessions start games THROUGH CartShelf by writing
/tmp/cartshelf_launch; CartShelf answers in /tmp/cartshelf_launch.result."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class RemoteLaunchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.roms = base / "roms"
        for sid, name in (("gba", "Cart.gba"), ("nes", "Other.nes")):
            (self.roms / sid).mkdir(parents=True)
            (self.roms / sid / name).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(self.roms), str(base / "data"), dry_run=True, windowed=True, scale=1)
        self.app = App(cfg, headless=True)
        self.inbox = base / "tmp"
        self.inbox.mkdir()
        self.app.remote_dir = self.inbox
        self.launched = []
        real = self.app.launch

        def spy(game):
            # "started" must already be there while the game runs
            self.launched.append((game.path, self.result()))
            real(game)
        self.app.launch = spy
        self.now = 100.0

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def ask(self, text):
        (self.inbox / "cartshelf_launch").write_text(text, encoding="utf-8")
        self.now += 1.0
        self.app.check_remote_launch(self.now)

    def result(self):
        f = self.inbox / "cartshelf_launch.result"
        return f.read_text(encoding="utf-8").strip() if f.exists() else None

    def test_a_rom_path_launches_that_game_and_reports_back(self):
        path = self.roms / "gba" / "Cart.gba"
        self.ask(str(path))
        self.assertEqual(len(self.launched), 1)
        self.assertEqual(Path(self.launched[0][0]).resolve(), path.resolve())
        self.assertEqual(self.launched[0][1], f"started {self.launched[0][0]}")
        self.assertEqual(self.result(), "exited dry-run")
        self.assertFalse((self.inbox / "cartshelf_launch").exists())   # read once, then gone

    def test_system_and_path_with_a_tab(self):
        path = self.roms / "nes" / "Other.nes"
        self.ask(f"nes\t{path}\n")
        self.assertEqual(len(self.launched), 1)
        self.ask(f"gba\t{path}")                       # wrong system: refused
        self.assertEqual(len(self.launched), 1)
        self.assertTrue(self.result().startswith("error not in the library"))

    def test_unknown_or_outside_paths_are_refused(self):
        self.ask(str(self.roms / "gba" / "Missing.gba"))
        self.assertTrue(self.result().startswith("error not in the library"))
        self.ask("/etc/passwd")
        self.assertTrue(self.result().startswith("error not under"))
        self.ask(str(self.roms / ".." / "roms" / ".." / "secret.sh"))
        self.assertTrue(self.result().startswith("error not under"))
        self.ask("   ")
        self.assertEqual(self.result(), "error empty request")
        self.assertEqual(self.launched, [])

    def test_open_menu_is_closed_first(self):
        self.app.open_menu()
        self.assertIsNotNone(self.app.menu)
        self.ask(str(self.roms / "gba" / "Cart.gba"))
        self.assertIsNone(self.app.menu)
        self.assertEqual(len(self.launched), 1)

    def test_checked_at_most_twice_a_second(self):
        path = self.roms / "gba" / "Cart.gba"
        self.app.check_remote_launch(self.now)
        (self.inbox / "cartshelf_launch").write_text(str(path), encoding="utf-8")
        self.app.check_remote_launch(self.now + 0.1)   # too soon: left for the next check
        self.assertEqual(self.launched, [])
        self.app.check_remote_launch(self.now + 0.6)
        self.assertEqual(len(self.launched), 1)

    def test_off_on_a_pc(self):
        self.app.remote_dir = None
        (self.inbox / "cartshelf_launch").write_text(str(self.roms / "gba" / "Cart.gba"))
        self.app.check_remote_launch(self.now + 5)
        self.assertEqual(self.launched, [])


if __name__ == "__main__":
    unittest.main()
