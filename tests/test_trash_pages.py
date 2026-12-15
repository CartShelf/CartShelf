"""Move to trash: the row, the confirm page (hold!) and the Trash pages (owner: "Yes, as drawn", 2026-11-23).
Temporary folders only."""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import temp_dirs  # noqa: E402

import pygame  # noqa: E402

from cartshelf import folders, menus, pointer, romdelete, trash_pages as tp  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class Base(unittest.TestCase):
    ON = ("lite", "pc", "android")
    NO_GAME_ROW = ()          # (these tests reach the trash through a game's row; OffTests pins the SP's real setting: no row)

    def setUp(self):
        # (removed last, tried again while the App's writers finish: WinError 145 on the folder itself, 2026-12-04)
        self.tmp = Path(os.path.realpath(temp_dirs.own(self)))
        self.roms = self.tmp / "roms"
        for sid in ("psx", "nes", "ports"):
            (self.roms / sid).mkdir(parents=True)
        for i in (1, 2, 3):
            (self.roms / "psx" / f"Echo (Track {i}).bin").write_bytes(b"x" * i * 1000)
        (self.roms / "psx" / "Echo.cue").write_text("".join(f'FILE "Echo (Track {i}).bin" BINARY\n' for i in (1, 2, 3)))
        for n in ("Alpha", "Bravo"):
            (self.roms / "nes" / f"{n}.nes").write_bytes(b"n" * 10)
        (self.roms / "ports" / "Port.sh").write_text("x")
        p = mock.patch.object(tp, "ON", self.ON)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(tp, "NO_GAME_ROW", self.NO_GAME_ROW)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(tp, "LOOK", 30)                      # (a busy PC: the tests never see "Looking..." by chance)
        p.start()
        self.addCleanup(p.stop)
        self.app = self.make()
        self.addCleanup(pygame.quit)
        self.held = set()
        p = mock.patch.object(self.app.input, "is_down", side_effect=lambda a: a in self.held)
        p.start()
        self.addCleanup(p.stop)

    def make(self):
        cfg = load_config(str(self.roms), str(self.tmp / "data"), dry_run=True, windowed=True)
        cfg.all_games_shelf, cfg.animations = True, False
        app = App(cfg, headless=True)
        app.cfg.animations, app.cfg.dry_run = False, False         # (no game is ever started in these tests)
        # (before the folder goes: its label threads end; full suite 2026-11-30, WinError 145 removing data/cache)
        self.addCleanup(lambda: self.assertTrue(app.renderer.art.stop(10.0)))
        return app

    def open(self, sid, title):
        self.app.page = self.app.menu = None
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index(sid))
        self.app.set_index([g.title for g in self.app.shelf.games].index(title))
        return self.app.game

    def labels(self, sid="psx", title="Echo"):
        return [i.label for i in menus.this_game(self.app, self.open(sid, title)).items]

    def confirm(self, sid="psx", title="Echo"):
        game = self.open(sid, title)
        tp.ask_move(self.app, game)
        self.assertIsNotNone(self.app.page)
        return game, self.app.page["draw"].__self__

    def hold(self, seconds, start=None):
        """A held for `seconds` on the page, frame by frame."""
        t = time.monotonic() if start is None else start
        self.held = {"a"}
        with mock.patch.object(tp.time, "monotonic", lambda: t):
            self.app.on_action("a")
        n = int(seconds * 60)
        for i in range(n + 1):
            if self.app.page is None:
                break
            self.app.update(1 / 60, t + min(seconds, i / 60))
        self.held = set()
        if self.app.page is not None:
            self.app.update(1 / 60, t + seconds)

    def files(self):
        return sorted(str(p.relative_to(self.roms)).replace(os.sep, "/") for p in self.roms.rglob("*")
                      if p.is_file() and romdelete.TRASH not in p.parts)


class RowTests(Base):
    def test_last_row_and_seven_at_most(self):
        got = self.labels()
        self.assertEqual(got[-1], "Move to trash...")
        self.assertLessEqual(len(got), 7)

    def test_where_it_isnt(self):
        self.assertNotIn("Move to trash...", self.labels("ports", "Port"))
        fid = folders.new(self.app.cfg.data_dir, "Mine", None, [self.app.library["psx"][0].key])
        self.app.build_shelves()
        got = self.labels(folders.shelf_id(fid), "Echo")                        # that page is full
        self.assertNotIn("Move to trash...", got)
        self.assertLessEqual(len(got), 7)
        with mock.patch.object(self.app.kiosk, "allows", return_value=False):
            self.assertNotIn("Move to trash...", self.labels())
        with mock.patch.object(tp, "ON", ("pc",)):
            self.assertNotIn("Move to trash...", self.labels())
        self.open("psx", "Echo")
        self.app.kiosk.enabled = True                                            # locked: the page shows Favorite only
        self.assertEqual([i.label for i in menus.this_game(self.app, self.app.game).load().items], ["Favorite"])

    def test_the_pc_says_recycle_bin_and_has_no_trash_page(self):
        with mock.patch.object(tp, "_build", return_value="pc"), mock.patch.object(tp, "ON", ("pc",)):
            self.assertEqual(tp.row(self.app, self.open("psx", "Echo"))[0].label, "Move to Recycle Bin...")
            self.assertEqual(tp.shelves_row(self.app), [])

    @unittest.skip("needs the Android files, not in this repository")
    def test_android_without_all_files_access_has_none(self):
        from cartshelf.android import storage
        game = self.open("psx", "Echo")
        with mock.patch.object(tp, "_build", return_value="android"):
            for on in (True, False):
                with mock.patch.object(storage, "has_all_files", return_value=on):
                    self.assertEqual(bool(tp.row(self.app, game)), on)


class OffTests(Base):
    ON = tp.ON
    NO_GAME_ROW = tp.NO_GAME_ROW

    def test_on_for_the_pc_and_the_sp(self):
        self.assertEqual(tp.ON, ("pc", "lite"))                    # the SP since sp_trash_check.py passed on it (2026-12-05)
        with mock.patch.object(tp, "_build", return_value="pc"):
            self.assertTrue(tp.enabled(self.app))
            self.assertEqual([i.label for i in tp.row(self.app, self.open("psx", "Echo"))], ["Move to Recycle Bin..."])
        with mock.patch.object(tp, "_build", return_value="android"):
            self.assertFalse(tp.enabled(self.app))                 # Android: still off until its own check
            self.assertEqual(tp.row(self.app, self.open("psx", "Echo")), [])
            self.assertNotIn("Move to trash...", self.labels())
            self.assertEqual(tp.shelves_row(self.app), [])

    def test_the_sp_trashes_through_storage_only(self):
        """Owner's pick A (2026-12-05, "Trash via Storage only"): the SP's trash is on, but a game's menu and hold sheet have no
        "Move to trash..." row (its game menu stays at 7 rows); Free up space moves a game, the Trash pages are as elsewhere."""
        from cartshelf import hold_menu
        self.assertEqual(tp.NO_GAME_ROW, ("lite",))
        with mock.patch.object(tp, "_build", return_value="lite"):
            game = self.open("psx", "Echo")
            self.assertTrue(tp.enabled(self.app))
            self.assertTrue(tp.uses_trash(self.app))
            self.assertEqual(tp.row(self.app, game), [])
            self.assertNotIn("Move to trash...", self.labels())
            self.assertEqual(hold_menu._leave(self.app, game), [])                # the hold sheet's last rows: no trash either
            from cartshelf import storage_clean
            with mock.patch.object(tp, "ask_move") as ask:                    # Free up space's way in: still there
                storage_clean._move(self.app, None, game)
            ask.assert_called_once()
            self.assertIs(ask.call_args[0][1], game)


class ConfirmTests(Base):
    def test_the_page_says_everything(self):
        game, page = self.confirm()
        self.assertEqual(page.red, "This takes the game out of your ROMs folder.")
        self.assertEqual(page.path, str(game.path))
        self.assertEqual([n for n, _ in page.files],
                         ["Echo.cue", "Echo (Track 3).bin", "Echo (Track 2).bin", "Echo (Track 1).bin"])
        self.assertIn("4 files", page.total)
        self.assertIn("can be put back", page.lines[0])
        self.assertIn("Saves", page.lines[-1])
        self.assertEqual(page.sel, 0)                                            # on Cancel
        for _ in range(2):
            self.app.render()

    def test_what_stays_is_said(self):
        (self.roms / "psx" / "Echo (Track 3).bin").unlink()
        _, page = self.confirm()
        self.assertIn("Echo (Track 3).bin: not found", page.lines[1])

    def test_cancel_back_start_and_short_presses_change_nothing(self):
        before = self.files()
        for act in ("a", "b", "start"):
            self.confirm()
            self.app.on_action(act)
            self.assertIsNone(self.app.page)
        self.confirm()
        self.app.on_action("right")
        for seconds in (0, 0.05, 0.5, 1.0, 1.4):
            self.hold(seconds)
            self.assertIsNotNone(self.app.page, seconds)
            self.assertEqual(self.app.page["draw"].__self__.part, 0.0, seconds)
        for act in ("y", "x", "select", "l", "r", "up", "down"):
            self.app.on_action(act)
            self.app.update(1 / 60, time.monotonic())
        self.assertEqual(self.files(), before)
        self.assertEqual(romdelete.entries([self.roms]), [])

    def test_holding_on_cancel_does_nothing(self):
        before = self.files()
        self.confirm()
        self.hold(3)
        self.assertEqual(self.files(), before)

    def test_a_held_from_before_the_page_does_nothing(self):
        before = self.files()
        self.held = {"a"}                                                        # still down from opening the page
        _, page = self.confirm()
        self.app.on_action("right")
        t = time.monotonic()
        for i in range(300):
            self.app.update(1 / 60, t + i / 60)
        self.assertEqual(self.files(), before)
        self.assertEqual(page.part, 0.0)

    def test_hold_for_one_and_a_half_seconds(self):
        self.app.state.favorites.append("psx:Echo.cue")
        game, page = self.confirm()
        key = game.key
        self.app.on_action("right")
        self.hold(0.75)
        self.assertEqual(romdelete.entries([self.roms]), [])
        self.hold(1.6)
        self.assertIsNone(self.app.page)
        self.assertEqual(self.files(), ["nes/Alpha.nes", "nes/Bravo.nes", "ports/Port.sh"])
        self.assertEqual(self.app.toast[0], "Echo: in the trash")
        self.assertNotIn(key, [g.key for v in self.app.library.values() for g in v])
        self.assertEqual(self.app.mode, "home")                                  # its shelf is empty now
        self.app.render()
        (e,) = romdelete.entries([self.roms])
        self.assertEqual((e.title, e.system, e.key, len(e.items)), ("Echo", "psx", key, 4))
        again = self.make()                                                      # a restart doesn't bring it back
        self.assertNotIn(key, [g.key for v in again.library.values() for g in v])

    def test_letting_go_and_moving_off_starts_over(self):
        self.confirm()
        self.app.on_action("right")
        page = self.app.page["draw"].__self__
        self.held = {"a"}
        t = time.monotonic()
        with mock.patch.object(tp.time, "monotonic", lambda: t):
            self.app.on_action("a")
        self.app.update(1 / 60, t + 1.2)
        self.assertGreater(page.part, 0.7)
        self.app.on_action("left")                                               # moved off while held
        self.app.update(1 / 60, t + 9)
        self.assertEqual(page.part, 0.0)
        self.assertEqual(romdelete.entries([self.roms]), [])

    def test_a_finger_or_the_mouse_held_on_the_button(self):
        for source in ("touch", "mouse"):
            game, page = self.confirm("nes", "Alpha" if source == "touch" else "Bravo")
            pointer.enable(True)
            self.addCleanup(pointer.enable, False)
            self.app.pointer = pointer.Pointer()
            self.app.render()
            at = page.rect.center
            t = time.monotonic()
            for where, long_enough in (((5, 5), True), (at, False), (at, True)):
                self.app.pointer.down = {"pos": where, "t": t, "source": source, "button": 1, "moved": False, "hit": None,
                                         "steps": 0, "trail": [], "last": where}
                for i in range(120 if long_enough else 60):
                    if self.app.page is None:
                        break
                    with mock.patch.object(self.app, "on_action") as act:
                        self.app.pointer.update(self.app, t + i / 60)            # its own long-press must not open START
                    if where == at:
                        act.assert_not_called()
                    self.app.update(1 / 60, t + i / 60)
                self.app.pointer.down = None
                if self.app.page is not None:
                    self.app.update(1 / 60, t + 5)
                if where != at or not long_enough:               # beside the button, or too short: nothing
                    self.assertIsNotNone(self.app.page, (source, where))
                    self.assertTrue(game.path.exists(), (source, where))
                    self.assertEqual(page.part, 0.0)
                t += 10
            self.assertIsNone(self.app.page, source)
            self.assertFalse(game.path.exists(), source)
            self.app.pointer = None

    def look_slowly(self, then=None):
        """ask_move with a plan that waits; returns (the function that lets it finish)."""
        go, real = threading.Event(), romdelete.plan

        def slow(*a):
            go.wait(30)
            if then is not None:
                raise then
            return real(*a)
        game = self.open("psx", "Echo")
        self.app.menu = menus.this_game(self.app, game)
        with mock.patch.object(tp, "LOOK", 0.01), mock.patch.object(romdelete, "plan", slow):
            tp.ask_move(self.app, game)
            worker = next(t for t in threading.enumerate() if t.name == "trash-look")

        def finish():
            go.set()
            worker.join(30)
        self.addCleanup(finish)
        return finish

    def test_a_slow_look_says_so_and_then_asks(self):
        finish = self.look_slowly()
        menu = self.app.page["back"]
        c = pygame.Surface((720, 480))
        with mock.patch.object(tp, "text", side_effect=tp.text) as words:
            self.app.page["draw"](c)
        self.assertIn("Move Echo to the trash?", [a.args[1] for a in words.call_args_list])
        self.assertEqual(c.get_at((360, 2))[:3], tp.RED)
        self.assertNotIsInstance(getattr(self.app.page["draw"], "__self__", None), tp.Confirm)
        self.app.render()
        self.hold(2)                                                             # nothing to confirm yet
        self.assertIsNotNone(self.app.page)
        self.assertEqual(romdelete.entries([self.roms]), [])
        finish()
        self.app.update(1 / 60, time.monotonic())
        page = self.app.page["draw"].__self__
        self.assertEqual((page.sel, page.part, len(page.files)), (0, 0.0, 4))
        self.assertIs(self.app.page["back"], menu)                               # B goes back to This game
        self.app.on_action("b")
        self.assertIsNone(self.app.page)

    def test_leaving_a_slow_look_opens_nothing_later(self):
        finish = self.look_slowly()
        self.app.on_action("b")
        self.assertIsNone(self.app.page)
        finish()
        for _ in range(3):
            self.app.update(1 / 60, time.monotonic())
        self.assertIsNone(self.app.page)
        self.assertIsNotNone(self.app.menu)

    def test_a_slow_look_that_refuses_or_breaks(self):
        for then, words in ((romdelete.Refused("No way"), "No way"), (ValueError("x"), "Something went wrong")):
            self.app.page = None
            finish = self.look_slowly(then)
            finish()
            self.app.update(1 / 60, time.monotonic())
            self.assertIsNone(self.app.page)
            self.assertIn(words, self.app.toast[0])

    def test_busy_when_the_hold_ends(self):
        self.confirm()
        self.app.on_action("right")
        page = self.app.page["draw"].__self__
        with mock.patch.object(romdelete, "busy", return_value="Not while a game is running"):
            self.hold(1.7)
        self.assertEqual(page.error, "Not while a game is running.")
        self.assertEqual(romdelete.entries([self.roms]), [])
        self.app.render()
        self.app.on_action("a")
        self.assertIsNone(self.app.page)

    def test_refusals_are_said_and_nothing_else_happens(self):
        before = self.files()
        (self.roms / "psx" / "Two.cue").write_text('FILE "Echo (Track 1).bin" BINARY')
        tp.ask_move(self.app, self.open("psx", "Echo"))
        self.assertIsNone(self.app.page)
        self.assertIn("also used by Two.cue", self.app.toast[0])
        (self.roms / "psx" / "Two.cue").unlink()
        self.confirm()
        self.app.on_action("right")
        page = self.app.page["draw"].__self__
        with mock.patch.object(romdelete, "to_trash", side_effect=romdelete.Refused("The disk or card reported a problem")):
            self.hold(1.7)
        self.assertEqual(page.error, "The disk or card reported a problem.")
        self.assertIn("psx:Echo.cue", [g.key for v in self.app.library.values() for g in v])     # still on its shelf
        self.assertEqual(self.files(), before)
        with mock.patch.object(romdelete, "busy", return_value="Not in kiosk mode"):
            self.app.page = None
            tp.ask_move(self.app, self.open("psx", "Echo"))
        self.assertIsNone(self.app.page)

    def test_the_pc_moves_to_the_recycle_bin_only(self):
        with mock.patch.object(tp, "_build", return_value="pc"), mock.patch.object(romdelete, "recycle") as bin_, \
                mock.patch.object(romdelete, "to_trash", side_effect=AssertionError("trash on the PC")):
            game, page = self.confirm()
            self.assertIn("Windows' Recycle Bin", page.lines[0])
            self.app.on_action("right")
            self.hold(1.7)
        bin_.assert_called_once()
        self.assertEqual(self.app.toast[0], "Echo: in the Recycle Bin")
        self.assertFalse((self.roms / romdelete.TRASH).exists())

    def test_a_game_anywhere_that_uses_the_file(self):
        """A list further up that another game on the shelves is made of (not in the same folder)."""
        deep = self.roms / "psx" / "a" / "b"
        deep.mkdir(parents=True)
        (deep / "G.chd").write_bytes(b"g")
        (self.roms / "psx" / "Set.m3u").write_text("a/b/G.chd\n")
        self.app.rescan()
        game = SimpleNamespace(path=deep / "G.chd", title="G", key="psx:a/b/G.chd", system=self.app.library["psx"][0].system)
        self.assertIn("Set", [g.title for g in self.app.library["psx"]])
        tp.ask_move(self.app, game)
        self.assertIsNone(self.app.page)
        self.assertIn("also used by Set.m3u", self.app.toast[0])

    def test_many_files_scroll(self):
        for i in range(12):
            (self.roms / "psx" / f"B{i}.bin").write_bytes(b"b")
        (self.roms / "psx" / "Big.cue").write_text("".join(f'FILE "B{i}.bin" BINARY\n' for i in range(12)))
        self.app.rescan()
        self.app.update(1 / 60, 1.0)
        _, page = self.confirm("psx", "Big")
        self.app.render()
        for _ in range(30):
            self.app.on_action("down")
        self.assertEqual(page.top, 13 - tp.LISTED)
        self.assertEqual(page.sel, 0)                                            # scrolling never reaches the button
        self.app.render()


class TrashPageTests(Base):
    def trash(self, sid="psx", title="Echo"):
        self.confirm(sid, title)
        self.app.on_action("right")
        self.hold(1.7)
        return romdelete.entries([self.roms])

    def test_the_shelves_row_only_while_there_is_something(self):
        self.assertEqual(tp.shelves_row(self.app), [])
        self.trash()
        (row,) = tp.shelves_row(self.app)
        self.assertTrue(row.label.startswith("Trash (1 game, "), row.label)
        shelves = next(i for i in menus.library_page(self.app).items if i.label == "Shelves")
        page = shelves.action()
        self.assertLessEqual(len(page.items), 7)
        self.assertTrue(page.items[-1].label.startswith("Trash ("))

    def test_put_it_back(self):
        before = self.files()
        (e,) = self.trash()
        menu = tp.trash_menu(self.app)
        self.assertTrue(menu.items[0].label.startswith("Echo   (PlayStation"), menu.items[0].label)
        one = menu.items[0].action()
        one.load()
        self.assertEqual([i.label for i in one.items], ["Files", "From", "Moved", "Put it back", "Delete for good..."])
        self.assertEqual(one.items[1].value, "psx/Echo.cue")
        for m in (menu, one):
            self.app.menu = m.load()
            self.app.render()
        with mock.patch.object(self.app, "_start_quiet_scan") as scan:
            one.items[3].action()
        scan.assert_called_once()
        self.assertEqual(self.files(), before)
        self.app._quiet = None
        self.app.rescan()
        self.assertIn("psx:Echo.cue", [g.key for v in self.app.library.values() for g in v])

    def test_put_back_refused(self):
        (e,) = self.trash()
        (self.roms / "psx" / "Echo.cue").write_text("mine")
        tp.restore(self.app, e)
        self.assertIn("already a file called Echo.cue", self.app.toast[0])
        self.assertEqual((self.roms / "psx" / "Echo.cue").read_text(), "mine")

    def test_delete_one_and_empty_need_the_hold(self):
        self.trash()
        self.trash("nes", "Alpha")
        (a, e) = romdelete.entries([self.roms])
        for ask in (lambda: tp.ask_delete(self.app, a), lambda: tp.ask_empty(self.app)):
            ask()
            page = self.app.page["draw"].__self__
            self.assertIn("can NOT come back", page.red)
            self.assertEqual(page.sel, 0)
            self.app.render()
            self.hold(2)                                                          # on Cancel
            self.app.page = None
            ask()
            self.app.on_action("right")
            self.hold(1.4)
            self.assertEqual(len(romdelete.entries([self.roms])), 2)
        self.app.page = None
        tp.ask_delete(self.app, a)
        self.app.on_action("right")
        self.hold(1.7)
        self.assertEqual([x.title for x in romdelete.entries([self.roms])], [e.title])
        tp.ask_empty(self.app)
        self.app.on_action("right")
        self.hold(1.7)
        self.assertEqual(romdelete.entries([self.roms]), [])
        self.assertIn("deleted", self.app.toast[0])
        self.assertEqual(self.files(), ["nes/Bravo.nes", "ports/Port.sh"])

    def test_an_unreadable_record_is_shown_and_never_emptied(self):
        (e,) = self.trash()
        Path(e.folder, "manifest.json").write_text("{")
        one = tp.trash_menu(self.app).items[0]
        self.assertTrue(one.label.startswith("Unknown"))
        self.assertEqual([i.label for i in one.action().items], ["Can't be put back", "Delete for good..."])
        tp.ask_empty(self.app)
        self.assertIsNone(self.app.page)
        self.assertIn("isn't emptied", self.app.toast[0])

    def test_pages_of_games(self):
        for i in range(14):
            (self.roms / "nes" / f"G{i:02}.nes").write_bytes(b"g")
            romdelete.to_trash(romdelete.plan(self.roms / "nes" / f"G{i:02}.nes", [self.roms]), f"G{i:02}", "nes", now=1000 + i)
        seen, menu = [], tp.trash_menu(self.app)
        while True:
            self.assertLessEqual(len(menu.items), 7)
            seen += [i.label[:3] for i in menu.items if i.label.startswith("G")]
            more = next((i for i in menu.items if i.label == "More"), None)
            if more is None:
                break
            menu = more.action()
        self.assertEqual(seen, [f"G{i:02}" for i in reversed(range(14))])
        self.assertTrue(menu.items[-1].label.startswith("Empty trash...   (14 games"))

    def test_a_stopped_move_is_undone_at_the_start(self):
        before = self.files()

        class Cut(BaseException):
            pass
        n, real = [0], romdelete.os.rename

        def rename(a, b):
            n[0] += 1
            if n[0] > 2:
                raise Cut()
            return real(a, b)
        with mock.patch.object(romdelete.os, "rename", rename), self.assertRaises(Cut):
            romdelete.to_trash(romdelete.plan(self.roms / "psx" / "Echo.cue", [self.roms]), "Echo")
        self.assertNotEqual(self.files(), before)
        tp.recover(SimpleNamespace(cfg=SimpleNamespace(dry_run=True, profile="", roms_dir=self.roms)))
        self.assertNotEqual(self.files(), before)                                # a test run touches nothing
        tp.recover(SimpleNamespace(cfg=SimpleNamespace(dry_run=False, profile="", roms_dir=self.roms)))
        self.assertEqual(self.files(), before)
        with mock.patch.object(romdelete, "recover", side_effect=OSError):
            tp.recover(SimpleNamespace(cfg=SimpleNamespace(dry_run=False, profile="", roms_dir=self.roms)))
        text = Path(tp.__file__).with_name("app.py").read_text(encoding="utf-8")
        self.assertLess(text.index("trash_pages.recover(self)"), text.index("self.rescan(initial=True)"))


if __name__ == "__main__":
    unittest.main()
