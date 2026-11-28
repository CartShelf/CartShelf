"""pc/emulator_ask.py: asked once, only about an emulator CartShelf found by itself (owner, 2026-11-25). Made-up programs; nothing is started."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf import config, launcher, menus, pc, rom_setup  # noqa: E402
from cartshelf.library import LinkGame  # noqa: E402
from cartshelf.pc import custom_menus, emulator_ask as ea, emulator_places as places, emulators as em  # noqa: E402
from cartshelf.systems import BY_ID, PC_SYSTEMS  # noqa: E402


class Ask(unittest.TestCase):
    def setUp(self):
        from cartshelf.app import App
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        for rel in ("roms/nes/A.nes", "roms/nes/B.nes", "roms/switch/C.lnk"):
            self.put(rel)
        self.spots = {}
        for p in (mock.patch("subprocess.Popen", side_effect=AssertionError("started")), mock.patch("os.startfile", create=True, side_effect=AssertionError("started")),
                  mock.patch.object(places, "Windows", side_effect=AssertionError("this PC")), mock.patch.object(em, "_registry", lambda *a: None),
                  mock.patch.dict(os.environ, {"APPDATA": str(self.base / "ad"), "ProgramFiles": str(self.base / "pf")}), mock.patch("shutil.which", lambda n: None),
                  mock.patch.object(custom_menus, "pick_file", side_effect=AssertionError("a dialog")),
                  mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pc, "esde_install", lambda: None),
                  mock.patch.object(places, "find", lambda i: self.spots.get(i, []))):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop(places.ENV, None)
        for s in (pc._TABLES, ea._YES):
            s.clear()
            self.addCleanup(s.clear)
        self.app = App(config.load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.app.menu, self.app.cfg.animations = None, False
        self.went = []
        p = mock.patch.object(self.app, "_begin_launch", lambda g: self.went.append(g.key))
        p.start()
        self.addCleanup(p.stop)
        self.a, self.b = self.app.library["nes"]

    def put(self, rel) -> Path:
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")
        return p

    def have(self, rel="Emus/Mesen.exe"):
        self.spots = {"MESEN": [self.put(rel)]}
        pc.emulator_table(self.app.cfg, refresh=True)
        return self.spots["MESEN"][0]

    def press(self, label):
        self.app.menu.sel = next(i for i, it in enumerate(self.app.menu.items) if it.label.startswith(label))
        self.app.on_action("a")
        self.app.render()

    def again(self):
        """CartShelf starts anew."""
        ea._YES.clear()
        pc._TABLES.clear()

    def test_asked_once_then_never(self):
        exe = self.have()
        self.app.start_launch(self.a)
        m = self.app.menu
        self.assertEqual((m.title, m.sel, [i.label for i in m.items], self.went), ("Start with Mesen?", 0, ["Play", "Choose another program ...", "Not now"], []))
        self.assertEqual(m.paragraph[1:], (f"Game: {self.a.title}", f"Found at: {exe}"))
        self.app.render()
        self.press("Play")
        self.assertEqual((self.app.menu, self.went), (None, [self.a.key]))
        for g in (self.a, self.b):
            self.app.start_launch(g)
        self.again()
        self.app.start_launch(self.b)
        self.assertEqual(self.went, [self.a.key, self.a.key, self.b.key, self.b.key])
        self.assertEqual(json.loads((self.base / "data/found_emulators.json").read_text(encoding="utf-8")), {"asked": {"MESEN": str(exe)}})
        self.assertFalse((self.base / "data/emulators.json").exists())

    def test_not_now_and_b(self):
        self.have()
        for way in ("Not now", "b", "start"):
            self.app.start_launch(self.a)
            self.app.on_action(way) if way in ("b", "start") else self.press(way)
            self.assertEqual((self.app.menu, self.went), (None, []), way)
        self.assertFalse((self.base / "data/found_emulators.json").exists())
        self.app.start_launch(self.a)                                  # asked again
        self.assertIsNotNone(self.app.menu)

    def test_another_place_is_another_program(self):
        self.have()
        self.app.start_launch(self.a)
        self.press("Play")
        self.have("Other/Mesen.exe")
        self.app.start_launch(self.a)
        self.assertEqual((self.app.menu.title, len(self.went)), ("Start with Mesen?", 1))

    def test_choose_another(self):
        self.have()
        mine = self.put("mine/My Emu.exe")
        self.app.start_launch(self.a)
        with mock.patch.object(custom_menus, "pick_file", return_value=None):
            self.press("Choose another")
        self.assertEqual((self.app.menu.title, self.went), ("Start with Mesen?", []))          # nothing chosen: still there
        with mock.patch.object(custom_menus, "pick_file", return_value=str(mine)):
            self.press("Choose another")
        self.assertEqual((self.app.menu, self.went), (None, [self.a.key]))
        self.assertEqual(launcher.plan(self.app.cfg, self.a)[0], str(mine))
        self.again()
        self.app.start_launch(self.b)                                  # the user's own choice: never asked
        self.assertEqual(self.went[-1], self.b.key)

    def test_what_a_rule_says_is_never_asked(self):
        self.have()
        for where in ("EmuDeck", "user"):
            (self.base / "data").mkdir(exist_ok=True)
            if where == "EmuDeck":                                     # RetroArch as it always was
                self.put("ad/EmuDeck/Emulators/RetroArch/retroarch.exe")
                self.put("ad/EmuDeck/Emulators/RetroArch/cores/fceumm_libretro.dll")
            else:
                (self.base / "data/emulators.json").write_text(json.dumps({"emulators": {"MESEN": [str(self.put("x/Mesen.exe"))]}, "systems": {"nes": {"default": "Mesen (Standalone)"}}}), encoding="utf-8")
            pc.emulator_table(self.app.cfg, refresh=True)
            self.app.start_launch(self.a)
            self.assertEqual((self.app.menu, len(self.went)), (None, 1), where)
            self.went.clear()

    def test_retroarch_found_by_itself_is_asked_about(self):
        ra = self.put("Games/RetroArch/retroarch.exe")
        self.put("Games/RetroArch/cores/fceumm_libretro.dll")
        self.spots = {"RETROARCH": [ra]}
        pc.emulator_table(self.app.cfg, refresh=True)
        self.app.start_launch(self.a)
        self.assertEqual(self.app.menu.title, "Start with RetroArch?")

    def test_only_games_that_use_emulators(self):
        self.have()
        steam = LinkGame(next(s for s in PC_SYSTEMS if s.id == "steam"), Path("C:/x"), "S", None, "steam:1", uri="steam://rungameid/1")
        own = LinkGame(BY_ID["nes"], Path("C:/x"), "O", None, "own:1", uri="C:/x/y.exe")
        demo = SimpleNamespace(uri=None, demo=True, system=BY_ID["nes"], path=Path("x.nes"), key="d", title="D")
        with mock.patch.object(pc, "rom_command", side_effect=AssertionError("asked")):
            for g in (steam, own, demo):
                self.assertFalse(ea.ask(self.app, g), g.key)
            for g in self.app.library.get("switch", ()):
                self.assertFalse(ea.ask(self.app, g))
        self.assertTrue(self.app.library.get("switch"))

    def test_nothing_found_is_as_ever(self):
        self.app.start_launch(self.a)
        self.assertEqual((self.app.menu, self.went), (None, [self.a.key]))       # (the launch says what to install)

    def test_a_locked_kiosk_asks_nobody_and_starts_nothing(self):
        exe = self.have()
        self.app.kiosk.set_enabled(True)
        self.app.kiosk.relock()
        self.assertTrue(self.app.kiosk.locked)
        self.app.start_launch(self.a)
        self.assertEqual((self.app.menu, self.went), (None, []))
        self.assertIn("unlock the kiosk", self.app.toast[0])
        ea.approve(self.app.cfg, "MESEN", exe)
        self.app.start_launch(self.a)
        self.assertEqual(self.went, [self.a.key])

    def test_odd_or_unwritable_answers(self):
        exe = self.have()
        path = self.base / "data/found_emulators.json"
        path.parent.mkdir(exist_ok=True)
        for text in ('{"asked": 7}', '{"asked": {"MESEN": 5}}', "{oops", "[]"):
            path.write_text(text, encoding="utf-8")
            self.again()
            self.app.start_launch(self.a)
            self.assertEqual(self.app.menu.title, "Start with Mesen?", text)
            self.app.menu = None
        path.write_text("{oops", encoding="utf-8")
        self.app.start_launch(self.a)
        self.press("Play")                                             # can't be kept: not asked again in this run
        self.app.start_launch(self.a)
        self.assertEqual((len(self.went), path.read_text(encoding="utf-8")), (2, "{oops"))
        self.assertTrue(ea.approved(self.app.cfg, "MESEN", exe))

    def test_what_is_written_by_hand_is_never_touched(self):
        self.have()
        path = self.base / "data/emulators.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text('{"asked": {"mine": 1}, "emulators": {"CEMU": "D:/x.exe"}}', encoding="utf-8")
        before = path.read_bytes()
        pc.emulator_table(self.app.cfg, refresh=True)
        self.app.start_launch(self.a)
        self.press("Play")
        self.assertEqual((self.went, path.read_bytes()), ([self.a.key], before))

    def test_found_between_the_question_and_the_start(self):
        """The search ended while the cart went in: what starts is asked about all the same."""
        self.app.start_launch(self.a)                                  # nothing is known yet
        self.assertEqual((self.app.menu, self.went), (None, [self.a.key]))
        exe = self.have()
        with mock.patch("cartshelf.launcher.run", side_effect=AssertionError("started"), create=True):
            self.app.launch(self.a)
        self.assertEqual(self.app.menu.title, "Start with Mesen?")
        self.assertEqual(self.app.state.recents, [])
        self.press("Play")
        self.assertTrue(ea.approved(self.app.cfg, "MESEN", exe))
        self.assertEqual(self.went, [self.a.key, self.a.key])
        with mock.patch.object(ea, "page", side_effect=AssertionError("asked again")):
            self.app.launch(self.a)                                    # (a dry run: nothing is started)
        self.assertEqual([r for r in self.app.state.recents][:1], [self.a.key])

    def test_an_error_at_the_last_gate_starts_nothing(self):
        self.have()
        with mock.patch.object(ea, "about", side_effect=RuntimeError("x")), self.assertLogs("cartshelf.app", "ERROR"):
            self.app.launch(self.a)
        self.assertEqual(self.app.state.recents, [])
        self.assertIn("Couldn't ask", self.app.toast[0])

    def test_an_error_never_stops_a_game(self):
        self.have()
        with mock.patch.object(ea, "ask", side_effect=RuntimeError("x")), self.assertLogs("cartshelf.app", "ERROR"):
            self.app.start_launch(self.a)
        self.assertEqual(self.went, [self.a.key])


if __name__ == "__main__":
    unittest.main()
