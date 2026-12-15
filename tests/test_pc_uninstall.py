"""pc/uninstall.py (owner, 2026-11-23): hand-overs only. No link is ever opened here: launcher.open_uri is stubbed."""
import ast
import inspect
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from cartshelf import launcher, menus, systems
from cartshelf.library import LinkGame
from cartshelf.pc import uninstall

STEAM = next(s for s in systems.PC_SYSTEMS if s.id == "steam")
EPIC = next(s for s in systems.PC_SYSTEMS if s.id == "epic")


def game(key="steam:1234", system=STEAM, title="Lantern Harbor"):
    return LinkGame(system, Path("C:/x"), title, None, key, uri="steam://rungameid/1234")


class Base(unittest.TestCase):
    def setUp(self):
        self.notes = []
        self.app = NS(build="pc", kiosk=NS(locked=False), cfg=NS(dry_run=False, demo=False), menu=None, _epic_poll=None,
                      notify=lambda text, s=0: self.notes.append(text))
        p = mock.patch.object(launcher, "open_uri", return_value=(True, ""))
        self.open = p.start()
        self.addCleanup(p.stop)
        p = mock.patch("os.startfile", create=True, side_effect=AssertionError("a real link"))
        p.start()
        self.addCleanup(p.stop)

    def row(self, page, label):
        return next(i for i in page.items if i.label == label)


class AppidTests(Base):
    def test_digits_only(self):
        self.assertEqual(uninstall.appid_of(game()), "1234")
        for key in ("steam:", "steam:12a", "steam:-5", "steam:1/../2", "steam:1?x", "steam: 12", "steam:12\n", "steam:1 2",
                    "steam:%31", "steam:\u0661\u0662", "steam:12345678901", "epic:1234", "1234", None):
            self.assertIsNone(uninstall.appid_of(game(key=key)), repr(key))
        for bad in ("", "x", "1\n", "1&2", "\u0661", 5, None):
            with self.assertRaises(ValueError):
                uninstall.steam_link(bad)
        self.assertEqual(uninstall.steam_link("1234"), "steam://uninstall/1234")

    def test_other_games_have_no_row(self):
        for g in (game(system=EPIC), game(system=EPIC, key="epic:1"), NS(system=systems.BY_ID["gba"], key="gba:a.gba", title="A"),
                  game(key="steam:abc")):
            self.assertEqual(uninstall.steam_items(self.app, g), [])

    def test_not_in_kiosk_or_on_other_builds(self):
        for build, locked in (("lite", False), ("android", False), ("pc", True)):
            self.app.build, self.app.kiosk.locked = build, locked
            self.assertEqual(uninstall.steam_items(self.app, game()), [])
            self.assertEqual(uninstall.program_items(self.app, game(), lambda: None), [])
            page = uninstall.steam_page(self.app, game())      # a page left open while it locked
            self.row(page, "Open Steam's uninstall").action()
        self.open.assert_not_called()


class SteamTests(Base):
    def test_as_drawn_and_on_cancel(self):
        row, = uninstall.steam_items(self.app, game())
        self.assertEqual((row.label, row.kind), ("Uninstall in Steam...", "submenu"))
        page = row.action().load()
        self.assertEqual(page.title, "Uninstall Lantern Harbor?")
        self.assertEqual([i.label for i in page.items], ["Cancel", "Open Steam's uninstall"])
        self.assertEqual(page.paragraph, ("Steam opens and asks you again.", "Saves that are only on this PC may be lost."))
        self.assertEqual(page.items[page.sel].label, "Cancel")
        self.open.assert_not_called()

    def test_a_long_title_keeps_its_question_mark(self):
        title = uninstall.steam_page(self.app, game(title="Very Long Name " * 9)).title
        self.assertLessEqual(len(title), 56)
        self.assertTrue(title.startswith("Uninstall Very Long Name") and title.endswith("...?"))

    def test_cancel_goes_back_and_opens_nothing(self):
        page = uninstall.steam_page(self.app, game())
        page.parent = parent = menus.Menu("This game", [])
        self.app.menu = page
        self.row(page, "Cancel").action()
        self.assertIs(self.app.menu, parent)
        self.open.assert_not_called()

    def test_the_one_link_and_nothing_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp, "steamapps", "appmanifest_1234.acf")
            rec.parent.mkdir()
            rec.write_text("x")
            with mock.patch.object(uninstall, "manifest", return_value=rec):
                self.row(uninstall.steam_page(self.app, game()), "Open Steam's uninstall").action()
            self.open.assert_called_once_with("steam://uninstall/1234")
            self.assertTrue(rec.is_file())
            self.assertFalse(self.app._epic_poll())          # still installed: no rescan, the shelf stays

    def test_failed_or_dry_run(self):
        self.open.return_value = (False, "x")
        with mock.patch.object(uninstall, "manifest", return_value=Path("C:/nowhere/steamapps/a.acf")):
            self.row(uninstall.steam_page(self.app, game()), "Open Steam's uninstall").action()
            self.assertEqual(self.notes, ["Couldn't open Steam"])
            self.assertIsNone(self.app._epic_poll)
            self.open.reset_mock()
            for name in ("dry_run", "demo"):
                self.app.cfg = NS(dry_run=name == "dry_run", demo=name == "demo")
                self.row(uninstall.steam_page(self.app, game()), "Open Steam's uninstall").action()
        self.open.assert_not_called()
        self.assertTrue(self.notes[-1].startswith("Dry run"))


class AfterwardsTests(Base):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rec = Path(tmp.name, "lib", "steamapps", "appmanifest_1234.acf")
        self.rec.parent.mkdir(parents=True)
        self.rec.write_text("x")
        self.now = 0.0

    def watch(self):
        uninstall.watch(self.app, self.rec, clock=lambda: self.now)

    def polls(self, seconds):
        self.now += seconds
        return self.app._epic_poll()

    def test_one_rescan_once_the_record_is_gone(self):
        self.watch()
        self.assertFalse(self.polls(5))
        self.rec.unlink()
        self.assertFalse(self.polls(1))                      # not looked at every frame
        self.assertTrue(self.polls(3))
        self.assertIsNone(self.app._epic_poll)               # and only once

    def test_a_missing_drive_is_not_an_uninstall(self):
        self.watch()
        self.rec.parent.rename(self.rec.parent.with_name("unplugged"))
        for _ in range(5):
            self.assertFalse(self.polls(5))
        self.rec.parent.with_name("unplugged").rename(self.rec.parent)
        self.assertFalse(self.polls(5))
        with mock.patch.object(Path, "is_dir", side_effect=OSError):
            self.assertFalse(uninstall.gone(self.rec))

    def test_it_gives_up(self):
        self.watch()
        self.polls(uninstall.GIVE_UP + 10)
        self.assertIsNone(self.app._epic_poll)

    def test_after_a_long_pause_one_look_at_once(self):
        """Paused / behind a game nothing calls it (below); the first call back looks, however long it was."""
        self.watch()
        self.rec.unlink()
        self.assertTrue(self.polls(uninstall.GIVE_UP * 3))
        self.assertIsNone(self.app._epic_poll)

    def test_no_thread_or_timer_of_its_own(self):
        with mock.patch("threading.Thread", side_effect=AssertionError), mock.patch("threading.Timer", side_effect=AssertionError):
            self.watch()
            self.polls(5)

    def test_the_app_never_calls_it_while_paused(self):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        import pygame
        from cartshelf import config
        from cartshelf.app import App
        from cartshelf.pc import pause
        with tempfile.TemporaryDirectory() as tmp, mock.patch("cartshelf.pc.sources", return_value=[]),                 mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "pc"}):
            app = App(config.load_config(tmp, str(Path(tmp, "data")), True, True, 1, False), headless=True)
            self.addCleanup(pygame.quit)
            app._epic_poll, w = mock.Mock(return_value=False), mock.Mock()
            app.nap = pause.Nap(app, w)
            pygame.event.clear()
            with mock.patch.object(pause, "WAKE", 0.01):
                w.paused.return_value = True
                for _ in range(5):
                    app.step()
                app._epic_poll.assert_not_called()
                w.paused.return_value = False
                app.step()
            app._epic_poll.assert_called_once()

    def test_the_epic_poll_goes_on(self):
        epic = self.app._epic_poll = mock.Mock(return_value=True)
        self.watch()
        self.assertTrue(self.polls(1))
        self.rec.unlink()
        epic.return_value = False
        self.assertTrue(self.polls(5))
        self.assertIs(self.app._epic_poll, epic)

    def test_two_at_once(self):
        other = self.rec.with_name("appmanifest_77.acf")
        other.write_text("x")
        self.watch()
        uninstall.watch(self.app, other, clock=lambda: self.now)
        self.rec.unlink()
        self.assertTrue(self.polls(5))
        other.unlink()
        self.assertTrue(self.polls(5))
        for _ in range(3):
            if self.app._epic_poll is None:
                break
            self.assertFalse(self.polls(5))

    def test_finding_the_record(self):
        from cartshelf.pc import steam
        root = self.rec.parents[1]
        with mock.patch.object(steam, "find_root", return_value=root):
            self.assertEqual(uninstall.manifest("1234"), self.rec)
            self.assertIsNone(uninstall.manifest("999"))
        with mock.patch.object(steam, "find_root", return_value=None):
            self.assertIsNone(uninstall.manifest("1234"))

    def test_no_record_no_watch(self):
        uninstall.watch(self.app, None)
        self.assertIsNone(self.app._epic_poll)


class ProgramTests(Base):
    def test_windows_page_only(self):
        made = []
        row, = uninstall.program_items(self.app, game(title="Paint Planet"), lambda: made.append(1) or "the question")
        self.assertEqual(row.label, "Remove or uninstall...")
        page = row.action().load()
        self.assertEqual([i.label for i in page.items], ["Cancel", "Remove from CartShelf", "Open Windows' Installed apps"])
        self.assertEqual(page.items[page.sel].label, "Cancel")
        self.assertEqual(self.row(page, "Remove from CartShelf").help,
                         "Removes the shelf entry only. The program stays installed.")
        self.assertEqual(made, [])
        self.open.assert_not_called()
        self.assertEqual(self.row(page, "Remove from CartShelf").action(), "the question")
        self.open.assert_not_called()
        self.row(page, "Open Windows' Installed apps").action()
        self.open.assert_called_once_with("ms-settings:appsfeatures")
        self.assertIsNone(self.app._epic_poll)

    def test_the_module_can_delete_and_start_nothing(self):
        tree = ast.parse(inspect.getsource(uninstall))
        names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | \
                {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertFalse(names & {"unlink", "rmtree", "remove_program", "rmdir", "startfile", "Popen", "run", "call", "winreg"})
        self.assertFalse(mods & {"os", "subprocess", "shutil", "winreg", "ctypes"})


class RowTests(unittest.TestCase):
    """This game's real pages on the real (headless) PC app: the uninstall row last, 7 rows at most, nothing on other builds."""

    def app_for(self, profile, games):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        import pygame
        from cartshelf import config
        from cartshelf.app import App
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name, "gba")
        roms.mkdir()
        (roms / "A.gba").write_bytes(b"")
        with mock.patch("cartshelf.pc.sources", return_value=[lambda: {"steam": games}]), \
                mock.patch("cartshelf.pc.installed_launchers", return_value={"steam"}), \
                mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": profile}):
            app = App(config.load_config(tmp.name, str(Path(tmp.name, "data")), True, True, 1, False), headless=True)
        self.addCleanup(pygame.quit)
        return app

    def rows(self, app, g):
        return [i.label for i in menus.this_game(app, g).items]

    def test_steam_rom_and_epic(self):
        app = self.app_for("pc", [game()])
        rows = self.rows(app, game())
        self.assertEqual(rows[-1], "Uninstall in Steam...")
        self.assertNotIn("Emulator", rows)
        for name, shelf in (("steam", None), ("folder", NS(id="folder-x", title="Mine"))):
            if shelf is None:
                app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.id == "steam"))
                got = self.rows(app, game())
                self.assertIn("Steam cart shape", got)
            else:
                with mock.patch.object(type(app), "shelf", mock.PropertyMock(return_value=shelf)):
                    got = self.rows(app, game())
                self.assertTrue({"Folder", "New folder..."} & set(got), got)      # one inline Folder row (owner's pick A, 2026-11-28)
            self.assertLessEqual(len(got), 7, name)
            self.assertEqual(got[-1], "Uninstall in Steam...", name)
        rom = self.rows(app, app.library["gba"][0])
        self.assertIn("Emulator", rom)
        self.assertFalse([r for r in rom if "ninstall" in r])
        epic = self.rows(app, game(key="epic:1", system=EPIC))
        self.assertIn("Emulator", epic)                       # unchanged in this version
        self.assertFalse([r for r in epic if "ninstall" in r])

    def test_locked_kiosk_shows_none_of_it(self):
        app = self.app_for("pc", [game()])
        with mock.patch.object(type(app.kiosk), "locked", mock.PropertyMock(return_value=True)):
            self.assertNotIn("Uninstall in Steam...", self.rows(app, game()))

    def test_the_handheld_imports_and_shows_nothing(self):
        app = self.app_for("rg34xx-sp", [])
        self.assertIsNone(app.pc_menus)
        rows = self.rows(app, app.library["gba"][0])
        self.assertIn("Emulator", rows)
        self.assertFalse([r for r in rows if "ninstall" in r])


if __name__ == "__main__":
    unittest.main()
