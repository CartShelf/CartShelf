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
        for row in ("Screensaver", "Sleep after"):
            with self.subTest(row=row):
                (self.data / "config.json").unlink(missing_ok=True)
                app = self.make()
                app.menu = None
                self.assertFalse(app.cfg.sleep_control)
                item = next(i for i in menus.screensaver_items(app) if i.label == row)
                item.set(5 if row == "Screensaver" else (30, False))
                self.assertTrue(app.cfg.sleep_control)
                self.assertTrue(self.saved()["sleep_control"])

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
