"""Settings self-test (owner, 2026-11-21): every CartShelf setting tried off-screen on a copy of the settings,
the user's files untouched (backed up, compared, put back), report in <data>/selftest.txt."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import menus, selftest  # noqa: E402
from cartshelf.menus import Item  # noqa: E402


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SelfTestRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.roms = base / "roms"
        for sid, name in (("nes", "A.nes"), ("gb", "B.gb")):
            (self.roms / sid).mkdir(parents=True)
            (self.roms / sid / name).write_bytes(b"x")
        self.data = base / "data"
        self.data.mkdir()
        (self.data / "config.json").write_text(json.dumps({"games_zoom": "large", "backdrop": "dark"}),
                                              encoding="utf-8")
        (self.data / "theme.json").write_text(json.dumps({"preset": "classic"}), encoding="utf-8")
        self.before = {n: sha(self.data / n) for n in ("config.json", "theme.json")}

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def run_it(self):
        with mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "desktop-dev"}):
            return selftest.run(self.data, self.roms, profile="desktop-dev")

    def report(self):
        return (self.data / selftest.REPORT).read_text(encoding="utf-8")

    def test_every_own_setting_is_tried_and_the_users_files_stay(self):
        code = self.run_it()
        text = self.report()
        self.assertEqual(code, 0, text)
        self.assertRegex(text.splitlines()[-1], r"^SELFTEST: \d+ passed, \d+ warnings, 0 failed$")
        for name in ("Look > Cart pictures: 2 values", "Shelves > Systems without games: 3 values", "Shelves > All Games shelf: 2 values",
                     "Advanced > Animations: 3 values", "Background > Background: 3 values", "Background > Glow: 2 values",
                     "Advanced > Show framerate: read only",
                     "Theme > Preset", "Cart colour > Finish", "Display & Sound > Night light: 3 values",
                     "Nintendo Entertainment System > Finish",       # Theme > Cart colours > NES
                     "Game Settings > Aspect ratio: read only", "Display & Sound > Brightness: read only",
                     "your settings files: unchanged"):
            self.assertIn(name, text)
        self.assertEqual({n: sha(self.data / n) for n in self.before}, self.before)
        self.assertTrue((self.data / selftest.BACKUP / "config.json").is_file())
        self.assertNotIn("Quit", text)                       # actions are never pressed

    def test_the_copy_sees_every_picture_folder_and_they_outlive_it(self):
        from cartshelf import storage_view
        for name in selftest.LINKED_DIRS:
            (self.data / name / "nes").mkdir(parents=True)
            (self.data / name / "nes" / "A.png").write_bytes(b"picture")
        copy = selftest.sandbox(self.data)
        if not (copy / "labels").is_symlink():
            self.skipTest("no links here")
        for name in selftest.LINKED_DIRS:
            self.assertEqual((copy / name / "nes" / "A.png").read_bytes(), b"picture", name)
        for name in ("labels", "boxart", "cartphotos", "altart", "shapes", "videos"):     # the game pictures storage_view counts
            self.assertIn(name, storage_view.APP_ART)
            self.assertIn(name, selftest.LINKED_DIRS)
        shutil.rmtree(copy)                                  # (the links go, never what they point at)
        self.assertTrue(all((self.data / name / "nes" / "A.png").is_file() for name in selftest.LINKED_DIRS))

    def test_secrets_are_never_written_out(self):
        (self.data / "batocera.conf").write_text("global.retroachievements.password=hunter2-secret\n",
                                                 encoding="utf-8")
        self.run_it()
        self.assertNotIn("hunter2-secret", self.report())

    def test_a_broken_setting_fails_and_the_rest_still_run(self):
        real = menus.look

        def broken(app):
            page = real(app)
            page.items.insert(0, Item("Broken", "choice", options=[("a", "A"), ("b", "B")],
                                      get=lambda: "a", set=lambda v: 1 / 0))
            page.items.insert(1, Item("Missing picture", "toggle", get=lambda: False,
                                      set=lambda v: pygame.image.load(str(ROOT / "assets" / "nope.png"))
                                      if v else None))
            return page
        with mock.patch.object(menus, "look", broken):
            code = self.run_it()
        text = self.report()
        self.assertEqual(code, 1)
        self.assertRegex(text, r"FAIL  Look > Broken: .*ZeroDivisionError")
        self.assertRegex(text, r"FAIL  Look > Missing picture: .*nope\.png")
        self.assertIn("PASS  Look > Cart pictures", text)         # kept going
        self.assertEqual({n: sha(self.data / n) for n in self.before}, self.before)

    def test_read_only_settings_are_never_changed(self):
        called = []
        real = menus.game_settings

        def watched(app):
            page = real(app)
            page.items.append(Item("Watched", "choice", options=[("x", "X")], get=lambda: "x",
                                   set=lambda v: called.append(v)))
            return page
        with mock.patch.object(menus, "game_settings", watched):
            self.run_it()
        self.assertEqual(called, [])
        self.assertIn("PASS  Game Settings > Watched: read only", self.report())

    def test_changed_user_files_are_put_back_and_reported(self):
        real = selftest.sandbox

        def leaky(data):                                      # something writes the REAL config
            (Path(data) / "config.json").write_text("{}", encoding="utf-8")
            return real(data)
        with mock.patch.object(selftest, "sandbox", leaky):
            code = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("FAIL  your settings files changed during the test (put back from the backup): "
                      "config.json", self.report())
        self.assertEqual({n: sha(self.data / n) for n in self.before}, self.before)

    def test_a_crash_still_restores_and_writes_a_report(self):
        with mock.patch("cartshelf.app.App", side_effect=RuntimeError("no screen")):
            code = self.run_it()
        self.assertEqual(code, 2)
        text = self.report()
        self.assertIn("FAIL  self-test could not finish: RuntimeError: no screen", text)
        self.assertIn("PASS  your settings files: unchanged", text)


class WalkTests(unittest.TestCase):
    """It reaches every page a person can open (2026-11-23: the colour pages had moved one level deeper and, with more than 7 systems, weren't
    tested any more)."""
    SYSTEMS = (("n64", "z64"), ("gba", "gba"), ("nes", "nes"), ("snes", "sfc"), ("gb", "gb"), ("gbc", "gbc"), ("nds", "nds"), ("megadrive", "md"),
               ("mastersystem", "sms"), ("psx", "chd"), ("psp", "iso"))

    def walked(self, profile):
        from unittest import mock
        from cartshelf import menus
        from cartshelf.app import App
        from cartshelf.config import load_config
        kw = {"screen_size": (1600, 720)} if profile == "android" else {}
        with tempfile.TemporaryDirectory() as tmp, mock.patch("cartshelf.pc.sources", lambda *a: []), \
                mock.patch("cartshelf.pc.esde_install", return_value=None):
            roms = Path(tmp, "roms")
            for sid, ext in self.SYSTEMS:
                (roms / sid).mkdir(parents=True)
                (roms / sid / f"A.{ext}").write_bytes(b"x")
            app = App(load_config(str(roms), str(Path(tmp, "data")), dry_run=True, profile=profile, **kw), headless=True)
            self.addCleanup(pygame.quit)
            app.mode = "home"
            app.enter_shelf(0)
            rows, result = [], selftest.Result()

            def note(*args):
                page, item = args[-3:-1]
                rows.append((menus.page_path(page), item.label))
            def light(app, page, result, full):
                for item in page.items:
                    if selftest.settable(page, item):
                        note(page, item, result)
            with mock.patch.object(selftest, "test_setting", note), mock.patch.object(selftest, "read_setting", note), \
                    mock.patch.object(selftest, "test_lightly", light):
                selftest.walk(app, menus.main_menu(app), result, set())
            self.assertEqual(result.lines, [])
            want = {(menus.page_path(page), item.label) for page, item in menus.walk_items(app)
                    if item.kind != "submenu" and (selftest.settable(page, item) or item.get is not None
                                                   and item.kind in ("choice", "toggle", "slider", "text", "info"))}
            return set(rows), want, rows

    def test_the_same_as_the_menus_own_walk(self):
        for profile in ("pc", "rg34xx-sp"):
            got, want, _ = self.walked(profile)
            self.assertEqual(want - got, set(), profile)
            self.assertEqual(got - want, set(), profile)
            for sid, n in (("n64", "Nintendo 64"), ("psx", "PlayStation")):
                for page in ((n, n), (n, "Console colour")):              # (a cart page's title is the system's name)
                    for label in ("Colour", "Hue", "Richness", "Brightness", "Finish"):
                        self.assertTrue(any(p[-2:] == page and l == label for p, l in got), (profile, page, label))

    def test_the_report_names_the_system(self):
        from cartshelf.menus import Item, Menu
        up, page, item = Menu("Nintendo 64", []), Menu("Console colour", []), Item("Hue")
        page.parent = up
        self.assertEqual(selftest.row_name(page, item), "Nintendo 64 > Console colour > Hue")
        page.parent = None
        self.assertEqual(selftest.row_name(page, item), "Console colour > Hue")
        other = Menu("Shelf", [])
        other.parent = up
        self.assertEqual(selftest.row_name(other, item), "Shelf > Hue")


class LightTests(unittest.TestCase):
    """A system's colour pages: the first in full, the others one value a row (the SP took minutes else), all of them looked at."""

    def setUp(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        roms = Path(tmp.name, "roms")
        for sid, ext in WalkTests.SYSTEMS:
            (roms / sid).mkdir(parents=True)
            (roms / sid / f"A.{ext}").write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(tmp.name, "data")), dry_run=True, profile="rg34xx-sp"), headless=True)
        self.app.enter_shelf(0)

    def page(self, sid, console=False):
        page = (menus.console_colour_menu if console else lambda a, s: menus.cart_colour_menu(a, system_id=s))(self.app, sid).load()
        up = menus.Menu("Nintendo 64", [])
        up.parent = menus.Menu("Cart & console colours", [])
        page.parent = up
        return page

    def light(self, page):
        result = selftest.Result()
        selftest.test_lightly(self.app, page, result, "Game Boy")
        return result

    def test_every_row_is_set_once_read_back_and_put_back(self):
        for console in (False, True):
            page = self.page("n64", console)
            before = [i.get() for i in page.items if i.get and i.kind != "slider"]
            seen = {}
            for item in page.items:
                if item.set is not None:
                    item.set = (lambda real, label: lambda v: (seen.setdefault(label, []).append(v), real(v))[1])(item.set, item.label)
            with mock.patch.object(selftest, "draw_screens", wraps=selftest.draw_screens) as draw:
                result = self.light(page)
            self.assertEqual(draw.call_count, 1)
            self.assertEqual({s for s, _, _ in result.lines}, {"PASS"}, result.lines)
            self.assertEqual([n.rsplit(" > ", 1)[1] for _, n, _ in result.lines], [i.label for i in page.items if selftest.settable(page, i)])
            self.assertTrue(all(len(v) == 2 for v in seen.values()), seen)
            self.assertEqual([i.get() for i in page.items if i.get and i.kind != "slider"], before)
        self.assertFalse(self.app.theme.console_systems.get("n64"))

    def test_a_broken_row_fails(self):
        for how in ("reads back wrong", "raises", "draws badly", "isn't saved"):
            page = self.page("n64", True)
            item = next(i for i in page.items if i.label == "Finish")
            patches = [mock.patch.object(selftest, "draw_screens", side_effect=ValueError("no"))] if how == "draws badly" else \
                [mock.patch.object(self.app.theme, "save", lambda: None)] if how == "isn't saved" else [mock.patch.object(item, "label", "Finish")]
            if how == "reads back wrong":
                item.set = lambda v: None
            elif how == "raises":
                item.set = lambda v: 1 / 0
            with patches[0]:
                result = self.light(page)
            self.assertIn("FAIL", {s for s, _, _ in result.lines}, how)

    def test_the_first_of_a_kind_in_full(self):
        result, tried = selftest.Result(), []
        with mock.patch.object(selftest, "test_setting", lambda app, page, item, r: tried.append(("full", selftest.row_name(page, item)))), \
                mock.patch.object(selftest, "test_lightly", lambda app, page, r, full: tried.append(("light", page.title, full))):
            selftest.walk(self.app, menus.main_menu(self.app), result, set())
        names = [x[1] for x in tried if x[0] == "full" and "Hue" in x[1]]
        self.assertEqual(names, ["Cart colour > Hue", "Nintendo Entertainment System > Hue", "Nintendo Entertainment System > Console colour > Hue"])
                                                                         # (this game's own page, one cart page, one console page)
        self.assertEqual(len([x for x in tried if x[0] == "light"]), 2 * len(WalkTests.SYSTEMS) - 2)
        self.assertTrue(all(x[2] for x in tried if x[0] == "light"))

    def test_other_pages_are_never_light(self):
        self.assertIsNone(selftest.colour_kind(menus.main_menu(self.app)))
        game = menus.cart_colour_menu(self.app, game=self.app.game)
        game.parent = menus.Menu("This game", [])
        self.assertIsNone(selftest.colour_kind(game))


class StopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        self.base = Path(tmp.name)
        (self.base / "roms" / "nes").mkdir(parents=True)
        (self.base / "roms" / "nes" / "A.nes").write_bytes(b"x")
        (self.base / "data").mkdir()
        (self.base / "data" / "config.json").write_text('{"games_zoom": "large"}', encoding="utf-8")

    def test_it_stops_and_the_users_files_stay(self):
        stop, count = self.base / "stop", self.base / "count"
        data = self.base / "data"
        before = sha(data / "config.json")
        real = selftest.test_setting

        def three(app, page, item, result):
            real(app, page, item, result)
            if len(result.lines) >= 4:
                stop.touch()
        with mock.patch.dict(os.environ, {selftest.STOP_FILE: str(stop), selftest.COUNT_FILE: str(count)}), \
                mock.patch.object(selftest, "test_setting", three):
            code = selftest.run(data, self.base / "roms", profile="desktop-dev")
        self.assertEqual(code, selftest.STOPPED)
        text = (data / selftest.REPORT).read_text(encoding="utf-8")
        self.assertIn("WARN  stopped: before the end: B was pressed", text)
        self.assertIn("PASS  your settings files: unchanged", text)
        self.assertEqual(sha(data / "config.json"), before)
        self.assertGreaterEqual(int(count.read_text()), 4)
        self.assertLess(text.count("PASS"), 60)      # (stopped long before the end; This game's Controls page reads 10 rows, 2026-12-19)

    def follow(self, polls, events=(), kill=20.0):
        from cartshelf.app import App
        from cartshelf.config import load_config
        app = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True), headless=True)
        files = self.base / "files"
        files.mkdir()
        run = mock.Mock()
        run.poll = mock.Mock(side_effect=polls)
        run.wait = mock.Mock(return_value=-9)
        feed = iter(events)
        with mock.patch.object(pygame.event, "get", lambda *a, **k: next(feed, [])), mock.patch.object(app, "present") as show:
            code = app._follow_selftest(run, files, kill=kill)
        return code, run, files, show

    def test_b_asks_it_to_stop(self):
        b = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="")
        a = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="")
        code, run, files, show = self.follow([None, None, None, 3], [[a], [b]])
        self.assertEqual(code, 3)
        self.assertTrue((files / "stop").exists())
        self.assertFalse(run.kill.called)
        self.assertGreaterEqual(show.call_count, 2)

    def test_nothing_pressed_nothing_stopped(self):
        a = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="")
        code, run, files, _ = self.follow([None, None, 0], [[a], [a]])
        self.assertEqual((code, (files / "stop").exists()), (0, False))

    def test_one_that_doesnt_listen_is_ended(self):
        b = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="")
        code, run, _, _ = self.follow([None] * 50, [[b]], kill=0.1)
        self.assertTrue(run.kill.called)
        self.assertEqual(code, -9)


class VideoDriverTests(unittest.TestCase):
    """2026-11-22, on the RG SP: "self-test could not finish: error: dummy not available". The self-test now
    tries the SDL drivers that draw nowhere and, with none, draws into plain surfaces without any display."""

    def setUp(self):
        pygame.quit()
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.roms = base / "roms"
        (self.roms / "nes").mkdir(parents=True)
        (self.roms / "nes" / "A.nes").write_bytes(b"x")
        self.data = base / "data"
        self.data.mkdir()
        (self.data / "config.json").write_text('{"games_zoom": "large"}', encoding="utf-8")

    def tearDown(self):
        pygame.quit()
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        self.tmp.cleanup()

    def run_it(self):
        with mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "rg34xx-sp"}):
            code = selftest.run(self.data, self.roms, profile="rg34xx-sp")
        return code, (self.data / selftest.REPORT).read_text(encoding="utf-8")

    def test_with_the_dummy_driver(self):
        code, text = self.run_it()
        self.assertEqual(code, 0, text)
        self.assertIn("drawn off-screen with the dummy video driver", text)

    def test_without_any_off_screen_driver_it_still_runs_and_never_opens_a_display(self):
        real_init = pygame.display.init
        tried = []

        def sp_sdl():
            tried.append(os.environ.get("SDL_VIDEODRIVER"))
            raise pygame.error(f"{os.environ.get('SDL_VIDEODRIVER')} not available")
        with mock.patch("pygame.display.init", sp_sdl),                 mock.patch("pygame.display.set_mode", side_effect=AssertionError("a display was opened")):
            code, text = self.run_it()
        self.assertEqual(tried, ["dummy", "offscreen"])
        self.assertEqual(code, 0, text)
        self.assertIn("drawn off-screen with no display (plain surfaces)", text)
        self.assertIn("PASS  Look > Cart pictures", text)
        self.assertIn("PASS  your settings files: unchanged", text)
        from cartshelf.app import App
        self.assertIs(pygame.display.init, real_init)          # put back afterwards
        self.assertEqual(App._open_display.__name__, "_open_display")


class EntryPointTests(unittest.TestCase):
    def test_command_runs_main_or_the_frozen_exe(self):
        from types import SimpleNamespace
        cfg = SimpleNamespace(data_dir=Path("D"), roms_dir=Path("R"))
        cmd = selftest.command(cfg)
        self.assertEqual(cmd[1:], [str(ROOT / "main.py"), "--selftest", "--data", "D", "--roms", "R"])
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(selftest.command(cfg), [sys.executable, "--selftest", "--data", "D", "--roms", "R"])

    def test_main_dispatches_before_the_lock(self):
        import main
        with mock.patch.object(sys, "argv", ["main.py", "--selftest", "--data", "X", "--roms", "Y"]), \
                mock.patch.object(selftest, "run", return_value=0) as run, \
                mock.patch.object(main, "single_instance") as lock:
            self.assertEqual(main.main(), 0)
        run.assert_called_once_with("X", "Y")
        lock.assert_not_called()

    def test_menu_item_and_result_page(self):
        import subprocess
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp) / "roms"
            (roms / "nes").mkdir(parents=True)
            (roms / "nes" / "A.nes").write_bytes(b"x")
            app = App(load_config(str(roms), str(Path(tmp) / "data"), dry_run=True, windowed=True), headless=True)
            try:
                page = next(i for i in menus.system_menu(app).items if i.label == "Checks").action()   # 2026-11-22
                item = next(i for i in page.items if i.label == "Run settings self-test")

                def fake_run(cmd, **kw):
                    (app.cfg.data_dir / selftest.REPORT).write_text(
                        "x\n\nFAIL  Interface > Broken: 'a': ZeroDivisionError\nPASS  ok\n\n"
                        "SELFTEST: 1 passed, 0 warnings, 1 failed\n", encoding="utf-8")
                    return mock.Mock(poll=lambda: 1)
                app.menu = page.load()
                with mock.patch.object(subprocess, "Popen", side_effect=fake_run) as call:
                    app.menu_action("down")
                    page.sel = page.items.index(item)
                    app.menu_action("a")
                self.assertIn("--selftest", call.call_args[0][0])
                self.assertEqual(call.call_args[1]["env"]["SDL_VIDEODRIVER"], "dummy")
                self.assertEqual(app.menu.title, "Settings self-test")
                labels = [i.label for i in app.menu.items]
                self.assertEqual(app.menu.items[0].get(), "SELFTEST: 1 passed, 0 warnings, 1 failed")
                self.assertIn("FAIL Interface > Broken", labels)
                app.render()
                app.menu_action("b")
                self.assertEqual(app.menu.title, "Checks")             # back where it was run from (2026-11-22)
            finally:
                pygame.quit()

    def test_remote_selftest_command(self):
        from cartshelf import remote_cmd
        self.assertIn("selftest", remote_cmd.COMMANDS)
        replies = []
        app = mock.Mock()
        app.run_selftest.return_value = "SELFTEST: 3 passed, 0 warnings, 0 failed"
        remote_cmd.COMMANDS["selftest"][0](app, [], replies.append)
        self.assertEqual(replies, ["ok SELFTEST: 3 passed, 0 warnings, 0 failed"])
        remote_cmd.COMMANDS["selftest"][0](app, ["now"], replies.append)
        self.assertEqual(replies[-1], "error selftest takes no arguments")
        app.run_selftest.return_value = None
        remote_cmd.COMMANDS["selftest"][0](app, [], replies.append)
        self.assertIn("error selftest wrote no report", replies[-1])

    def test_remote_selftest_is_refused_while_a_game_runs(self):
        from cartshelf import remote_cmd
        with tempfile.TemporaryDirectory() as tmp:
            ch = remote_cmd.Channel(tmp)
            app = mock.Mock(game_running=True, last_game=None)
            (Path(tmp) / remote_cmd.REQUEST).write_text("selftest", encoding="utf-8")
            ch.check(app, 10.0)
            app.run_selftest.assert_not_called()
            self.assertEqual((Path(tmp) / remote_cmd.RESULT).read_text(encoding="utf-8").strip(),
                             "error a game is running")

    def test_diagnostics_port_runs_it_unless_the_menu_started_it(self):
        sh = (ROOT / "device" / "knulli" / "CartShelf Diagnostics.sh").read_bytes()
        self.assertNotIn(b"\r\n", sh)
        self.assertIn(b"main.py --selftest", sh)
        self.assertIn(b'[ -z "$CARTSHELF_NO_SELFTEST" ]', sh)


if __name__ == "__main__":
    unittest.main()
