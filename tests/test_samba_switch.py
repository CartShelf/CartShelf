"""File sharing (Knulli's Samba) on Controls & Wi-Fi (samba_switch.py). Nothing is run here: the device is a fake."""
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

from cartshelf import device, device_name, menus, samba_switch as sw  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class Fake:
    """knulli-services: enable / disable edit the list, start / stop act at once; smbd shows in pidof while up."""
    live = True

    def __init__(self, path):
        self.conf = device.BatoceraConf(path)
        self.up, self.calls, self.broken, self.loses, self.dead = False, [], False, False, False
        self.ip = "192.168.1.60"

    def run(self, *cmd, timeout=10):
        self.calls.append(" ".join(cmd))
        if cmd[0] == "pidof":
            assert cmd[1] == "smbd", cmd
            return "812\n" if self.up else ""
        assert cmd[0] == sw.COMMAND and cmd[2] == "samba", cmd
        names = self.conf.get("system.services").split()
        if self.broken:
            return None
        if cmd[1] == "enable":
            names = ["samba"] if self.loses else names + ["samba"]
        elif cmd[1] == "disable":
            names = [n for n in names if n != "samba"]
        else:
            self.up = cmd[1] == "start" and not self.dead
        self.conf.set("system.services", " ".join(names))
        return ""

    def network_state(self):
        return (self.ip != "not connected", ())

    def ip_address(self):
        return self.ip

    def wifi_enabled(self):
        return True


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
        self.conf.write_text("# services\nsystem.services=ssh other_service\nwifi.ssid=Home\nother=1\n", encoding="utf-8")
        self.app.device = self.dev = Fake(self.conf)
        (base / "hostname").write_text("SP-1\n", encoding="utf-8")                   # the device's name (device_name.py)
        h = mock.patch.object(device_name, "HOSTNAME", base / "hostname")
        h.start()
        self.addCleanup(h.stop)
        p = mock.patch.object(sw, "here", lambda app: True)
        p.start()
        self.addCleanup(p.stop)
        real = sw.subprocess.Popen                               # never a real timer here (a test that wants to look patches it again)
        q = mock.patch.object(sw.subprocess, "Popen", side_effect=lambda *a, **k: None if a and a[0][:1] == ["/bin/sh"] else real(*a, **k))
        q.start()
        self.addCleanup(q.stop)
        self.app.mode = "home"
        self.open()

    def open(self):
        self.app.menu = menus.Menu("Controls & Wi-Fi", menus.wifi_items(self.app)).load()
        labels = [i.label for i in self.app.menu.items]
        self.assertEqual(labels, ["Wi-Fi", "Choose network", "Network", "File sharing"])
        self.app.menu.sel = 3

    def row(self):
        return self.app.menu.items[3]

    def wait(self):
        end = time.monotonic() + 5
        while self.app._bg is not None and time.monotonic() < end:
            self.app._finish_background()
            time.sleep(0.005)
        self.assertIsNone(self.app._bg)

    def did(self):
        return [c.split("/")[-1] for c in self.dev.calls if not c.startswith("pidof")]

    def press(self, *ways):
        for a in ways:
            self.app.on_action(a)

    def test_off_and_nothing_done_by_looking(self):
        self.assertEqual((self.row().kind, self.row().value), ("toggle", False))
        self.assertIn("never public wi-fi", self.row().help.lower())     # owner 12-15: never on public Wi-Fi
        self.assertIn("Drop games here", self.row().help)          # the drop folder (drop_sort.py)
        self.assertEqual(self.app.menu.items[2].shown(), "SP-1 on Home (192.168.1.60)")   # name, network and address on one row
        self.app.render()
        self.assertEqual(self.did(), [])

    def test_network_row_without_an_address(self):
        self.dev.ip = "not connected"
        self.assertEqual(menus.network_line(self.dev), "Not connected")
        self.app.menu.load()
        self.assertEqual(self.app.menu.items[2].shown(), "SP-1: Not connected")

    def question(self, move="a"):
        self.press(move)
        q = self.app.menu
        self.assertEqual((q.title, [i.label for i in q.items], q.sel), ("Turn on file sharing?", ["Cancel", "Turn off after", "Turn on"], 0))
        self.assertTrue(q.question)
        self.assertEqual((q.items[1].value, q.items[1].shown()), ("30", "30 min"))   # 30 min unless changed
        self.assertEqual([k for k, _ in q.items[1].options], ["30", "60", "120", "240", "never"])
        return q

    def test_it_asks_first_on_cartshelfs_question_and_cancel_is_chosen(self):
        for move in ("a", "right", "left"):
            for ways in (["a"], ["b"], ["down", "right", "up", "a"]):
                self.question(move)
                self.app.render()
                self.press(*ways)
                self.assertEqual(self.app.menu.title, "Controls & Wi-Fi")
                self.assertFalse(self.row().value)
                self.open()
        self.assertEqual(self.did(), [])

    def turn_on(self, rights=0):
        q = self.question()
        self.press("down", *["right"] * rights, "down")
        q.question = 1e-9                                        # long ago: the button counts
        self.press("a")
        self.wait()
        return q

    def test_the_time_on_the_question(self):
        q = self.question()
        self.press("down")
        self.app.render()
        for want, shown in (("60", "1 hour"), ("120", "2 hours"), ("240", "4 hours"), ("never", "Never off"), ("30", "30 min")):
            self.press("right")
            self.assertEqual((q.items[1].value, q.items[1].shown()), (want, shown))
            self.assertIn("restart", q.items[1].help)
        self.press("left")
        self.assertEqual(q.items[1].value, "never")
        self.assertEqual(self.did(), [])

    def test_timed_is_not_in_the_start_up_list_and_has_a_timer(self):
        with mock.patch.object(sw.subprocess, "Popen") as popen:
            self.turn_on()                                       # 30 min: Down, Down, A
        self.assertEqual(self.did(), ["knulli-services start samba"])
        self.assertEqual(self.dev.conf.get("system.services").split(), ["ssh", "other_service"])
        self.assertEqual(self.app.menu.title, "Controls & Wi-Fi")
        self.assertTrue(self.row().value)
        self.assertEqual(sw.mode(self.app), "30")
        mins, at = sw.timer(self.app)
        self.assertEqual(mins, 30)
        self.assertAlmostEqual(at, time.time() + 1800, delta=5)
        args, kw = popen.call_args
        self.assertIn("sleep 1800", args[0][2])
        self.assertIn("knulli-services stop samba", args[0][2])
        self.assertTrue(kw["start_new_session"])
        for w in ("\\\\192.168.1.60\\share", "user root", "password linux", "until"):
            self.assertIn(w, self.row().help)
        self.assertTrue(self.app.toast[0].startswith("File sharing is on: \\\\192.168.1.60\\share\\Drop games here, until"))
        self.dev.calls.clear()
        self.press("a")                                          # On -> Off: no question
        self.wait()
        self.assertEqual(self.did(), ["knulli-services stop samba", "knulli-services disable samba"])
        self.assertIsNone(sw.timer(self.app))

    def test_one_hour(self):
        with mock.patch.object(sw.subprocess, "Popen") as popen:
            self.turn_on(rights=1)
        self.assertIn("sleep 3600", popen.call_args[0][0][2])
        self.assertEqual(sw.mode(self.app), "60")

    def test_the_timer_script_stops_only_while_its_token_stands(self):
        with mock.patch.object(sw.subprocess, "Popen") as popen:
            sw.turn(self.app, "30")
        script, f = popen.call_args[0][0][2], popen.call_args[0][0][3]
        token = Path(f).read_text().split()[2]
        self.assertIn(f'[ "$3" = "{token}" ] || exit 0', script)
        with mock.patch.object(sw.subprocess, "Popen"):
            sw.turn(self.app, "never")                           # a newer choice: the file is gone, the old timer does nothing
        self.assertFalse(Path(f).exists())

    def test_never_off_is_in_the_start_up_list_then_off_again(self):
        self.turn_on(rights=4)
        self.assertEqual(self.did(), ["knulli-services enable samba", "knulli-services start samba"])
        self.assertEqual(self.app.toast[0], "File sharing is on: \\\\192.168.1.60\\share\\Drop games here")
        self.assertEqual((self.row().value, sw.mode(self.app)), (True, "never"))
        self.assertIn("until you turn it off", self.row().help)
        self.assertEqual(self.dev.conf.get("system.services").split(), ["ssh", "other_service", "samba"])
        self.assertIn("other=1", self.conf.read_text(encoding="utf-8"))
        self.open()                                              # opened again later: still on, still says where
        self.assertTrue(self.row().value)
        self.dev.calls.clear()
        self.press("right")                                      # On -> Off: no question
        self.wait()
        self.assertEqual(self.did(), ["knulli-services stop samba", "knulli-services disable samba"])
        self.assertEqual((self.app.toast[0], self.row().value), ("File sharing is off", False))
        self.assertIn("never public wi-fi", self.row().help.lower())     # owner 12-15: never on public Wi-Fi
        self.assertIn("Drop games here", self.row().help)          # the drop folder (drop_sort.py)
        self.assertEqual(self.dev.conf.get("system.services").split(), ["ssh", "other_service"])

    def test_a_timer_past_its_time_ends_it(self):
        with mock.patch.object(sw.subprocess, "Popen"):
            sw.turn(self.app, "30")
        f = sw._timer(self.app)
        mins, _at, token = f.read_text().split()
        f.write_text(f"{mins} {time.time() - 5:.0f} {token}\n")
        self.assertEqual(sw.mode(self.app), "off")
        self.assertFalse(self.dev.up)

    def test_ended_by_its_timer_or_a_restart_reads_off(self):
        with mock.patch.object(sw.subprocess, "Popen"):
            sw.turn(self.app, "30")
        self.dev.up = False                                      # the timer stopped it (or a restart: not in the list)
        self.assertEqual(sw.mode(self.app), "off")
        self.assertIsNone(sw.timer(self.app))

    def test_ssh_is_never_dropped(self):
        self.dev.loses = True
        self.assertTrue(sw.turn(self.app, "never"))
        self.assertEqual(set(self.dev.conf.get("system.services").split()), {"ssh", "other_service", "samba"})

    def test_one_that_does_not_start_is_not_left_in_the_list(self):
        self.dev.dead = True
        self.assertFalse(sw.turn(self.app, "never"))
        self.assertEqual(self.dev.conf.get("system.services").split(), ["ssh", "other_service"])
        self.assertFalse(sw.is_on(self.app))
        with mock.patch.object(sw.subprocess, "Popen") as popen:
            self.assertFalse(sw.turn(self.app, "30"))
        popen.assert_not_called()
        self.assertIsNone(sw.timer(self.app))

    def test_it_says_when_it_did_not_work(self):
        self.dev.broken = True
        sw.change(self.app, "never")
        self.wait()
        self.assertEqual(self.app.toast[0], "File sharing didn't start")
        self.assertEqual(self.dev.conf.get("system.services"), "ssh other_service")
        self.dev.broken, self.dev.up = False, True
        self.assertEqual(sw.mode(self.app), "never")             # started some other way: shows on, and can be stopped
        self.dev.broken = True
        sw.change(self.app, "off")
        self.wait()
        self.assertEqual(self.app.toast[0], "File sharing couldn't be turned off")

    def test_the_question_fits_and_warns(self):
        from cartshelf import menu_look as ml
        from cartshelf.art import font
        from cartshelf.scale import px as Px
        ls = sw.lines(self.app)
        said = [ln for words in ls for ln in ml.wrap(words, font(Px(20)), 720 - Px(180), 3)]
        self.assertLessEqual(len(said), 3, said)                  # 3 lines: the three buttons stay clear of the help line
        self.assertNotIn("...", " ".join(said))
        for w in ("SP-1", "\\\\192.168.1.60\\share\\Drop games here", "root", "linux", "anyone", "public Wi-Fi", "trust"):
            self.assertIn(w, " ".join(ls))
        q = self.question()
        q.sel = 1
        with mock.patch.object(ml, "ask_button", wraps=ml.ask_button) as drawn:
            self.app.render()
        self.assertEqual([c.args[2] for c in drawn.call_args_list][-3:], ["Cancel", "Turn off after:  <  30 min  >", "Turn on"])

    def test_the_page_on_the_handheld(self):
        with mock.patch("cartshelf.menus.on_device", return_value=True), mock.patch("cartshelf.menus.knulli_build", return_value=True):
            page = menus.wifi_page(self.app)          # (its own tile since 2026-12-18)
        self.assertLessEqual(len(page.items), 8)      # Vibration and File sharing both here: one scrolls (not in a handheld release yet)
        self.assertIn("File sharing", [i.label for i in page.items])

    def test_never_the_log_in_files(self):
        src = Path(sw.__file__).read_text(encoding="utf-8")
        for bad in ("smb.conf", "smbpasswd", "/etc/shadow", "urllib", "socket", "shell=True"):
            self.assertNotIn(bad, src)


class NotHereTests(unittest.TestCase):
    def test_no_row_off_the_handheld(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "roms" / "gba").mkdir(parents=True)
            for profile in ("desktop-dev", "pc"):
                app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1, profile=profile), headless=True)
                self.assertFalse(sw.here(app))
                with mock.patch("cartshelf.menus.on_device", return_value=True):
                    self.assertFalse(sw.here(app))                # not live, and no knulli-services
                self.assertEqual(sw.items(app), [])
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
