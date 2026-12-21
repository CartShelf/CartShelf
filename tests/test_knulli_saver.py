"""Knulli's battery saver under CartShelf (owner, 2026-12-01: the SP "keeps going dim even though I turned off screen saver";
cartshelf/knulli_saver.py): Knulli's idle dim is switched off in knulli.conf, its sleep is always kept, the idlewatcher daemon is restarted
only when a timer changed, nothing happens off a live Knulli handheld, and the Screensaver row says so. A made-up knulli.conf; nothing runs."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import knulli_saver as ks  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402

# the SP's own lines (SP operator, 2026-12-01), with a comment and a per-game line that must stay as they are
SP = """## Power button behavior
#system.suspendmode=suspend
system.batterysaver.mode=dim
system.batterysaver.extendedmode=suspend
n64["Paper Mario (USA).z64"].powermode=highperformance
system.idlewatcher.timer=300
system.idlewatcher.extendedtimer=900
"""


class Sync(unittest.TestCase):
    def device(self, text, live=True):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        conf = d / "knulli.conf"
        conf.write_text(text, encoding="utf-8", newline="\n")
        self.ran = []
        return SimpleNamespace(conf=BatoceraConf(conf), live=live, run=lambda *cmd, **kw: self.ran.append(cmd)), conf

    def test_the_sps_settings_dim_off_sleep_kept_no_restart(self):
        dev, conf = self.device(SP)
        self.assertEqual(ks.sync(dev), ["system.batterysaver.mode=none"])
        text = conf.read_text(encoding="utf-8")
        self.assertIn("system.batterysaver.mode=none\n", text)
        for kept in ("system.batterysaver.extendedmode=suspend", "system.idlewatcher.extendedtimer=900", "system.idlewatcher.timer=300",
                     '#system.suspendmode=suspend', 'n64["Paper Mario (USA).z64"].powermode=highperformance'):
            self.assertIn(kept, text)
        self.assertEqual(self.ran, [])                        # a mode is read again at every idle: no restart
        self.assertEqual(ks.sync(dev), [])                    # and the next start changes nothing
        self.assertEqual(conf.read_text(encoding="utf-8"), text)

    def test_the_sleep_is_always_kept(self):
        """Owner's rule: the devices must be able to sleep."""
        for ext, timer, want, restart in (("none", "900", ["system.batterysaver.extendedmode=suspend"], False),
                                          ("shutdown", "900", [], False),                         # the person's own choice: still a sleep
                                          ("suspend", "0", ["system.idlewatcher.extendedtimer=900"], True),
                                          ("suspend", "abc", ["system.idlewatcher.extendedtimer=900"], True),
                                          ("suspend", "1800", [], False)):                         # a longer one of their own stays
            with self.subTest(ext=ext, timer=timer):
                dev, conf = self.device("system.batterysaver.mode=none\n"
                                        f"system.batterysaver.extendedmode={ext}\nsystem.idlewatcher.extendedtimer={timer}\n")
                self.assertEqual(ks.sync(dev), want)
                self.assertEqual(self.ran, [(ks.DAEMON, "restart")] if restart else [])

    def test_missing_keys_take_knullis_defaults(self):
        dev, conf = self.device("# nothing about the battery saver yet\n")
        self.assertEqual(ks.sync(dev), ["system.batterysaver.mode=none"])    # (Knulli's default would be dim)
        text = conf.read_text(encoding="utf-8")
        self.assertNotIn("extendedmode", text)                               # (its default is suspend, its timer 900: left to it)
        self.assertNotIn("extendedtimer", text)
        self.assertEqual(ks.sleep_minutes(dev), 15)

    def test_a_file_that_cant_be_saved_never_stops_a_start(self):
        dev, conf = self.device(SP)
        with mock.patch.object(BatoceraConf, "_set", side_effect=PermissionError("read-only")):
            self.assertEqual(ks.sync(dev), [])
        with mock.patch.object(BatoceraConf, "get", side_effect=RuntimeError("odd")):
            self.assertEqual(ks.sync(dev), [])
        from cartshelf import safe_fs
        safe_fs.TELL[0] = False                                              # (said once, as any failed save: not this test's toast)
        safe_fs._failing.clear()

    def test_only_on_a_live_knulli_handheld(self):
        dev, conf = self.device(SP)
        for live, build, changes in ((True, "lite", True), (False, "lite", False), (True, "pc", False), (True, "android", False)):
            with self.subTest(live=live, build=build):
                conf.write_text(SP, encoding="utf-8", newline="\n")
                dev.live = live
                ks.at_start(SimpleNamespace(device=dev, build=build))
                self.assertEqual("system.batterysaver.mode=none" in conf.read_text(encoding="utf-8"), changes)

    def test_sleep_after_writes_the_timer_and_restarts_only_on_a_change(self):
        """Display & Sound > Sleep after (owner: "can this be a setting we control in our menus? default to 15?")."""
        dev, conf = self.device(SP)
        self.assertEqual(ks.sleep_choice(dev), 15)                          # the SP's 900 s
        self.assertTrue(ks.set_sleep(dev, 15))
        self.assertEqual(self.ran, [])                                      # the same: nothing written, no restart
        self.assertTrue(ks.set_sleep(dev, 30))
        self.assertIn("system.idlewatcher.extendedtimer=1800\n", conf.read_text(encoding="utf-8"))
        self.assertEqual(self.ran, [(ks.DAEMON, "restart")])                # (the daemon reads its timers only at start)
        self.assertEqual(ks.sleep_choice(dev), 30)
        self.assertTrue(ks.set_sleep(dev, 0))                               # never 0 / never: the shortest choice
        self.assertIn("system.idlewatcher.extendedtimer=300\n", conf.read_text(encoding="utf-8"))
        self.assertEqual(ks.SLEEP_CHOICES, (5, 10, 15, 30, 60))
        self.assertNotIn(0, ks.SLEEP_CHOICES)

    def test_sleep_after_keeps_it_a_sleep(self):
        dev, conf = self.device("system.batterysaver.extendedmode=shutdown\n")   # (no timer key: Knulli's own 900 s)
        self.assertTrue(ks.set_sleep(dev, 15))
        text = conf.read_text(encoding="utf-8")
        self.assertIn("system.batterysaver.extendedmode=suspend\n", text)
        self.assertNotIn("extendedtimer", text)                             # 15 = Knulli's default: nothing to write
        self.assertEqual(self.ran, [])

    def test_a_timer_set_elsewhere_shows_as_the_nearest_choice(self):
        for secs, shown in (("1200", 15), ("2700", 30), ("7200", 60), ("300", 5), ("", 15)):
            with self.subTest(secs=secs):
                dev, _ = self.device(f"system.idlewatcher.extendedtimer={secs}\n" if secs else "")
                self.assertEqual(ks.sleep_choice(dev), shown)
        self.assertEqual([w for _, w in ks.row_options()], ["5 min", "10 min", "15 min", "30 min", "1 hour", "5 min, not charging",
                                                             "10 min, not charging", "15 min, not charging", "30 min, not charging",
                                                             "1 hour, not charging"])                # (owner's pick A)

    def test_never_sleep_testing_setting_is_kept_at_start_and_by_sleep_after(self):
        """System > Advanced > Never sleep (testing) (owner: "I am sick of waking up the sp every time")."""
        dev, conf = self.device(SP)
        self.assertIn("system.batterysaver.extendedmode=none (testing: never sleeps)", ks.sync(dev, never=True))
        self.assertIn("system.batterysaver.extendedmode=none\n", conf.read_text(encoding="utf-8"))
        self.assertEqual(ks.sync(dev, never=True), [])                       # the next start leaves it
        self.assertTrue(ks.set_sleep(dev, 30, never=True))                   # the Sleep after row: the timer only
        self.assertIn("system.batterysaver.extendedmode=none\n", conf.read_text(encoding="utf-8"))
        self.assertEqual(ks.sync(dev), ["system.batterysaver.extendedmode=suspend"])   # setting off: the sleep is back
        with mock.patch.object(ks, "CHARGE_PAUSE", conf.parent / "x.pause"):
            ks.at_start(SimpleNamespace(device=dev, build="lite", cfg=SimpleNamespace(sleep_never=True, data_dir=conf.parent)))
        self.assertIn("system.batterysaver.extendedmode=none\n", conf.read_text(encoding="utf-8"))

    def test_only_the_person_switches_never_on(self):
        from cartshelf import record
        from cartshelf.config import Config
        self.assertIs(next(f for f in record.fields(Config) if f.name == "sleep_never").default, False)   # off by default
        root = Path(__file__).resolve().parent.parent / "cartshelf"
        import re
        saves = re.compile(r"save_setting\([^)]*sleep_never|sleep_never\s*=\s*True|setattr\([^)]*sleep_never")
        writers = [p.relative_to(root).as_posix() for p in root.rglob("*.py") if saves.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(writers, ["knulli_saver.py"])                       # only its row's set_never saves it

    def power(self, status):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        for name, cap, st in (("axp2202-battery", "80", status), ("axp2202-usb", None, None)):
            (d / name).mkdir()
            if cap:
                (d / name / "capacity").write_text(cap + "\n", newline="\n")
                (d / name / "status").write_text(st + "\n", newline="\n")
            else:
                (d / name / "online").write_text("1\n", newline="\n")
        return d

    def test_on_the_charger_the_sleep_pauses_only_with_the_rule(self):
        data = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, data, True)
        pause = data / "run" / "battery-saver" / "cartshelf-charging.pause"
        for rule, status, paused in ((True, "Charging", True), (True, "Full", True), (True, "Discharging", False),
                                     (True, "Not charging", False), (False, "Charging", False)):
            with self.subTest(rule=rule, status=status):
                (data / ks.AWAKE_FLAG).unlink(missing_ok=True)
                if rule:
                    (data / ks.AWAKE_FLAG).write_text("x")
                self.assertEqual(ks.apply_charger(data, self.power(status), pause), paused)
                self.assertEqual(pause.exists(), paused)
        self.assertFalse(ks.on_charger(data / "no such folder"))            # (a PC: no power supply folder)

    def test_sleep_minutes_for_the_help(self):
        for timer, minutes in (("900", 15), ("1800", 30), ("30", 15), ("", 15)):
            with self.subTest(timer=timer):
                dev, _ = self.device(f"system.idlewatcher.extendedtimer={timer}\n" if timer else "")
                self.assertEqual(ks.sleep_minutes(dev), minutes)


class InTheApp(unittest.TestCase):
    def setUp(self):
        from cartshelf import rom_setup
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "roms" / "gba").mkdir(parents=True)
        (self.base / "roms" / "gba" / "A.gba").write_bytes(b"x")
        p = mock.patch.object(rom_setup, "candidates", lambda: [])
        p.start()
        self.addCleanup(p.stop)

    def make(self, profile):
        from cartshelf.app import App
        from cartshelf.config import load_config
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)                 # (the PC profile sets its own)
        with mock.patch.object(ks, "at_start", wraps=ks.at_start) as called, mock.patch("cartshelf.pc.sources", return_value=[]):
            app = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile=profile), headless=True)
        self.addCleanup(lambda: app.renderer.art.stop(10.0))
        called.assert_called_once_with(app)                                  # every start asks (it acts only on a live handheld)
        return app

    def test_the_screensaver_row_says_it_on_the_handheld(self):
        from cartshelf import menus
        app = self.make("rg34xx-sp")
        self.assertFalse(app.device.live)                                    # (a PC: the dev conf, never a real knulli.conf)
        help_ = next(i for i in menus.screensaver_items(app) if i.label == "Idle after").help
        self.assertEqual(help_, "After this long without a button CartShelf goes idle (Idle look); any button wakes it. Games never go idle. "
                                "The handheld still sleeps after 15 minutes without a button.")
        app.device.conf.set(ks.SLEEP_TIMER, 1800)
        self.assertIn("sleeps after 30 minutes", next(i for i in menus.screensaver_items(app) if i.label == "Idle after").help)

    def test_sleep_after_on_display_and_sound(self):
        from cartshelf import menus
        app = self.make("rg34xx-sp")
        page = menus.display_sound(app).load()
        labels = [i.label for i in page.items]
        self.assertEqual(labels[-4:], [ks.CONTROL_LABEL, "Idle after", "Idle look", "Sleep after"])
        self.assertLessEqual(len(labels), 8)                                # (9 with Closing the lid: test_menu_layout's NINE_ROW_PAGES)
        row = page.items[-1]
        self.assertEqual([v for v, _ in row.options], [(m, c) for c in (False, True) for m in (5, 10, 15, 30, 60)])   # no "never"
        self.assertEqual(row.value, (15, False))                             # the default "15 min" (Knulli's own 900 s)
        with mock.patch.object(app.device, "run") as ran:
            row.set((30, False))
        self.assertIn("system.idlewatcher.extendedtimer=1800", app.device.conf.path.read_text(encoding="utf-8"))
        ran.assert_called_once_with(ks.DAEMON, "restart")
        self.assertIn("sleeps after 30 minutes", page.items[labels.index("Idle after")].help)   # its help follows at once
        self.assertIn("in games too", row.help)

    def test_never_sleep_in_advanced_start_up_on_the_sp_only(self):
        """System > Advanced > Start-up (Advanced is full at its 8 rows; the manager's go, 2026-12-01)."""
        from cartshelf import menus
        app = self.make("rg34xx-sp")
        self.assertNotIn(ks.NEVER_LABEL, [i.label for i in menus.startup_page(app).load().items])   # the PC run of the handheld: no
        with mock.patch.object(menus, "on_device", return_value=True):
            self.assertNotIn(ks.NEVER_LABEL, [i.label for i in menus.advanced(app).load().items])
            items = menus.startup_page(app).load().items
        row = next(i for i in items if i.label == ks.NEVER_LABEL)
        self.assertEqual((row.kind, row.value), ("toggle", False))
        self.assertIn("uses battery", row.help)
        self.assertIn("power button", row.help)
        row.set(True)
        self.assertTrue(app.cfg.sleep_never)
        self.assertIn("system.batterysaver.extendedmode=none", app.device.conf.path.read_text(encoding="utf-8"))
        row.set(False)
        self.assertFalse(app.cfg.sleep_never)
        self.assertIn("system.batterysaver.extendedmode=suspend", app.device.conf.path.read_text(encoding="utf-8"))

    def test_not_on_the_pc(self):
        from cartshelf import menus
        app = self.make("pc")
        self.assertNotIn("Games never dim", " ".join(i.help or "" for i in menus.screensaver_items(app)))
        self.assertNotIn("Sleep after", [i.label for i in menus.display_sound(app).load().items])


if __name__ == "__main__":
    unittest.main()
