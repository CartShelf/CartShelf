"""The device's name on Wi-Fi (device_name.py): Controls & Wi-Fi > Network renames it. Nothing is run here: the device is a fake."""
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

from cartshelf import device_name as dn, menus, samba_drop, samba_switch as sw  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from test_samba_switch import Fake  # noqa: E402


class CleanTests(unittest.TestCase):
    def test_good_names(self):
        for typed, name in (("SP-1", "SP-1"), (" sp 2 ", "sp-2"), ("My SP", "My-SP"), ("a", "a"), ("RGSP4", "RGSP4"),
                            ("x" * 15, "x" * 15), ("", ""), ("   ", "")):
            self.assertEqual(dn.clean(typed), (name, ""), typed)

    def test_bad_names(self):
        for typed in ("x" * 16, "-sp", "sp-", "sp_1", "sp.1", "1234", "café", "a/b", "\\\\sp", "sp!"):
            name, problem = dn.clean(typed)
            self.assertTrue(problem, typed)


class RowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        (base / "roms" / "gba" / "A.gba").write_bytes(b"x")
        self.app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        conf = base / "knulli.conf"
        conf.write_text("system.services=ssh\nwifi.ssid=Home\n", encoding="utf-8")
        self.app.device = self.dev = Fake(conf)
        self.base = base
        self.host = base / "hostname"
        self.host.write_text("KNULLI\n", encoding="utf-8")
        self.hosts = base / "hosts"
        self.hosts.write_text("127.0.0.1\tlocalhost\n127.0.1.1\tKNULLI\n", encoding="utf-8")
        real_run = self.dev.run

        def run(*cmd, timeout=10):                    # `hostname NAME` changes the fake's name, like the real one
            if cmd[0] == "hostname":
                self.dev.calls.append(" ".join(cmd))
                self.host.write_text(cmd[1] + "\n", encoding="utf-8")
                return ""
            return real_run(*cmd, timeout=timeout)
        self.dev.run = run
        for target, value in ((dn, ("HOSTNAME", self.host)), (dn, ("HOSTS", self.hosts))):
            p = mock.patch.object(target, *value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(sw, "here", lambda app: True)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(samba_drop, "apply", return_value=False)
        self.drop = q.start()
        self.addCleanup(q.stop)
        self.app.mode = "home"
        self.app.menu = menus.Menu("Controls & Wi-Fi", menus.wifi_items(self.app)).load()

    def row(self):
        return next(i for i in self.app.menu.items if i.label == "Network")

    def wait(self):
        for _ in range(400):
            self.app._poll_background()
            if self.app._bg is None:
                return
            time.sleep(0.01)
        self.fail("the job didn't finish")

    def type_name(self, typed):
        self.app.menu.sel = self.app.menu.items.index(self.row())
        self.app.on_action("a")
        entry = self.app.entry
        self.assertIsNotNone(entry)
        self.assertEqual((entry.title, entry.value), (dn.TITLE, dn.current(self.app)))
        entry.value = typed
        entry.finish(True)
        self.wait()

    def test_the_row_shows_name_network_and_address(self):
        self.assertEqual(len(self.app.menu.items), 4)         # no new row (Controls & Wi-Fi stays at 7 on the handheld)
        self.assertEqual((self.row().kind, self.row().shown()), ("text", "KNULLI on Home (192.168.1.60)"))
        self.dev.conf.set("wifi.ssid", "")
        self.assertEqual(self.app.menu.load() and self.row().shown(), "KNULLI on 192.168.1.60")
        self.app.render()

    def test_rename_saves_uses_it_and_says_so(self):
        self.type_name("SP 1")
        self.assertEqual(self.dev.conf.get("system.hostname"), "SP-1")
        self.assertIn("hostname SP-1", self.dev.calls)
        self.assertEqual(self.hosts.read_text(), "127.0.0.1\tlocalhost\n127.0.1.1\tSP-1\n")
        self.assertEqual(self.row().shown(), "SP-1 on Home (192.168.1.60)")
        self.assertIn("\\\\SP-1\\share", self.app.toast[0])
        self.assertFalse([c for c in self.dev.calls if c.startswith(sw.COMMAND)])   # File sharing off: not touched

    def test_a_bad_name_changes_nothing(self):
        self.type_name("sp_1")
        self.assertEqual(self.dev.conf.get("system.hostname"), "")
        self.assertNotIn("hostname sp_1", self.dev.calls)
        self.assertIn("letters, numbers and -", self.app.toast[0])
        self.assertEqual(self.row().shown(), "KNULLI on Home (192.168.1.60)")

    def test_file_sharing_on_restarts_with_the_new_name(self):
        self.dev.up = True
        self.dev.conf.set("system.services", "ssh samba")
        self.type_name("SP-2")
        self.assertEqual([c for c in self.dev.calls if c.startswith(sw.COMMAND)],
                         [f"{sw.COMMAND} stop samba", f"{sw.COMMAND} start samba"])
        self.assertTrue(self.dev.up)
        self.assertEqual(self.dev.conf.get("system.services"), "ssh samba")   # still starts with the device
        self.drop.assert_called_once()

    def test_empty_goes_back_to_knullis_name(self):
        self.dev.conf.set("system.hostname", "SP-1")
        self.type_name("")
        self.assertEqual(self.dev.conf.get("system.hostname"), "")
        self.assertNotIn("hostname", " ".join(c.split()[0] for c in self.dev.calls))
        self.assertIn("after a restart", self.app.toast[0])

    def test_the_question_says_the_name(self):
        self.host.write_text("SP-3\n", encoding="utf-8")
        self.assertIn("This device is SP-3 on Wi-Fi.", " ".join(sw.lines(self.app)))

    def test_the_page_on_the_handheld_gets_no_new_row(self):
        with mock.patch("cartshelf.menus.on_device", return_value=True), mock.patch("cartshelf.menus.knulli_build", return_value=True):
            page = menus.wifi_page(self.app)          # (its own tile since 2026-12-18)
        labels = [i.label for i in page.items]
        self.assertEqual(labels.count("Network"), 1)            # the rename lives on the Network row, no row of its own
        self.assertNotIn("Device name", labels)
        self.assertLessEqual(len(labels), 8)                    # (main also has Controllers there)


class PcTests(unittest.TestCase):
    def test_not_live_reads_the_saved_name_and_runs_nothing(self):
        app = mock.Mock()
        app.device.live = False
        app.device.conf.get.return_value = ""
        self.assertEqual(dn.current(app), "KNULLI")
        app.device.conf.get.return_value = "SP-4"
        self.assertEqual(dn.address(app), "\\\\SP-4\\share")
        app.device.conf.set.return_value = True
        self.assertTrue(dn.apply(app, "SP-5"))
        app.device.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
