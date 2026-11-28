"""The handheld's switch for Knulli's Syncthing service (syncthing_switch.py). Nothing is run here: the device is a fake."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import device, share_saves, syncthing_switch as sw  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class Fake:
    """knulli-services as read on the SP: enable / disable edit the list, start / stop act at once."""
    live = True

    def __init__(self, path):
        self.conf = device.BatoceraConf(path)
        self.up, self.calls, self.broken, self.loses, self.dead = False, [], False, False, False

    def run(self, *cmd, timeout=10):
        self.calls.append(" ".join(cmd))
        if cmd[0] == "pidof":
            return "812\n" if self.up else ""
        assert cmd[0] == sw.COMMAND and cmd[2] == "syncthing", cmd
        names = self.conf.get("system.services").split()
        if self.broken:
            return None
        if cmd[1] == "enable":
            names = ["syncthing"] if self.loses else names + ["syncthing"]
        elif cmd[1] == "disable":
            names = [n for n in names if n != "syncthing"]
        else:
            self.up = cmd[1] == "start" and not self.dead
        self.conf.set("system.services", " ".join(names))
        return ""

    def ip_address(self):
        return "192.168.1.60"


class SwitchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        (base / "roms" / "gba" / "A.gba").write_bytes(b"x")
        self.app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        self.conf = base / "knulli.conf"
        self.conf.write_text("# services\nsystem.services=ssh other_service\nother=1\n", encoding="utf-8")
        self.app.device = self.dev = Fake(self.conf)
        p = mock.patch.object(sw, "here", lambda app: True)
        p.start()
        self.addCleanup(p.stop)
        self.app.mode = "home"
        self.app.menu = share_saves.menu(self.app).load()
        self.app.on_action("a")
        self.assertEqual((self.app.menu.title, len(self.app.menu.items)), ("Syncthing", 5))

    def wait(self):
        end = time.monotonic() + 5
        while self.app._bg is not None and time.monotonic() < end:
            self.app._finish_background()
            time.sleep(0.005)
        self.assertIsNone(self.app._bg)

    def values(self):
        return [i.value for i in self.app.menu.items[:4]]

    def did(self):
        return [c.split("/")[-1] for c in self.dev.calls if not c.startswith("pidof")]

    def test_off_and_nothing_done_by_looking(self):
        self.assertEqual(self.values(), [False, "when it is on", "/userdata/saves", "set it on that page first"])
        self.app.render()
        self.assertEqual(self.did(), [])

    def test_it_asks_first_and_cancel_is_chosen(self):
        for ways in (["a"], ["b"], ["start"], ["right", "left", "a"], ["right", "b"]):
            self.app.on_action("a")
            self.assertIsNotNone(self.app.page)
            self.app.render()
            for a in ways:
                self.app.on_action(a)
            self.assertIsNone(self.app.page)
            self.assertEqual(self.app.menu.title, "Syncthing")
            self.assertEqual(self.values()[0], False)
        self.assertEqual(self.did(), [])

    def test_on_and_off_again(self):
        self.app.on_action("a")
        self.app.on_action("right")
        self.app.on_action("a")
        self.wait()
        self.assertEqual(self.did(), ["knulli-services enable syncthing", "knulli-services start syncthing"])
        self.assertEqual(self.app.toast[0], "Syncthing is on")
        self.assertEqual(self.values()[:2], [True, "http://192.168.1.60:8384"])
        self.assertEqual(self.dev.conf.get("system.services").split(), ["ssh", "other_service", "syncthing"])
        self.assertIn("other=1", self.conf.read_text(encoding="utf-8"))
        self.dev.calls.clear()
        self.app.on_action("a")                                  # off: no question
        self.assertIsNone(self.app.page)
        self.wait()
        self.assertEqual(self.did(), ["knulli-services stop syncthing", "knulli-services disable syncthing"])
        self.assertEqual((self.app.toast[0], self.values()[0]), ("Syncthing is off", False))
        self.assertEqual(self.dev.conf.get("system.services").split(), ["ssh", "other_service"])

    def test_ssh_is_never_dropped(self):
        self.dev.loses = True
        self.assertTrue(sw.turn(self.app, True))
        self.assertEqual(set(self.dev.conf.get("system.services").split()), {"ssh", "other_service", "syncthing"})

    def test_one_that_does_not_start_is_not_left_in_the_list(self):
        self.dev.dead = True
        self.assertFalse(sw.turn(self.app, True))
        self.assertEqual(self.dev.conf.get("system.services").split(), ["ssh", "other_service"])
        self.assertFalse(sw.is_on(self.app))

    def test_it_says_when_it_did_not_work(self):
        self.dev.broken = True
        sw.change(self.app, True)
        self.wait()
        self.assertEqual(self.app.toast[0], "Syncthing didn't start")
        self.assertEqual(self.dev.conf.get("system.services"), "ssh other_service")
        self.dev.broken, self.dev.up = False, True
        self.assertTrue(sw.is_on(self.app))                      # started by hand: shows on, and can be stopped
        self.dev.broken = True
        sw.change(self.app, False)
        self.wait()
        self.assertEqual(self.app.toast[0], "Syncthing couldn't be turned off")

    def test_the_question_fits_and_warns(self):
        self.app.on_action("a")
        with mock.patch.object(sw, "text", wraps=sw.text) as drawn:
            self.app.page["draw"](self.app.canvas)
        words = " ".join(c.args[1] for c in drawn.call_args_list)
        for sentence, _ in sw.ASK:
            for w in sentence.split():
                self.assertIn(w, words)
        self.assertNotIn("...", words)
        c = self.app.canvas
        self.assertEqual({c.get_at((x, 480 - 96))[:3] for x in range(30, 690)}, {sw.GROUND})       # clear of the buttons

    def test_steps_are_behind_it(self):
        self.app.menu.sel = 4
        self.app.on_action("a")
        self.assertTrue(self.app.menu.numbered)

    def test_never_its_folder(self):
        src = Path(sw.__file__).read_text(encoding="utf-8")
        for bad in ("configs/syncthing", "config.xml", "key.pem", "urllib", "socket", "shell=True"):
            self.assertNotIn(bad, src)


class NotHereTests(unittest.TestCase):
    def test_no_switch_off_the_handheld(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "roms" / "gba").mkdir(parents=True)
            for profile in ("desktop-dev", "pc"):
                app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1, profile=profile), headless=True)
                self.assertFalse(sw.here(app))
                with mock.patch("cartshelf.menus.on_device", return_value=True):
                    self.assertFalse(sw.here(app))                # not live, and no knulli-services
                self.assertTrue(share_saves.menu(app).items[0].action().numbered)
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
