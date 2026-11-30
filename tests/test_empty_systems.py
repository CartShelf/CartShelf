"""Empty systems (owner, 2026-11-21, both builds): a system whose ROM folder has no games is hidden on the
Systems page and in shelf navigation unless Interface > Show empty systems is on (saved in config.json,
off by default). A system shows as soon as it has games (after a rescan); if the system in view
disappears, the first visible one is chosen. Favourites / Recently Played follow the same rule."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class EmptySystemsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name) / "roms"
        for sid in ("nes", "gb", "snes"):          # three folders; only nes and gb have a game
            (self.roms / sid).mkdir(parents=True)
        (self.roms / "nes" / "A.nes").write_bytes(b"x")
        (self.roms / "gb" / "B.gb").write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, **kw):
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, **kw)
        return App(cfg, headless=True)

    @staticmethod
    def ids(app):
        return [s.id for s in app.shelves]

    def test_hidden_by_default_on_the_handheld_and_the_pc_builds(self):
        for profile in ("rg34xx-sp", "desktop-dev", "pc"):
            a = self.app(profile=profile)
            self.assertFalse(a.cfg.show_empty_systems, profile)
            ids = self.ids(a)
            self.assertIn("nes", ids, profile)
            self.assertIn("gb", ids, profile)
            self.assertNotIn("snes", ids, profile)
            for s in a.shelves:                      # nothing with 0 games, incl. Ports / PC launchers
                if s.id == "add":                    # the "+" bay (add_system.py)
                    continue
                self.assertTrue(s.games, (profile, s.id))
            pygame.quit()

    def test_the_setting_shows_them_all_and_is_saved(self):
        from cartshelf import menus
        a = self.app()
        item = menus.find_item(a, "Systems without games")       # (was the switch Show empty systems: owner's pick A, 2026-11-30)
        item.set("all")
        self.assertIn("snes", self.ids(a))
        self.assertTrue(load_config(str(self.roms), str(self.data), dry_run=True).show_empty_systems)
        item.set("hidden")
        self.assertNotIn("snes", self.ids(a))

    def test_a_system_appears_once_it_has_games(self):
        a = self.app()
        self.assertNotIn("snes", self.ids(a))
        (self.roms / "snes" / "C.sfc").write_bytes(b"x")
        a.rescan()
        if a.scanning is not None:                   # a rescan with its progress screen: let it finish
            for _ in range(600):
                a.update(1 / 60, 1000.0)
                if a.scanning is None:
                    break
        self.assertIn("snes", self.ids(a))

    def test_hiding_the_system_in_view_falls_back_to_the_first_visible(self):
        from cartshelf import menus
        a = self.app()
        item = menus.find_item(a, "Systems without games")       # (was the switch Show empty systems: owner's pick A, 2026-11-30)
        item.set("all")
        a.mode = "home"
        a.home_i = self.ids(a).index("snes")
        a.home_cam = float(a.home_i)
        item.set("hidden")                               # snes (in view) disappears
        self.assertEqual(a.home_i, 0)
        self.assertEqual(a.shelves[a.home_i].id, self.ids(a)[0])
        a.render()                                    # and the page draws
        # the same on an open shelf: back to the Systems page, first system
        item.set("all")
        a.mode = "home"
        a.enter_shelf(self.ids(a).index("snes"))
        item.set("hidden")
        self.assertEqual((a.mode, a.home_i), ("home", 0))
        a.render()

    def test_favourites_and_recents_only_with_games(self):
        a = self.app()
        self.assertFalse({"favorites", "recents"} & set(self.ids(a)))
        nes = a.library["nes"][0]
        a.state.favorites.append(nes.key)
        a.state.recents.insert(0, nes.key)
        a.build_shelves()
        self.assertTrue({"favorites", "recents"} <= set(self.ids(a)))

    def test_no_games_anywhere_never_crashes(self):
        for f in (self.roms / "nes" / "A.nes", self.roms / "gb" / "B.gb"):
            f.unlink()
        a = self.app()
        self.assertEqual(self.ids(a), [])
        for key in ("right", "left", "a", "b", "l", "r", "x"):
            a.on_action(key)
        a.render()


if __name__ == "__main__":
    unittest.main()
