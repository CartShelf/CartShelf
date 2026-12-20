"""Custom folders (owner, 2026-11-22; folders.py): shelves of the user's own holding games from any system, right after
Favorites / Recently Played, skipped by Up / Down, each game in its own cart or disc; both builds."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import folder_look, folders, menus, shelf_fx, sorting  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class FolderDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_make_fill_rename_colour_delete(self):
        a = folders.new(self.data, "Couch co-op", games=["nes:A.nes"])
        b = folders.new(self.data, "  ")
        self.assertEqual([f["name"] for f in folders.load(self.data)["folders"]], ["Couch co-op", "Folder"])
        folders.add(self.data, a, "gba:B.gba")
        folders.add(self.data, a, "gba:B.gba")                       # once only
        self.assertEqual(folders.load(self.data)["folders"][0]["games"], ["nes:A.nes", "gba:B.gba"])
        self.assertTrue(folders.holds(self.data, a, "gba:B.gba"))
        folders.remove(self.data, a, "nes:A.nes")
        folders.rename(self.data, a, "Party")
        folders.set_colour(self.data, a, (1, 2, 3))
        f = folders.load(self.data)["folders"][0]
        self.assertEqual((f["name"], f["colour"], f["games"]), ("Party", [1, 2, 3], ["gba:B.gba"]))
        folders.delete(self.data, b)
        self.assertEqual(len(folders.load(self.data)["folders"]), 1)
        self.assertNotEqual(folders.new(self.data, "Again"), a)        # ids never reused while one lives

    def test_a_broken_file_means_no_folders(self):
        folders.path_for(self.data).write_text("{not json", encoding="utf-8")
        self.assertEqual(folders.load(self.data)["folders"], [])

    def test_the_picture_is_a_folder_in_its_colour(self):
        pygame.init()
        from cartshelf import art
        art.reset_fonts()      # (fonts an earlier test's start-up opened went with its pygame.quit)
        fid = folders.new(self.data, "Couch co-op", (200, 40, 40))
        pic = folder_look.picture(self.data, folders.shelf_id(fid), 200)
        self.assertEqual(pic.get_height(), 200)
        self.assertEqual(pic.get_at((pic.get_width() // 2, 190))[:3], (200, 40, 40))
        self.assertIsNone(folder_look.picture(self.data, "folder-nope", 200))
        self.assertIsNone(folder_look.picture(self.data, "nes", 200))


class FolderShelfTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("nes", ["A.nes", "B.nes"]), ("snes", ["C.sfc"]), ("gba", ["D.gba"]), ("psx", ["E.cue"])):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"
        self.app = self.make()

    def make(self, profile="rg34xx-sp"):
        app = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile),
                  headless=True)
        app.cfg.animations = False
        return app

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def ids(self):
        return [s.id for s in self.app.shelves]

    def key(self, sid, i=0):
        return self.app.library[sid][i].key

    def mixed_folder(self):
        fid = folders.new(self.data, "Mix", games=[self.key("nes"), self.key("psx"), self.key("gba"), "steam:gone"])
        self.app.build_shelves()
        return folders.shelf_id(fid)

    def test_after_favorites_and_recents_in_the_order_made_whatever_the_sort(self):
        a = folders.new(self.data, "Zeta")
        b = folders.new(self.data, "Alpha", games=[self.key("snes")])
        self.app.state.favorites.append(self.key("nes"))
        self.app.state.recents.insert(0, self.key("gba"))
        for order in ("default", "az", "games", "year", "recent"):
            self.app.cfg.systems_sort = order
            self.app.build_shelves()
            self.assertEqual(self.ids()[:5], ["favorites", "recents", "all", folders.shelf_id(a), folders.shelf_id(b)],
                             order)                                    # All Games (play stats, 2026-11-22) before
        empty = next(s for s in self.app.shelves if s.id == folders.shelf_id(a))
        self.assertEqual(empty.games, [])                              # a new folder shows while empty

    def test_up_down_skips_folders(self):
        self.mixed_folder()
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index("nes"))
        seen = []
        for d in ("down", "up"):
            for _ in range(10):
                self.app.shelf_action(d)
                seen.append(self.app.shelf.id)
        self.assertFalse([s for s in seen if s.startswith("folder-") or s in sorting.PINNED])
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index(self.ids()[0]))         # from inside a folder: the nearest system
        self.app.shelf_action("down")
        self.assertFalse(self.app.shelf.id.startswith("folder-"))

    def test_each_game_keeps_its_own_shape_and_spacing_and_launch(self):
        sid = self.mixed_folder()
        shelf = next(s for s in self.app.shelves if s.id == sid)
        self.assertCountEqual([g.system.id for g in shelf.games], ["nes", "psx", "gba"])   # the missing one hidden
        self.assertEqual(set(shelf.medias), {"nes", "disc", "gba"})
        self.assertTrue(shelf.shaped)                                  # spaced by width: no overlaps
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index(sid))
        seen = []
        with mock.patch.object(shelf_fx, "_draw_item",
                               lambda r, c, g, kind, st, floor: seen.append((st["x"], r.art.get(g, st["h"]).get_width()))):
            shelf_fx.draw_media(self.app.renderer, self.app.canvas, self.app, self.app.shelf, 0)
        seen.sort()
        for (x1, w1), (x2, w2) in zip(seen, seen[1:]):
            self.assertGreaterEqual((x2 - w2 / 2) - (x1 + w1 / 2), -1)
        from cartshelf import launcher
        game = next(g for g in self.app.shelf.games if g.system.id == "psx")
        self.assertIn("psx", launcher.plan(self.app.cfg, game))        # starts as from its own shelf

    def test_add_to_folder_new_folder_remove_and_this_folder(self):
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index("snes"))
        game = self.app.game
        page = menus.this_game(self.app, game)
        self.assertIn("New folder...", [i.label for i in page.items])           # no folders yet (owner's pick A, 2026-11-28: one row)
        new = menus.new_folder_page(self.app, game)
        new.items[0].change("Couch co-op")
        new.items[2].action()
        sid = next(s for s in self.ids() if s.startswith("folder-"))
        self.assertEqual([g.key for g in next(s for s in self.app.shelves if s.id == sid).games], [game.key])
        other = self.app.library["nes"][0]
        row = next(i for i in menus.this_game(self.app, other).items if i.label == "Folder")   # inline: Left / Right
        row.load()
        self.assertEqual(row.value, "")                                 # in no folder
        row.change(sid[len(folders.PREFIX):])
        self.assertTrue(folders.holds(self.data, sid[len(folders.PREFIX):], other.key))
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index(sid))                   # inside the folder: None takes it out
        row = next(i for i in menus.this_game(self.app, self.app.game).items if i.label == "Folder")
        row.load()
        self.assertEqual(row.value, sid[len(folders.PREFIX):])
        self.app.menu = object()
        row.change("")
        self.assertIsNone(self.app.menu)                               # it left the folder in view: its menu closed
        self.assertEqual(len(next(s for s in self.app.shelves if s.id == sid).games), 1)
        self.app.mode = "home"
        self.app.home_i = self.ids().index(sid)
        tiles = [i.label for i in menus.main_menu(self.app).items]
        self.assertEqual(tiles[0], "This folder")
        self.assertLessEqual(len(tiles), 12)          # (the handheld's 4 x 3, 2026-12-18)
        this = menus.this_folder(self.app, self.app.shelves[self.app.home_i])
        this.items[0].change("Party night")
        self.assertIn("Party night", [s.title for s in self.app.shelves])
        this.items[1].change("176,64,64")
        delete = next(i for i in this.items if i.label == "Delete folder").action()
        delete.items[-1].action()
        self.assertFalse([s for s in self.ids() if s.startswith("folder-")])
        self.assertIn(game.key, [g.key for g in self.app.library["snes"]])   # its games stay

    def test_more_folders_page_keeps_seven_rows(self):
        for n in range(8):
            folders.new(self.data, f"F{n}")
        game = self.app.library["nes"][0]
        page = menus.add_to_folder(self.app, game)
        self.assertLessEqual(len(page.items), 7)
        more = next(i for i in page.items if i.label == "More folders").action()
        self.assertEqual([i.label for i in more.items[:3]], ["F5", "F6", "F7"])

    def test_the_folder_picture_on_the_systems_page_updates(self):
        fid = folders.new(self.data, "Couch co-op")
        self.app.build_shelves()
        sid = folders.shelf_id(fid)
        first = self.app.renderer.consoles._base(sid)
        self.assertEqual(first.get_width(), round(first.get_height() * folder_look.ASPECT))
        this = menus.this_folder(self.app, next(s for s in self.app.shelves if s.id == sid))
        this.items[1].change("64,140,84")
        again = self.app.renderer.consoles._base(sid)
        self.assertIsNot(first, again)                                 # redrawn in the new colour
        self.app.mode = "home"
        self.app.home_i = self.ids().index(sid)
        self.app.render()

    def test_no_folders_nothing_changes(self):
        self.assertFalse(folders.path_for(self.data).exists())
        self.assertEqual(self.ids(), ["all", "nes", "snes", "gba", "psx", "add"])   # All Games (on by default), the "+" bay
        self.assertNotIn("This folder", [i.label for i in menus.main_menu(self.app).items])

    def test_the_self_test_never_changes_folders(self):
        from cartshelf import selftest
        folders.new(self.data, "Keep me", games=[self.key("nes")])
        before = folders.path_for(self.data).read_bytes()
        with mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "rg34xx-sp"}):
            code = selftest.run(self.data, self.roms, profile="rg34xx-sp")
        self.assertEqual(code, 0, (self.data / selftest.REPORT).read_text(encoding="utf-8"))
        self.assertEqual(folders.path_for(self.data).read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
