"""Menus for the user's own programs and folders (pc/custom_menus.py, 2026-11-22; folders replace the user's own
shelves, owner 2026-11-22), driven with a stand-in App. No dialog opens (the file picker is replaced) and nothing is
started."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from cartshelf import folders  # noqa: E402
from cartshelf.menus import choosable  # noqa: E402
from cartshelf.pc import custom, custom_menus  # noqa: E402


class FakeApp:
    def __init__(self, data):
        self.cfg = SimpleNamespace(data_dir=data)
        self.build = "pc"
        self.notes, self.rescans, self.menu = [], 0, None
        self.systems = self.scan_systems = ()

    def notify(self, text, seconds=2.2):
        self.notes.append(text)

    def open_keyboard(self, title, value, done, secret=False):
        done(self.typed)

    def rescan(self, initial=False):
        self.rescans += 1


def item(menu, label):
    return next(i for i in menu.items if i.label == label)


class MenuTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.app = FakeApp(self.base / "data")
        self.prog = self.base / "Editor.exe"
        self.prog.write_bytes(b"MZ")
        for p in (mock.patch.object(custom, "program_icon", lambda path: None),
                  mock.patch("cartshelf.pc.installed_launchers", lambda: set()),
                  mock.patch("cartshelf.pc._DATA", [None])):   # refresh() sets it: keep that inside the test
            p.start()
            self.addCleanup(p.stop)

    def data(self):
        return self.app.cfg.data_dir

    def programs(self):
        """{folder name: [program titles]} as the user sees them (folders resolve the stored programs)."""
        by_key = {g.key: g for games in custom.games(self.data()).values() for g in games}
        return {name: [g.title for g in games] for _sid, name, _c, games in folders.shelves(self.data(), by_key)}

    def add_program(self, path, folder=None, new_name=None):
        page = custom_menus.add_program_page(self.app).load()
        self.app.menu = page
        self.type(page, f'"{path}"')
        item(page, "Show it on").change("folder")
        if folder is not None:
            item(page, "Folder").change(folder)
        if new_name is not None:
            item(page, "New folder's name").change(new_name)
        item(page, "Add it").action()
        return page

    def type(self, page, path):
        self.app.typed = path
        page.items[0].alt()

    def test_plus_offers_a_program_or_a_new_folder(self):
        for offered, more in ((False, []), (True, ["Add a system"])):           # add_system.py
            with mock.patch("cartshelf.add_system.offered", return_value=offered):
                page = custom_menus.add_menu(self.app)
            self.assertEqual([i.label for i in page.items], ["Add a program", "New custom folder"] + more)

    def test_first_program_makes_a_new_folder(self):
        page = custom_menus.add_program_page(self.app).load()
        self.type(page, str(self.prog))
        item(page, "Show it on").change("folder")
        self.assertEqual(item(page, "Folder").get(), custom_menus.NEW_FOLDER)     # no folders yet
        self.add_program(self.prog, new_name="Apps")
        self.assertEqual(self.programs(), {"Apps": ["Editor"]})
        self.assertEqual(self.app.rescans, 1)
        self.assertEqual(self.app.notes[-1], "Added Editor")

    def test_add_to_an_existing_folder_by_typed_path_and_by_picker(self):
        fid = folders.new(self.data(), "Tools")
        folders.new(self.data(), "Other")
        page = custom_menus.add_program_page(self.app).load()
        self.type(page, str(self.prog))
        item(page, "Show it on").change("folder")
        self.assertEqual(item(page, "Folder").get(), fid)                       # the first folder
        self.assertEqual([o[1] for o in item(page, "Folder").options], ["Tools", "Other", "New folder..."])
        page = self.add_program(self.prog, fid)
        self.assertEqual(item(page, "Name").get(), "Editor")
        other = self.base / "Tool.exe"
        other.write_bytes(b"MZ")
        page = custom_menus.add_program_page(self.app, fid).load()
        self.app.menu = page
        with mock.patch.object(custom_menus, "pick_file", lambda *a: str(other)):
            item(page, "Choose...").action()
        item(page, "Add it").action()
        self.assertEqual(self.programs(), {"Tools": ["Editor", "Tool"], "Other": []})
        # stored on the hidden storage shelf only, never on a shelf of its own
        self.assertEqual([s.id for s in custom.systems(self.data())], ["user-programs"])

    def test_bad_path_is_a_message_not_a_crash(self):
        page = custom_menus.add_program_page(self.app).load()
        self.app.menu = page
        self.type(page, str(self.base / "missing.exe"))
        self.assertTrue(page.items[0].help.startswith("Not found"))
        self.assertEqual([choosable(i) for i in page.items], [True, False, False, False])
        item(page, "Add it").action()                                             # (nothing can choose it: pressed all the same)
        self.assertIs(self.app.menu, page)
        self.assertTrue(self.app.notes[-1].startswith("Pick a program"))
        self.assertEqual(folders.load(self.data())["folders"], [])               # no folder made for nothing

    def test_program_menu_rename_picture_remove(self):
        self.add_program(self.prog, new_name="Apps")
        game = custom.games(self.data())["user-programs"][0]
        items = {i.label: i for i in custom_menus.game_items(self.app, game)}
        items["Rename"].change("Photo Editor")
        self.assertEqual(self.programs(), {"Apps": ["Photo Editor"]})
        pic = self.base / "mine.png"
        pic.write_bytes(b"x")
        page = items["Change picture"].action()
        with mock.patch.object(custom_menus, "pick_file", lambda *a: str(pic)):
            item(page, "My picture...").action()
        self.assertEqual(custom.load(self.data())["shelves"][0]["programs"][0]["picture"], str(pic))
        item(page, "Its own icon").action()
        self.assertIsNone(custom.load(self.data())["shelves"][0]["programs"][0]["picture"])
        self.assertNotIn("Remove from CartShelf", items)                        # one page further (pc/uninstall.py)
        last, = custom_menus.leave_items(self.app, game)
        confirm = item(last.action(), "Remove from CartShelf").action()
        self.app.menu = confirm
        item(confirm, "Remove it").action()
        self.assertEqual(self.programs(), {"Apps": []})
        self.assertEqual(folders.load(self.data())["folders"][0]["games"], [])  # out of its folder too
        self.assertTrue(self.prog.is_file())   # the program itself is never touched

    def test_old_shelves_become_folders_once(self):
        sid = custom.add_shelf(self.data(), "Creative", (176, 64, 64))
        key = custom.add_program(self.data(), sid, self.prog)
        custom.add_shelf(self.data(), "Empty one")
        self.assertEqual(custom.migrate(self.data()), 2)
        made = folders.load(self.data())["folders"]
        self.assertEqual([(f["name"], f["colour"], f["games"]) for f in made],
                         [("Creative", [176, 64, 64], [key]), ("Empty one", list(custom.DEFAULT_COLOUR), [])])
        self.assertEqual(custom.migrate(self.data()), 0)                          # once only
        self.assertEqual(len(folders.load(self.data())["folders"]), 2)
        self.assertEqual(self.programs()["Creative"], ["Editor"])                # same key: still resolves
        self.assertTrue(custom.load(self.data())["folders_done"])
        backup = custom.path_for(self.data()).with_name("custom_shelves.json" + custom.BACKUP_SUFFIX)
        old = json.loads(backup.read_text(encoding="utf-8"))                     # the old file, as it was
        self.assertNotIn("folders_done", old)
        self.assertEqual([s["name"] for s in old["shelves"]], ["Creative", "Empty one"])

    def test_backup_of_existing_folders_and_never_overwritten(self):
        folders.new(self.data(), "Mine")
        custom.add_shelf(self.data(), "Apps")
        before = folders.path_for(self.data()).read_text(encoding="utf-8")
        custom.migrate(self.data())
        fb = folders.path_for(self.data()).with_name("folders.json" + custom.BACKUP_SUFFIX)
        self.assertEqual(fb.read_text(encoding="utf-8"), before)
        sb = custom.path_for(self.data()).with_name("custom_shelves.json" + custom.BACKUP_SUFFIX)
        sb.write_text("kept", encoding="utf-8")
        custom._backup(custom.path_for(self.data()))
        self.assertEqual(sb.read_text(encoding="utf-8"), "kept")

    def test_nothing_to_move_is_fine(self):
        self.assertEqual(custom.migrate(self.data()), 0)
        self.assertFalse(custom.path_for(self.data()).exists())                  # nothing written

    def test_damaged_file_is_never_overwritten_by_the_move(self):
        custom.path_for(self.data()).parent.mkdir(parents=True)
        custom.path_for(self.data()).write_text("{broken", encoding="utf-8")
        self.assertEqual(custom.migrate(self.data()), 0)
        self.assertEqual(custom.path_for(self.data()).read_text(encoding="utf-8"), "{broken")

    def test_always_shown_and_subtitle(self):
        self.assertTrue(custom_menus.always_shown("add"))
        self.assertFalse(custom_menus.always_shown("user-u3"))                   # folders show programs now
        self.assertFalse(custom_menus.always_shown("gba"))
        self.assertEqual(custom_menus.subtitle(SimpleNamespace(id="add")), "programs, folders, systems")
        self.assertIsNone(custom_menus.subtitle(SimpleNamespace(id="gba")))

    def test_plus_bay_is_last_and_user_shelves_are_hidden(self):
        import pygame
        from cartshelf import pc, systems
        from cartshelf.systems import for_build
        sid = custom.add_shelf(self.data(), "Apps")
        with mock.patch.object(pc, "_DATA", [self.data()]):
            ids = [s.id for s in pc.visible_systems(for_build("pc"), installed=set())]
        self.assertEqual(ids[-1], "add")
        self.assertNotIn(sid, ids)                                                # never a shelf of its own
        self.assertIn(sid, systems.EXTRA)                                         # but known to the library cache
        self.assertEqual([f["name"] for f in folders.load(self.data())["folders"]], ["Apps"])   # moved
        pic = custom_menus.add_bay_picture(self.base / "add.png")
        img = pygame.image.load(str(pic))
        w, h = img.get_size()
        self.assertEqual(img.get_at((w // 2, h // 2))[3], 255)          # the + in the middle
        self.assertEqual(img.get_at((w // 4, h // 4))[3], 0)            # empty inside the bay
        self.assertEqual(custom_menus.add_system().name, "Add")

    def test_picker_is_none_off_windows(self):
        with mock.patch.object(custom_menus.sys, "platform", "linux"):
            self.assertIsNone(custom_menus.pick_file("t", custom_menus.PROGRAMS_FILTER))


if __name__ == "__main__":
    unittest.main()
