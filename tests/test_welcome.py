"""The handheld's first-launch page (owner, 2026-12-01: "before taking over a users SP on start up do we ask them on first cartshelf
launch?"; layout B, "Wording OK"; cartshelf/welcome.py): once, on a fresh data folder; all three choices Off and saved at once; nothing in
Knulli's files changes until one is On; Continue by A, B or START; existing installs (config.json there) untouched, the PC never.
A made-up handheld (the SP profile on this PC, welcome.applies forced) with Knulli's settings in the dev conf; nothing real is touched."""
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import temp_dirs  # noqa: E402

from cartshelf import knulli_saver as ks, menus, rom_setup, welcome  # noqa: E402
from cartshelf.ingame import firewall, retroarch  # noqa: E402


class Welcome(unittest.TestCase):
    def setUp(self):
        self.base = temp_dirs.own(self)       # (removed last, tried again while the App's writers finish: WinError 145, 2026-12-04)
        (self.base / "roms" / "gba").mkdir(parents=True)
        (self.base / "roms" / "gba" / "A.gba").write_bytes(b"x")
        self.data = self.base / "data"
        for p in (mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(welcome, "applies", lambda cfg, headless: True)):
            p.start()
            self.addCleanup(p.stop)

    def make(self, profile="rg34xx-sp"):
        from cartshelf.app import App
        from cartshelf.config import load_config
        app = App(load_config(str(self.base / "roms"), str(self.data), dry_run=False, windowed=True, profile=profile), headless=True)
        self.addCleanup(lambda: app.renderer.art.stop(10.0))
        return app

    def saved(self):
        return json.loads((self.data / "config.json").read_text(encoding="utf-8"))

    def knulli(self, app):
        p = app.device.conf.path
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def test_a_new_handheld_is_asked_first_and_everything_starts_off(self):
        app = self.make()
        self.assertEqual({k: self.saved()[k] for k in ("sleep_control", "ingame_menu", "welcome")},
                         {"sleep_control": False, "ingame_menu": False, "welcome": "pending"})   # saved at once: a power cut keeps them
        self.assertEqual(app.menu.title, welcome.TITLE)
        self.assertTrue(app.menu.form)
        rows = [i.label for i in app.menu.items]
        self.assertEqual(rows, [welcome.POWER_ON, welcome.SLEEP, welcome.INGAME, welcome.CONTINUE])
        self.assertEqual([i.value for i in app.menu.items[:3]], [False, False, False])
        self.assertEqual(app.menu.sel, 3)                                   # the cursor on Continue
        self.assertEqual(app.menu.items[3].help, welcome.NOTE)
        with mock.patch.object(welcome, "UPDATES", "Updates: System > Updates."):     # (its place for the Updates line)
            self.assertEqual(welcome.page(app).items[3].help, welcome.NOTE + " Updates: System > Updates.")
        text = self.knulli(app)
        self.assertNotIn(retroarch.KNULLI_KEY, text)                        # nothing in Knulli's files
        self.assertNotIn(ks.MODE, text)

    def test_keeping_everything_off_is_one_press(self):
        for key in ("a", "b", "start"):
            with self.subTest(key=key):
                (self.data / "config.json").unlink(missing_ok=True)
                app = self.make()
                app.menu_action(key)
                self.assertIsNone(app.menu)
                self.assertEqual(self.saved()["welcome"], "done")
                self.assertEqual((self.saved()["sleep_control"], self.saved()["ingame_menu"]), (False, False))
                self.assertIsNone(self.make().menu)                         # the next start: no page

    def test_each_choice_does_its_own_thing(self):
        app = self.make()
        rows = {i.label: i for i in app.menu.items}
        with mock.patch.object(menus, "power_on") as power:
            app.menu = welcome.page(app).load()
            rows = {i.label: i for i in app.menu.items}
            rows[welcome.POWER_ON].set(True)
        power.assert_called_once_with(app, True)
        with mock.patch.object(firewall, "ensure", return_value=True):     # the rule is confirmed first (test_ra_firewall.py)
            rows[welcome.INGAME].set(True)                                  # the in-game session's own setter: save + knulli.conf
        self.assertTrue(self.saved()["ingame_menu"])
        self.assertIn(retroarch.KNULLI_KEY, self.knulli(app))
        with mock.patch.object(app.device, "live", True), mock.patch.object(app.device, "run"), \
                mock.patch.object(ks, "apply_charger") as charger:
            rows[welcome.SLEEP].set(True)
        self.assertTrue(self.saved()["sleep_control"])
        self.assertIn(f"{ks.MODE}={ks.DIM_OFF}", self.knulli(app))          # synced at once
        charger.assert_called_once()

    def test_the_saver_sync_waits_for_the_choice(self):
        app = self.make()
        dev = SimpleNamespace(conf=app.device.conf, live=True, run=lambda *a, **k: None)
        ks.at_start(SimpleNamespace(device=dev, build="lite", cfg=app.cfg))
        self.assertNotIn(ks.MODE, self.knulli(app))                         # Off: nothing written at start
        app.cfg.sleep_control = True
        ks.at_start(SimpleNamespace(device=dev, build="lite", cfg=app.cfg))
        self.assertIn(f"{ks.MODE}={ks.DIM_OFF}", self.knulli(app))

    def test_changing_screensaver_or_sleep_after_is_choosing_it(self):
        for row in ("Idle after", "Sleep after"):
            with self.subTest(row=row):
                (self.data / "config.json").unlink(missing_ok=True)
                app = self.make()
                app.menu = None
                self.assertFalse(app.cfg.sleep_control)
                item = next(i for i in menus.screensaver_items(app) if i.label == row)
                item.set(5 if row == "Idle after" else (30, False))
                self.assertTrue(app.cfg.sleep_control)
                self.assertTrue(self.saved()["sleep_control"])

    def test_off_again_from_display_and_sound_puts_knullis_values_back(self):
        """2026-12-21: the welcome page says each choice can be changed later; this one could only go On. On remembers Knulli's own values
        first, Off puts them back (the daemon restarted for the timer), the charger pause goes, and the next start syncs nothing."""
        app = self.make()
        app.menu = None
        conf = app.device.conf
        for key, value in ((ks.MODE, "dispoff"), (ks.SLEEP_MODE, "shutdown"), (ks.SLEEP_TIMER, "600")):    # the person's own Knulli values
            conf.set(key, value)
        pause = self.base / "cartshelf-charging.pause"
        row = next(i for i in menus.display_sound(app).load().items if i.label == ks.CONTROL_LABEL)
        with mock.patch.object(app.device, "live", True), mock.patch.object(app.device, "run") as ran, \
                mock.patch.object(ks, "CHARGE_PAUSE", pause), mock.patch.object(ks, "stop_charger_watch") as stop, \
                mock.patch.object(ks, "apply_charger"):
            self.assertEqual(row.label, welcome.SLEEP)                       # the welcome page's own words
            self.assertFalse(row.value)
            row.change(True)
            self.assertTrue(self.saved()["sleep_control"])
            self.assertEqual(conf.get(ks.MODE), ks.DIM_OFF)                  # CartShelf's: Knulli's dim off
            self.assertEqual(ks.before(app.cfg.data_dir), {ks.MODE: "dispoff", ks.SLEEP_MODE: "shutdown", ks.SLEEP_TIMER: "600"})
            row.change(True)                                                 # (already On: what is remembered stays Knulli's)
            self.assertEqual(ks.before(app.cfg.data_dir)[ks.MODE], "dispoff")
            conf.set(ks.SLEEP_TIMER, 1800)                                   # Sleep after 30 min, chosen in CartShelf
            pause.touch()
            ran.reset_mock()
            row.change(False)
            self.assertFalse(self.saved()["sleep_control"])
            self.assertEqual([conf.get(k) for k in (ks.MODE, ks.SLEEP_MODE, ks.SLEEP_TIMER)], ["dispoff", "shutdown", "600"])
            ran.assert_called_once_with(ks.DAEMON, "restart")                # (it reads its timers only at start)
            self.assertFalse(pause.exists())
            stop.assert_called_once()
            ks.at_start(SimpleNamespace(device=app.device, build="lite", cfg=app.cfg))
            self.assertEqual(conf.get(ks.MODE), "dispoff")                   # Off: the start-up sync leaves it alone
            ran.reset_mock()
            row.change(True)                                                 # On again: CartShelf's own Sleep after (30 min) comes back
            self.assertEqual(conf.get(ks.SLEEP_TIMER), "1800")
            ran.assert_called_once_with(ks.DAEMON, "restart")
            self.assertEqual(ks.before(app.cfg.data_dir), {ks.MODE: "dispoff", ks.SLEEP_MODE: "shutdown", ks.SLEEP_TIMER: "600"})
            row.change(False)                                                # and Off again: still Knulli's own
            self.assertEqual([conf.get(k) for k in (ks.MODE, ks.SLEEP_MODE, ks.SLEEP_TIMER)], ["dispoff", "shutdown", "600"])

    def test_off_without_remembered_values_gives_knullis_defaults(self):
        """An install that took over before the values were remembered (the owner's SP, the gift SPs): Off removes CartShelf's keys."""
        self.data.mkdir()
        (self.data / "config.json").write_text(json.dumps({"screensaver_minutes": 5}), encoding="utf-8")
        app = self.make()
        conf = app.device.conf
        for key, value in ((ks.MODE, ks.DIM_OFF), (ks.SLEEP_MODE, "none"), (ks.SLEEP_TIMER, "1800")):
            conf.set(key, value)
        with mock.patch.object(app.device, "live", True), mock.patch.object(app.device, "run"), \
                mock.patch.object(ks, "CHARGE_PAUSE", self.base / "p.pause"), mock.patch.object(ks, "stop_charger_watch"):
            self.assertTrue(ks.control(app.cfg))
            ks.set_control(app, False)
        self.assertEqual([conf.get(k, "x") for k in (ks.MODE, ks.SLEEP_MODE, ks.SLEEP_TIMER)], ["x", "x", "x"])   # Knulli's defaults
        conf.set(ks.SLEEP_TIMER, 900)                                        # (SP 4: Knulli writes its defaults back after the restart)
        with mock.patch.object(app.device, "live", True), mock.patch.object(app.device, "run"), mock.patch.object(ks, "apply_charger"):
            ks.set_control(app, True)
        self.assertEqual(conf.get(ks.SLEEP_TIMER), "1800")                   # SP 4 test 2026-12-21: CartShelf's Sleep after came back

    def test_the_control_row_shows_on_after_idle_after_or_sleep_after(self):
        for row in ("Idle after", "Sleep after"):
            with self.subTest(row=row):
                (self.data / "config.json").unlink(missing_ok=True)
                app = self.make()
                items = menus.screensaver_items(app)
                for i in items:
                    i.load()
                self.assertEqual(items[0].label, ks.CONTROL_LABEL)
                self.assertFalse(items[0].value)
                next(i for i in items if i.label == row).change(5 if row == "Idle after" else (30, False))
                self.assertTrue(items[0].value)                              # seen at once, not only after reopening the page

    def test_an_existing_install_keeps_everything(self):
        self.data.mkdir()
        before = {"screensaver_minutes": 0, "games_zoom": "small"}          # the owner's SP: no new keys in it
        (self.data / "config.json").write_text(json.dumps(before), encoding="utf-8")
        app = self.make()
        self.assertIsNone(app.menu)                                         # no page
        self.assertEqual(self.saved(), before)                              # nothing added
        self.assertTrue(ks.control(app.cfg))                                # as it was: CartShelf in control
        from cartshelf.ingame import setting
        self.assertTrue(setting.on(app.cfg))                                # the in-game menu On, as it was

    def test_never_on_a_pc_a_phone_a_dry_run_or_a_test(self):
        mock.patch.stopall()
        with mock.patch.object(rom_setup, "candidates", lambda: []):
            app = self.make()                                               # (headless, not on a device: the real applies)
        self.assertIsNone(app.menu)
        self.assertFalse((self.data / "config.json").exists() and "welcome" in self.saved())
        cfg = SimpleNamespace(profile="rg34xx-sp", dry_run=False, demo=False, data_dir=self.data)
        with mock.patch("cartshelf.config.on_device", return_value=True):
            self.assertTrue(welcome.applies(cfg, False))
            self.assertFalse(welcome.applies(cfg, True))                    # a test's headless App
            self.assertFalse(welcome.applies(SimpleNamespace(**{**vars(cfg), "dry_run": True}), False))
            self.assertFalse(welcome.applies(SimpleNamespace(**{**vars(cfg), "profile": "pc"}), False))
            self.assertFalse(welcome.applies(SimpleNamespace(**{**vars(cfg), "profile": "android"}), False))
        with mock.patch("cartshelf.config.on_device", return_value=False):
            self.assertFalse(welcome.applies(cfg, False))


if __name__ == "__main__":
    unittest.main()
