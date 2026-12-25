"""Remote test commands: /tmp/cartshelf_cmd -> /tmp/cartshelf_cmd.result (owner-approved, 2026-11-22)."""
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

from cartshelf import remote_cmd  # noqa: E402
from tests import temp_dirs  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_known_commands_any_case_with_args(self):
        self.assertEqual(remote_cmd.parse("ping\n"), ("ping", []))
        self.assertEqual(remote_cmd.parse("  RESTART  "), ("restart", []))
        self.assertEqual(remote_cmd.parse("ping now"), ("ping", ["now"]))

    def test_refusals(self):
        for text, reason in (("", "empty"), ("   \n", "empty"), ("ping\nrestart", "one command"),
                             ("format c:", "unknown command"), ("x" * 300, "too long")):
            name, why = remote_cmd.parse(text)
            self.assertIsNone(name, text)
            self.assertIn(reason, why)


class ChannelTests(unittest.TestCase):
    def setUp(self):
        self.dir = temp_dirs.own(self)        # (removed after the App's writers finish: temp_dirs)
        roms = self.dir / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.cfg = load_config(str(roms), str(self.dir / "data"), dry_run=True, windowed=True)
        self.app = App(self.cfg, headless=True)
        self.app.cfg.profile = "rg34xx-sp"
        self.ch = remote_cmd.Channel(self.dir)
        self.t = 100.0

    def test_art_counts_resets_and_switches(self):
        from cartshelf import art
        self.addCleanup(art.AHEAD.__setitem__, 0, True)
        self.app.renderer.art.standins = 7
        self.assertIn("ahead 1, blank carts drawn 7", self.send("art"))
        self.assertIn("blank carts drawn 0", self.send("art reset"))
        self.assertIn("ahead 0", self.send("art ahead 0"))
        self.assertFalse(art.AHEAD[0])
        self.assertIn("error", self.send("art ahead 2"))
        cache = self.app.renderer.art
        home, cache.prepped = cache.cache_dir, 5
        home.mkdir(parents=True, exist_ok=True)
        (home / "kept.rsc").write_bytes(b"x")
        first = self.send("art cold")
        self.assertIn("ok art cold,", first)
        self.assertIn("prepared 0", first)
        self.assertNotEqual(cache.cache_dir, home)
        self.assertFalse(cache.cache_dir.exists())               # empty: every label is made again
        cache.cache_dir.mkdir(parents=True)
        self.send("art cold")                                    # again: empty again
        self.assertFalse(cache.cache_dir.exists())
        self.assertNotIn("cold", self.send("art warm"))
        self.assertEqual(cache.cache_dir, home)
        self.assertTrue((home / "kept.rsc").exists())
        self.assertFalse((home.parent / art.COLD).exists())

    def tearDown(self):
        pygame.quit()
        scan = getattr(self.app, "_storage", None)
        if scan is not None:                     # (the count's thread is done before its folder goes)
            scan.stop()
            scan.join(5)

    def send(self, text):
        (self.dir / remote_cmd.REQUEST).write_text(text, encoding="utf-8")
        self.t += 1
        self.ch.check(self.app, self.t)
        self.assertFalse((self.dir / remote_cmd.REQUEST).exists())    # read once, then gone
        return (self.dir / remote_cmd.RESULT).read_text(encoding="utf-8").strip()

    def test_labels_opens_the_page_and_starts_a_download_only_on_a_shelf(self):
        from types import SimpleNamespace
        from cartshelf import art_menus
        self.app.mode, self.app.menu, self.app.whats_new = "home", None, None
        self.assertIn("error", self.send("labels open"))                 # on the Systems page
        self.assertIn("error", self.send("labels nonsense"))
        self.app.enter_shelf([x.id for x in self.app.shelves].index("gb"))
        with mock.patch.object(art_menus, "start_art") as started:
            self.assertEqual(self.send("labels bare"), "ok labels bare gb:A.gb")
            started.assert_not_called()
            self.assertEqual(self.send("labels best"), "ok labels best gb:A.gb")
            self.assertEqual(started.call_args.args[1:], ([self.app.game], True))
            self.assertIs(started.call_args.kwargs["one"], self.app.game)
            self.assertEqual(self.send("labels shelf"), "ok labels shelf gb:A.gb")
        self.assertIn("page=closed job=none", self.send("labels"))
        self.app.fx.items.clear()
        self.assertEqual(self.send("labels open"), "ok labels open gb:A.gb")
        self.assertRegex(self.send("labels"), "page=open own=[1-9][0-9]* new=0 more=0 sel=[0-9]+ looking=0 putting=0 job=none")
        self.app.studio.search = SimpleNamespace(shown=["x"], settled=False, putting=None)
        self.app.studio.choices += [("alt", "x"), ("more", None)]
        self.assertRegex(self.send("labels"), "new=1 more=1 .*looking=1")
        self.assertIn("error", self.send("labels best"))                 # the Cart Editor is open
        self.app.studio.search = None

    def test_no_accounts_stand_in_is_never_saved(self):
        from cartshelf.accounts import Accounts
        path = Path(self.app.cfg.data_dir) / "accounts.json"
        self.app.accounts = mine = Accounts(sgdb_key="abc", path=path)
        for _ in range(2):                                               # (twice: the first ones are still kept)
            self.assertEqual(self.send("poster noaccounts on"), "ok poster noaccounts on")
        self.assertEqual((self.app.accounts.sgdb_key, self.app.accounts.ss_use), ("", False))
        self.assertTrue(self.app.accounts.save())
        self.assertFalse(path.exists())
        self.send("poster noaccounts off")
        self.assertIs(self.app.accounts, mine)
        self.assertEqual(mine.sgdb_key, "abc")

    def test_poster_reports_opens_and_puts_the_key_aside_in_memory_only(self):
        from types import SimpleNamespace
        from cartshelf import poster_pick
        self.app.accounts = SimpleNamespace(sgdb_key="abc")
        self.assertTrue(self.send("poster").startswith("ok poster none editor=closed"))
        self.assertEqual(self.send("poster nokey on"), "ok poster nokey on")
        self.assertEqual(self.app.accounts.sgdb_key, "")
        self.send("poster nokey on")                                     # twice: the key is still kept
        self.send("poster nokey off")
        self.assertEqual(self.app.accounts.sgdb_key, "abc")
        self.assertIn("error", self.send("poster open a"))               # no game is being picked
        flow = poster_pick.Flow(None, None, "shelf")
        self.app.poster_pick = flow
        with mock.patch.object(poster_pick, "_open_styles") as opened:
            self.assertIn("error", self.send("poster open zzz"))
            self.assertTrue(self.send("poster open a").startswith("ok poster open gb:"))
        self.assertEqual(opened.call_args[0][2].title, "A")
        self.assertIn("stage=game styles=0 pictures=0", self.send("poster"))

    def test_shot_only_saves_a_png_under_tmp_or_the_data_folder(self):
        pygame.display.set_mode((64, 48))
        self.assertIn("error", self.send("shot /etc/x.png"))
        self.assertIn("error", self.send(f"shot {self.cfg.data_dir}/x.txt"))
        path = Path(self.cfg.data_dir) / "s.png"
        self.assertEqual(self.send(f"shot {path}"), f"ok shot {path} 64x48")
        self.assertEqual(pygame.image.load(str(path)).get_size(), (64, 48))

    def test_ping_reports_profile_and_screen(self):
        self.assertEqual(self.send("ping"), "ok rg34xx-sp systems")
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gb"))   # (All Games is first)
        self.assertEqual(self.send("ping"), "ok rg34xx-sp shelf:gb")
        self.app.open_menu()
        self.assertTrue(self.send("ping").startswith("ok rg34xx-sp menu:"))

    def test_restart_replies_first_then_uses_the_menus_code_path(self):
        order = []
        real_reply = self.ch.reply
        self.ch.reply = lambda line: (order.append(("reply", line)), real_reply(line))
        with mock.patch.object(self.app, "reboot", side_effect=lambda: order.append(("reboot",))) as rb:
            self.assertEqual(self.send("restart"), "ok restarting")
        rb.assert_called_once_with()
        self.assertEqual(order, [("reply", "ok restarting"), ("reboot",)])

    def test_diagnostics_runs_the_menus_code_path_and_replies_the_counts(self):
        report = self.app.cfg.data_dir / "diagnostics.txt"

        def fake_run():
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text("== SUMMARY\nPASS  x\n20 passed, 1 warnings, 2 failed\n", encoding="utf-8")
        with mock.patch.object(self.app, "run_diagnostics", side_effect=fake_run) as run:
            self.assertEqual(self.send("diagnostics"), "ok 20 passed, 1 warnings, 2 failed")
        run.assert_called_once_with()
        with mock.patch.object(self.app, "run_diagnostics"):                 # wrote nothing new
            os.utime(report, (time.time() - 3600, time.time() - 3600))
            self.assertIn("error diagnostics wrote no new report", self.send("diagnostics"))
        self.assertIn("error", self.send("diagnostics now"))
        self.assertIn("diagnostics", remote_cmd.COMMANDS)

    def test_storage_opens_the_row_and_reads_the_count(self):
        """Manager, 2026-12-04: the SP test of the Storage count over SSH, no presses (START > Storage on the handheld, 2026-12-18)."""
        from cartshelf import art, menu_look
        self.app._headless = False                       # (as on the handheld: headless runs have no breakdown)
        from tests.test_storage_view import made_up_disk
        made_up_disk(self)                               # (the disk's size and free space made up: never the real one)
        self.assertIn("error the Storage page hasn't been opened", self.send("storage"))
        (self.dir / "app").mkdir()
        with mock.patch("cartshelf.config.PROJECT_ROOT", self.dir / "app"):    # not the real checkout (its dev_data's GBs
            self.assertEqual(self.send("storage open"), "ok storage open")    # made the count outlast join(10), 2026-12-05)
        roots = [p for p, _ in self.app._storage.roots]
        self.assertTrue(all(Path(p).is_relative_to(self.dir) for p in roots), roots)
        self.assertEqual(self.app.menu.title, "Storage")
        self.assertEqual(self.app.menu.items[0].label, "Free space")
        pygame.init()
        art.reset_fonts()
        menu_look.clear()
        menu_look.draw(pygame.Surface((640, 480)), self.app.menu)          # a frame on screen starts the count
        self.app._storage.join(10)
        got = self.send("storage")
        self.assertTrue(got.startswith("ok storage done page=yes chosen=yes words='As of "), got)
        self.assertIn(" games=", got)
        self.assertIn(" free=", got)
        self.app.menu.sel = len(self.app.menu.items) - 1
        self.assertIn("chosen=yes", self.send("storage"))                  # (the page's bar shows whatever row is chosen)
        self.app.menu = None
        self.assertIn("page=no", self.send("storage"))
        with mock.patch("cartshelf.menus.knulli_build", return_value=False):      # the PC: System Information's Storage row
            self.assertEqual(self.send("storage open"), "ok storage open")
            self.assertEqual((self.app.menu.title, self.app.menu.items[self.app.menu.sel].label), ("System Information", "Storage"))
            self.assertIn("chosen=yes", self.send("storage"))
            self.app.menu.sel = 0
            self.assertIn("chosen=no", self.send("storage"))
        self.assertEqual(self.send("storage now"), "error storage takes no arguments or `open`")

    def test_menu_profile_opens_start_and_writes_the_table(self):
        out = self.dir / "menu_profile.txt"
        with mock.patch.object(remote_cmd, "MENU_PROFILE", [str(out)]):
            self.app.renderer._backdrop_kept = ("kept",)
            got = self.send("menu-profile")
            self.assertRegex(got, r"^ok menu-profile open \d+ ms draw \d+ ms -> ")
            self.assertIsNotNone(self.app.menu)                       # left open, as the press would
            self.assertNotEqual(self.app.renderer._backdrop_kept, ("kept",))    # forgotten first (then made again)
            text = out.read_text(encoding="utf-8")
            self.assertIn("ncalls", text)
            self.assertIn("open_menu", text)
            self.assertEqual(self.send("menu-profile"), "error close the menu first")
            self.app.menu = None
            self.assertEqual(self.send("menu-profile now"), "error menu-profile takes no arguments")

    def test_report_summary_reads_the_last_count_line(self):
        path = self.dir / "d.txt"
        path.write_text("[PASS] a\n3 passed, 0 warnings, 0 failed\nlater\n4 passed, 1 warning, 0 failed\n",
                        encoding="utf-8")
        self.assertEqual(remote_cmd.report_summary(path), "4 passed, 1 warning, 0 failed")
        self.assertIsNone(remote_cmd.report_summary(self.dir / "missing.txt"))

    def test_unknown_and_bad_arguments_are_refused(self):
        self.assertIn("error unknown command", self.send("reboot-now"))
        self.assertEqual(self.send("restart please"), "error restart takes no arguments")

    def test_refused_while_a_game_runs_or_if_sent_during_one(self):
        self.app.game_running = True
        with mock.patch.object(self.app, "reboot") as rb:
            self.assertEqual(self.send("restart"), "error a game is running")
        rb.assert_not_called()
        self.app.game_running = False
        req = self.dir / remote_cmd.REQUEST
        req.write_text("restart", encoding="utf-8")
        written = req.stat().st_mtime
        self.app.last_game = (written - 5, written + 5)    # it was written while the game ran
        self.t += 1
        with mock.patch.object(self.app, "reboot") as rb:
            self.ch.check(self.app, self.t)
        rb.assert_not_called()
        self.assertEqual((self.dir / remote_cmd.RESULT).read_text(encoding="utf-8").strip(),
                         "error a game was running when this was sent")

    def test_checked_at_most_twice_a_second(self):
        (self.dir / remote_cmd.REQUEST).write_text("ping", encoding="utf-8")
        self.ch.check(self.app, 10.0)
        (self.dir / remote_cmd.REQUEST).write_text("ping", encoding="utf-8")
        self.ch.check(self.app, 10.2)
        self.assertTrue((self.dir / remote_cmd.REQUEST).exists())      # too soon: left alone

    def test_a_failing_command_never_takes_cartshelf_down(self):
        with mock.patch.object(self.app, "reboot", side_effect=RuntimeError("boom")):
            self.assertEqual(self.send("restart"), "error restart failed: boom")

    def test_launch_marks_the_game_window(self):
        from cartshelf import launcher
        self.app.cfg.dry_run = False
        seen = {}

        def fake_run(cmd):
            seen["during"] = self.app.game_running
            return True, ""
        with mock.patch.object(launcher, "run", fake_run), \
                mock.patch.object(launcher, "plan", return_value=["emulatorlauncher"]), \
                mock.patch.object(self.app, "_open_display"), mock.patch("pygame.display.quit"), \
                mock.patch("pygame.display.init"):
            self.app.mode = "home"
            self.app.enter_shelf(0)
            self.app.launch(self.app.game)
        self.assertTrue(seen["during"])
        self.assertFalse(self.app.game_running)
        start, end = self.app.last_game
        self.assertLessEqual(start, end)
        self.assertLessEqual(end, time.time())


class PcIgnoresTests(unittest.TestCase):
    def test_pc_and_desktop_profiles_have_no_channel(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp) / "roms"
            (roms / "gb").mkdir(parents=True)
            (roms / "gb" / "A.gb").write_bytes(b"x")
            from cartshelf import app as app_mod
            from cartshelf.config import load_config
            for profile in ("pc", "desktop-dev"):
                cfg = load_config(str(roms), str(Path(tmp) / "data"), dry_run=True, windowed=True, profile=profile)
                with mock.patch.object(app_mod, "on_device", return_value=True):   # even with /tmp around
                    a = app_mod.App(cfg, headless=True)
                self.assertIsNone(a.remote_cmd.folder, profile)
                (Path(tmp) / remote_cmd.REQUEST).write_text("restart", encoding="utf-8")
                with mock.patch.object(a, "reboot") as rb:
                    a.remote_cmd.check(a, 99.0)
                rb.assert_not_called()
                pygame.quit()


if __name__ == "__main__":
    unittest.main()
