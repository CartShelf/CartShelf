"""Fewest clicks (owner's rule, 2026-11-28: "do not add [steps] without asking me. Especially going to whole new pages just for 2 UI
options"): pages of one row open what is on them, and This game's rows stay within the 7-row page."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import menus, ra_menus  # noqa: E402


class Accounts(unittest.TestCase):
    def test_retroachievements_alone_opens_its_own_page(self):
        """The phone and the TV: Accounts was a page with one row (RetroAchievements)."""
        own = menus.Menu("RetroAchievements", [])
        with mock.patch.object(menus, "_art", lambda: None), mock.patch.object(menus, "knulli_build", lambda app: False), \
                mock.patch.object(ra_menus, "page", lambda app: own):
            self.assertIs(menus.accounts(SimpleNamespace()), own)

    def test_more_than_one_account_keeps_the_page(self):
        with mock.patch.object(menus, "_art", lambda: None), mock.patch.object(menus, "knulli_build", lambda app: True):
            got = menus.accounts(SimpleNamespace())
        self.assertEqual(got.title, "Accounts")
        self.assertEqual([i.label for i in got.items], ["RetroAchievements", "Moonlight streaming", "Port store key"])   # (port store, 2026-12-14)


class ThisGame(unittest.TestCase):
    """Owner's pick A + A2 (2026-11-28): Folder is one inline row, Cart colour left This game (Y on the shelf), and the RA session's
    Achievements row sits right after Favorite; still 7 rows at most on every build, in a folder too."""

    def make(self, profile, device):
        import shutil
        import tempfile
        import pygame
        from cartshelf import folders
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(pygame.quit)
        for sid, n in (("gba", "Amber.gba"), ("ports", "Quest.sh")):
            (tmp / "roms" / sid).mkdir(parents=True)
            (tmp / "roms" / sid / n).write_bytes(b"x")
        for p in (mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": profile}), mock.patch.object(menus, "on_device", return_value=device),
                  mock.patch("cartshelf.pc.sources", lambda *a: []), mock.patch("cartshelf.pc.esde_install", return_value=None),
                  mock.patch.object(ra_menus, "game_row", lambda app, game: menus.Item("Achievements   15 / 40", "submenu", action=lambda: None))):
            p.start()
            self.addCleanup(p.stop)
        app = App(load_config(str(tmp / "roms"), str(tmp / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        game = app.library["gba"][0]
        fid = folders.new(app.cfg.data_dir, "Car games", None, [game.key])
        app.build_shelves()
        return app, game, folders.shelf_id(fid)

    def rows(self, app, sid):
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        return [i.label for i in menus.this_game(app, app.game).items]

    def test_seven_rows_at_most_with_achievements(self):
        for profile, device in (("rg34xx-sp", True), ("pc", False), ("desktop-dev", False)):
            app, game, folder = self.make(profile, device)
            for sid in ("gba", "ports", folder):
                if sid not in [s.id for s in app.shelves]:
                    continue
                got = self.rows(app, sid)
                self.assertLessEqual(len(got), 8, (profile, sid, got))     # This game may have 8 rows (owner: "Allow 8 rows"; Download art 2026-12-21)
                self.assertEqual(got[:2], ["Favorite", "Achievements   15 / 40"], (profile, sid))
                self.assertNotIn("Cart colour", got)
                self.assertFalse([r for r in got if r.startswith(("Add to folder", "Remove from"))], got)
                self.assertIn("Folder", got)

    def test_file_names_on_the_shelf_s_own_settings(self):
        """Owner's pick A (2026-11-28): the whole shelf's file names setting is not on a game's Info card; it is the shelf's, inline."""
        from cartshelf import file_names, hold_menu
        app, game, folder = self.make("rg34xx-sp", True)
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        lib = next(i for i in menus.main_menu(app).items if i.label == "Games & Library").action()
        shelves = next(i for i in lib.items if i.label == "Shelves").action().load()
        row = next(i for i in shelves.items if i.label.startswith("File names on "))
        self.assertLessEqual(len(shelves.items), 7)
        self.assertEqual(row.kind, "choice")
        row.change(file_names.SHELF)
        self.assertEqual(file_names.shelf_choice(app, "gba"), file_names.SHELF)
        app.enter_shelf([s.id for s in app.shelves].index(folder))                   # a folder isn't a system: none
        shelves = next(i for i in next(i for i in menus.main_menu(app).items if i.label == "Games & Library").action().items
                       if i.label == "Shelves").action()
        self.assertFalse([i for i in shelves.items if i.label.startswith("File names on ")])
        pc, _, _ = self.make("pc", False)
        held = hold_menu.system_menu(pc, next(s for s in pc.shelves if s.id == "gba"))
        self.assertIn("File names on Game Boy Advance", [i.label for i in held.items])
        self.assertLessEqual(len(held.items), 7)


if __name__ == "__main__":
    unittest.main()
