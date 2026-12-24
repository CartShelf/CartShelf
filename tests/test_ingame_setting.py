"""CartShelf's side of the in-game menu (cartshelf/ingame/setting.py): the System > Advanced On / Off and its knulli.conf line for
RetroArch's commands, nothing on a PC, the pieces prepared before a game, the watcher beside a "Stay open" game and a quit from the
menu taken as a normal quit."""
import json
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

import pygame  # noqa: E402

from cartshelf import launcher, rom_setup  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402
from cartshelf.ingame import firewall, kit, retroarch, setting  # noqa: E402


class Conf(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.path = self.d / "knulli.conf"
        self.path.write_text("# Knulli\naudio.volume=60\n")
        self.conf = BatoceraConf(self.path)
        p = mock.patch.object(firewall, "ensure", return_value=True)   # the rule is there (its own tests: test_ra_firewall.py)
        p.start()
        self.addCleanup(p.stop)

    def test_on_adds_the_line_off_removes_it_and_same_writes_nothing(self):
        cfg = SimpleNamespace(ingame_menu=True)
        setting.apply(cfg, self.conf)
        self.assertEqual(self.conf.get(retroarch.KNULLI_KEY), "true")
        before = self.path.stat().st_mtime_ns
        with mock.patch.object(BatoceraConf, "set", side_effect=AssertionError("written again")):
            setting.apply(cfg, self.conf)
        self.assertEqual(self.path.stat().st_mtime_ns, before)
        cfg.ingame_menu = False
        setting.apply(cfg, self.conf)
        self.assertEqual(self.path.read_text(), "# Knulli\naudio.volume=60\n")       # exactly as before

    def test_the_row(self):
        app = SimpleNamespace(cfg=SimpleNamespace(ingame_menu=True, data_dir=self.d), device=SimpleNamespace(conf=self.conf))
        item = setting.item(app)
        self.assertEqual((item.label, item.kind, item.help), ("In-game menu", "toggle", setting.HELP))
        item.load()
        self.assertTrue(item.value)
        item.change(False)
        self.assertFalse(app.cfg.ingame_menu)
        self.assertFalse(json.loads((self.d / "config.json").read_text())["ingame_menu"])
        self.assertEqual(self.conf.get(retroarch.KNULLI_KEY), "")

    def test_the_advanced_row_chooses_the_background_inline(self):
        """Owner 2026-12-01: "it should use what ever theme the user is setting, but there should be a setting to go back to the
        black background for the ingame menu": Themed by default, Black / Off on the same row (Advanced has no room for a row)."""
        cfg = SimpleNamespace(ingame_menu=True, data_dir=self.d)
        app = SimpleNamespace(cfg=cfg, device=SimpleNamespace(conf=self.conf))
        item = setting.row(app)
        self.assertEqual((item.label, item.kind), ("In-game menu", "choice"))
        self.assertEqual([v for v, _ in item.options], ["themed", "black", "themed_run", "black_run", "off"])
        item.load()
        self.assertEqual(item.value, "themed")                              # never set: themed
        self.assertEqual(setting.look(cfg), "themed")
        with mock.patch.object(setting, "apply", side_effect=AssertionError("knulli.conf for a background")):
            item.change("black")                                            # the background alone: RetroArch's line untouched
        self.assertEqual((setting.look(cfg), cfg.ingame_menu), ("black", True))
        self.assertEqual(json.loads((self.d / "config.json").read_text())["ingame_look"], "black")
        self.assertIsNone(setting.themed_panel(SimpleNamespace(cfg=cfg)))     # Black: the plain panel, nothing drawn
        item.change("off")
        self.assertFalse(cfg.ingame_menu)
        self.assertEqual(self.conf.get(retroarch.KNULLI_KEY), "")
        self.assertEqual(setting.look(cfg), "black")                        # Off keeps the chosen background
        item.load()
        self.assertEqual(item.value, "off")
        item.change("themed")
        self.assertEqual((setting.look(cfg), cfg.ingame_menu), ("themed", True))
        self.assertEqual(self.conf.get(retroarch.KNULLI_KEY), "true")

    def test_keep_running_is_folded_into_the_row(self):
        """Owner's pick A (2026-12-04): Pause · Themed (default) / Pause · Black / Keep running · Themed / Keep running · Black / Off
        on the one row, the help paragraph following the choice; the watcher reads "ingame_keep_running" from config.json."""
        from cartshelf.ingame import watcher
        cfg = SimpleNamespace(ingame_menu=True, data_dir=self.d)
        app = SimpleNamespace(cfg=cfg, device=SimpleNamespace(conf=self.conf))
        item = setting.row(app)
        self.assertEqual([w for _, w in item.options], ["Pause · Themed", "Pause · Black", "Keep running · Themed",
                                                        "Keep running · Black", "Off"])
        item.load()
        self.assertEqual((item.value, item.help), ("themed", setting.ROW_HELPS["themed"]))
        self.assertIn("pause it", item.help)
        with mock.patch.object(setting, "apply", side_effect=AssertionError("knulli.conf for Keep running")):
            item.change("black_run")                                        # RetroArch's line untouched: the menu stays On
        saved = json.loads((self.d / "config.json").read_text())
        self.assertEqual((saved["ingame_look"], saved[setting.RUN_KEY], cfg.ingame_menu), ("black", True, True))
        self.assertTrue(watcher.keep_running(self.d))                       # what the watcher reads at each opening
        self.assertEqual(setting.RUN_KEY, watcher.RUN_KEY)
        self.assertEqual(item.help, setting.ROW_HELPS["black_run"])
        self.assertIn("keep running", item.help)
        item.load()
        self.assertEqual(item.value, "black_run")
        item.change("off")
        self.assertEqual((cfg.ingame_menu, setting.keep_running(cfg), setting.look(cfg)), (False, True, "black"))  # all kept
        self.assertEqual(item.help, setting.ROW_HELPS["off"])
        item.load()
        self.assertEqual(item.value, "off")
        item.change("themed")                                               # Pause again
        self.assertEqual((cfg.ingame_menu, setting.keep_running(cfg), setting.look(cfg)), (True, False, "themed"))
        self.assertFalse(watcher.keep_running(self.d))
        self.assertEqual(set(setting.ROW_HELPS), {v for v, _ in setting.LOOKS})

    def test_settings_from_before_map_as_they_were(self):
        """Themed -> Pause · Themed, Black -> Pause · Black, Off -> Off (configs without "ingame_keep_running")."""
        for old, want in (({}, "themed"), ({"ingame_look": "themed"}, "themed"), ({"ingame_look": "black"}, "black"),
                          ({"ingame_menu": False}, "off"), ({"ingame_menu": False, "ingame_look": "black"}, "off"),
                          ({"ingame_look": "something else"}, "themed")):
            with self.subTest(old):
                cfg = SimpleNamespace(**{"ingame_menu": True, **old})
                self.assertEqual(setting.choice(cfg), want)
                self.assertFalse(setting.keep_running(cfg))
                item = setting.row(SimpleNamespace(cfg=cfg, device=SimpleNamespace(conf=self.conf)))
                item.load()
                self.assertEqual((item.value, item.help), (want, setting.ROW_HELPS[want]))
        from cartshelf.config import load_config
        data = self.d / "data"
        data.mkdir()
        for old, want in (({"ingame_menu": True, "ingame_look": "black"}, "black"), ({"ingame_menu": False}, "off"),
                          ({"ingame_look": "themed"}, "themed")):
            with self.subTest(saved=old):
                (data / "config.json").write_text(json.dumps(old))
                cfg = load_config(str(self.d / "roms"), str(data), dry_run=True, windowed=True, scale=1, profile="rg34xx-sp")
                self.assertIs(cfg.ingame_keep_running, False)
                self.assertEqual(setting.choice(cfg), want)

    def test_the_config_default_is_themed(self):
        from cartshelf.config import Config, _JSON_KEYS
        from cartshelf.record import fields
        self.assertEqual({f.name: f for f in fields(Config)}["ingame_look"].default, "themed")
        self.assertIn("ingame_look", _JSON_KEYS)
        self.assertIs({f.name: f for f in fields(Config)}["ingame_keep_running"].default, False)        # Pause game
        self.assertIn("ingame_keep_running", _JSON_KEYS)
        self.assertEqual(setting.look(SimpleNamespace(ingame_look="anything else")), "themed")


class Launch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "roms" / "gba").mkdir(parents=True)
        (self.base / "roms" / "gba" / "Amber.gba").write_bytes(b"x")
        p = mock.patch.object(rom_setup, "candidates", lambda: [])
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(firewall, "ensure", return_value=True)   # (before every game; its own tests: test_ra_firewall.py)
        p.start()
        self.addCleanup(p.stop)

    def make(self, profile="rg34xx-sp"):
        from cartshelf.app import App
        from cartshelf.config import load_config
        app = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=False, windowed=True, scale=1,
                              profile=profile), headless=True)
        from cartshelf import art, menu_look
        self.addCleanup(menu_look.clear)                # (run last: no font made here outlives pygame.quit)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(lambda: app.renderer.art.stop(10.0))
        self.addCleanup(pygame.quit)
        app.cfg.animations = False
        app.cfg.game_memory = "stay"
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        return app

    def launch(self, app, code):
        calls = []
        with mock.patch.object(setting, "here", return_value=True), \
                mock.patch("cartshelf.ingame.setting.subprocess.Popen", side_effect=lambda *a, **k: calls.append(a[0]) or SimpleNamespace(
                    poll=lambda: 0, terminate=lambda: calls.append("terminate"), wait=lambda timeout=None: 0, kill=lambda: None)), \
                mock.patch.object(launcher, "plan", return_value=["emulatorlauncher", "-system", "gba"]), \
                mock.patch.object(launcher, "run", lambda c: (calls.append("game"), (code == 0, "" if code == 0 else "Emulator exited with code 143"))[1]):
            app.launch(app.game)
        return calls

    def test_stay_open_runs_the_watcher_beside_the_game_and_prepares_the_pieces(self):
        app = self.make()
        calls = self.launch(app, 0)
        self.assertEqual(calls[0][1:4], ["-S", "-m", "cartshelf.ingame.watcher"])     # -S: no site packages (less memory)
        self.assertEqual(calls[1:], ["game", "terminate"])
        self.assertEqual(kit.game_info(app.cfg.data_dir)["title"], app.game.title)
        self.assertTrue(kit.load(kit.folder(app.cfg.data_dir) / kit.BASE))

    def test_a_quit_from_the_menu_is_a_normal_quit(self):
        app = self.make()
        with mock.patch.object(app, "_game_ended") as ended:
            kit.folder(app.cfg.data_dir).mkdir(parents=True, exist_ok=True)

            def game(c):
                (kit.folder(app.cfg.data_dir) / setting.QUIT_MARK).touch()         # the watcher, during the game
                return False, "Emulator exited with code 143"
            with mock.patch.object(setting, "here", return_value=True), \
                    mock.patch("cartshelf.ingame.setting.subprocess.Popen", return_value=SimpleNamespace(
                        poll=lambda: 0, terminate=lambda: None, wait=lambda timeout=None: 0, kill=lambda: None)), \
                    mock.patch.object(launcher, "plan", return_value=["emulatorlauncher"]), mock.patch.object(launcher, "run", game):
                app.launch(app.game)
        ok, message = ended.call_args[0][1:3]
        self.assertEqual((ok, message), (True, ""))
        self.assertFalse((kit.folder(app.cfg.data_dir) / setting.QUIT_MARK).exists())

    def test_an_old_mark_never_hides_a_real_error(self):
        app = self.make()
        kit.folder(app.cfg.data_dir).mkdir(parents=True, exist_ok=True)
        (kit.folder(app.cfg.data_dir) / setting.QUIT_MARK).touch()            # left from an earlier "Close CartShelf" quit
        with mock.patch.object(app, "_game_ended") as ended:
            self.launch(app, 143)
        self.assertFalse(ended.call_args[0][1])

    def test_nothing_on_a_pc_or_when_off(self):
        app = self.make("desktop-dev")
        calls = []
        with mock.patch("cartshelf.ingame.setting.subprocess.Popen", side_effect=lambda *a, **k: calls.append(a)):
            self.assertIsNone(setting.start(app))
            setting.prepare(app, app.game)
        self.assertEqual(calls, [])
        self.assertFalse(kit.folder(app.cfg.data_dir).exists())
        app.cfg.ingame_menu = False
        with mock.patch.object(setting, "here", return_value=True):
            self.assertIsNone(setting.start(app))


if __name__ == "__main__":
    unittest.main()
