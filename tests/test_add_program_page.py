"""Add a program on one page (owner's pick A, 2026-11-25). Made-up programs; the picker, the icon and the rescan are stand-ins; nothing is started."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import folders, menu_look, menus, pointer, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.pc import custom, custom_menus  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        (self.base / "roms" / "nes").mkdir(parents=True)
        (self.base / "roms" / "nes" / "Alpha.nes").write_bytes(b"x")
        self.prog = self.put("My Tools/Pinecone Paint.exe")
        self.icon = pygame.Surface((32, 48), pygame.SRCALPHA)
        self.picked = None
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible"),
                  mock.patch.object(custom_menus, "pick_file", lambda *a: self.picked), mock.patch.object(custom, "program_icon", lambda p: self.icon),
                  mock.patch("subprocess.Popen", side_effect=AssertionError("started")), mock.patch("os.startfile", create=True, side_effect=AssertionError("started"))):
            p.start()
            self.addCleanup(p.stop)
        self.a = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
        self.a.cfg.animations = False
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        self.refreshed = mock.Mock()
        p = mock.patch.object(custom_menus, "refresh", self.refreshed)
        p.start()
        self.addCleanup(p.stop)
        self.parent = custom_menus.add_menu(self.a).load()
        self.a.menu = self.parent
        self.press("Add a program")
        self.m = self.a.menu

    def put(self, rel):
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"MZ")
        return p

    def press(self, label):
        self.a.menu.sel = next(i for i, it in enumerate(self.a.menu.items) if it.label == label)
        self.a.on_action("a")
        self.draw()

    def draw(self):
        for _ in range(2):
            self.a.render()

    def choose(self, path):
        self.picked = str(path) if path else None
        self.m.sel = 0
        self.a.on_action("a")
        self.draw()

    def labels(self):
        return [i.label for i in self.m.items]

    def programs(self):
        return [(p["name"], p["target"], p["where"]) for s in custom.load(self.a.cfg.data_dir)["shelves"] for p in s["programs"]]


class Page(Base):
    def test_before_anything_is_picked(self):
        self.assertEqual((self.labels(), self.m.sel), (["Choose...", "Name", "Show it on", "Add it"], 0))
        self.assertEqual(self.m.items[-1].says(), "Pick a program first")
        for key in ("down", "up", "r", "l"):
            self.a.on_action(key)
            self.draw()
            self.assertEqual(self.m.sel, 0, key)                    # nothing else can be chosen
        self.assertEqual([a for _, k, a in pointer._shown if k == "row"], [0])

    def test_three_presses(self):
        """A, pick, A."""
        self.choose(self.prog)
        self.assertEqual((self.labels()[0], self.m.sel, self.m.items[-1].says()), ("Change...", 3, "Add Pinecone Paint"))
        self.assertEqual(self.m.items[0].card(), (self.icon, "Pinecone Paint", str(self.prog)))
        self.a.on_action("a")
        self.assertIsNone(self.a.menu)
        self.assertEqual(self.programs(), [("Pinecone Paint", str(self.prog), "systems")])
        self.refreshed.assert_called_once_with(self.a, "Added Pinecone Paint")

    def test_the_picker_cancelled(self):
        self.choose(None)
        self.assertEqual((self.a.menu, self.m.sel, self.labels()[0]), (self.m, 0, "Choose..."))
        self.choose(self.prog)
        self.choose(None)                                          # cancelled later: the one before stays
        self.assertEqual(self.m.items[0].card()[2], str(self.prog))

    def test_typed(self):
        self.a.on_action("y")
        self.assertIsNotNone(self.a.entry)
        self.a.entry.value = f'  "{self.prog}" '
        self.a.on_action("start")
        self.draw()
        self.assertEqual((self.a.entry, self.m.sel, self.m.items[0].card()[1]), (None, 3, "Pinecone Paint"))
        self.m.sel = 1
        self.a.on_action("y")                                      # only on the card
        self.assertIsNone(self.a.entry)

    def test_the_keyboard_left(self):
        self.a.on_action("y")
        self.a.on_action("select")
        self.assertEqual((self.a.entry, self.a.menu, self.labels()[0]), (None, self.m, "Choose..."))

    def test_what_is_refused_is_said_and_changes_nothing(self):
        for text in (str(self.base / "gone.exe"), str(self.put("a.txt")), "C:\\", "x", "\0.exe", str(self.base)):
            self.a.on_action("y")
            self.a.entry.value = text
            self.a.on_action("start")
            self.draw()
            self.assertEqual((self.labels()[0], self.m.sel), ("Choose...", 0), text)
            self.assertNotIn("Opens Windows", self.m.items[0].help)
        self.choose(self.prog)
        self.assertIn("Opens Windows", self.m.items[0].help)       # (said no more)

    def test_a_name_of_ones_own_stays(self):
        self.choose(self.prog)
        other = self.put("Other.exe")
        self.choose(other)
        self.assertEqual(self.m.items[0].card()[1], "Other")       # the name was the file's: it follows
        self.m.items[1].change("Mine")
        self.choose(self.prog)
        self.assertEqual((self.m.items[0].card()[1], self.m.items[-1].says()), ("Mine", "Add Mine"))
        self.m.items[1].change("   ")
        self.assertEqual(self.m.items[-1].says(), "Add Pinecone Paint")

    def test_nothing_typed_is_lost_when_adding_fails(self):
        self.choose(self.prog)
        self.m.items[1].change("Mine")
        self.prog.unlink()
        self.m.sel = 3
        self.a.on_action("a")
        self.draw()
        self.assertIs(self.a.menu, self.m)
        self.assertIn("Not found", self.a.toast[0])
        self.assertEqual((self.m.items[0].card()[1], self.programs()), ("Mine", []))
        self.refreshed.assert_not_called()
        with mock.patch.object(custom, "save", side_effect=OSError("full")):
            self.prog.write_bytes(b"MZ")
            self.a.on_action("a")
        self.assertIs(self.a.menu, self.m)
        self.a.on_action("a")
        self.assertEqual(len(self.programs()), 1)

    def test_into_a_folder(self):
        folders.new(self.a.cfg.data_dir, "Tools", folders.COLOURS[0][0], [])
        self.a.menu = self.parent
        self.press("Add a program")
        self.m = self.a.menu
        self.choose(self.prog)
        self.m.sel = 2
        self.a.on_action("right")                                  # in a folder
        self.draw()
        self.assertEqual((self.labels(), self.m.sel), (["Change...", "Name", "Show it on", "Folder", "Add it"], 2))
        self.m.sel = 3
        self.a.on_action("right")                                  # New folder...
        self.draw()
        self.assertEqual(self.labels()[-2:], ["New folder's name", "Add it"])
        self.assertEqual(sorted(a for _, k, a in pointer._shown if k == "row"), [0, 1, 2, 3, 4, 5])
        self.assertLess(max(r.bottom for r, k, _ in pointer._shown if k == "row"), menu_look.Px(menu_look.HELP_Y) - menu_look.Px(10))
        self.press("Add it")
        self.assertEqual(self.programs()[0][2], "folder")

    def test_b_goes_back_and_adds_nothing(self):
        self.choose(self.prog)
        self.a.on_action("b")
        self.assertIs(self.a.menu, self.parent)
        self.assertEqual(self.programs(), [])

    def test_an_odd_icon(self):
        with mock.patch.object(custom, "program_icon", side_effect=ZeroDivisionError):
            self.choose(self.prog)
        self.assertEqual(self.m.items[0].card()[:2], (None, "Pinecone Paint"))
        for size in ((1, 400), (400, 1), (256, 256)):
            self.icon = pygame.Surface(size, pygame.SRCALPHA)
            self.choose(self.prog)


class Mouse(Base):
    def click(self, pos):
        for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            self.a.pointer.handle(self.a, pygame.event.Event(t, pos=pos, button=1, touch=False))
        self.draw()

    def rows(self):
        return {a: r for r, k, a in pointer._shown if k == "row"}

    def test_the_card_the_hint_the_button(self):
        self.draw()
        self.picked = str(self.prog)
        hints = {a: r for r, k, a in pointer._shown if k == "hint"}
        self.click(hints["Y"].center)
        self.assertIsNotNone(self.a.entry)
        self.a.on_action("select")
        self.draw()
        self.click((self.a.canvas.get_width() // 2, self.rows()[0].centery + 250))        # where the dim button is: nothing (or Back, as beside any row)
        self.a.menu = self.m
        self.draw()
        self.click(self.rows()[0].center)
        self.assertEqual(self.m.sel, 3)
        self.click(self.rows()[3].center)
        self.assertEqual((self.a.menu, len(self.programs())), (None, 1))

    def test_a_dim_row_is_nothing_to_choose(self):
        for i in (1, 2, 3):
            self.assertFalse(self.a.pointer._choose(self.a, i))
        self.assertEqual(self.m.sel, 0)


class Words(Base):
    def test_a_long_path_keeps_its_ends(self):
        f = menu_look.font(menu_look.Px(14))
        path = "C:\\" + "a rather long folder\\" * 12 + "pinecone.exe"
        got = menu_look._middle(path, f, menu_look.Px(400))
        self.assertTrue(got.startswith("C:\\") and got.endswith("pinecone.exe") and "..." in got)
        self.assertLessEqual(f.size(got)[0], menu_look.Px(400))
        self.assertEqual(menu_look._middle("C:\\x.exe", f, menu_look.Px(400)), "C:\\x.exe")


del Base

if __name__ == "__main__":
    unittest.main()
