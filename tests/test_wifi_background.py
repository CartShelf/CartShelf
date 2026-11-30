"""Wi-Fi never freezes the screen (manager, 2026-11-22; SP perf.log: knulli-wifi on the main thread for 10.8 s):
turning it on / off, scanning and connecting run on a thread (App.background) while a note shows, and the result
comes back on the main thread."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class WifiBackgroundTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "A.nes").write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True,
                                   profile="rg34xx-sp"), headless=True)
        self.release = threading.Event()

    def tearDown(self):
        self.release.set()
        pygame.quit()
        self.tmp.cleanup()

    def wait_done(self):
        job = self.app._bg
        for _ in range(500):
            if job is None or job["finished"]:
                break
            time.sleep(0.01)
        self.app._poll_background()

    def slow(self, result=None):
        def work(*a, **k):
            self.release.wait(10)
            return result
        return work

    def test_turning_wifi_on_returns_at_once_and_reports_after(self):
        dev = self.app.device
        dev.conf.set("wifi.ssid", "Home")
        item = next(i for i in menus.wifi_items(self.app) if i.label == "Wi-Fi")
        with mock.patch.object(dev, "wifi_connect", side_effect=self.slow()) as connect:
            started = time.perf_counter()
            item.set(True)
            self.assertLess(time.perf_counter() - started, 0.5)                   # nothing waited
            self.assertEqual(self.app.toast[0], "Connecting...")
            self.app._poll_background()
            self.assertIsNotNone(self.app._bg)                                     # still running
            self.release.set()
            self.wait_done()
        connect.assert_called_once()
        self.assertEqual(self.app.toast[0], "Wi-Fi on: Home")
        self.assertIsNone(self.app._bg)

    def test_one_job_at_a_time(self):
        dev = self.app.device
        item = next(i for i in menus.wifi_items(self.app) if i.label == "Wi-Fi")
        with mock.patch.object(dev, "wifi_disable", side_effect=self.slow()) as off:
            item.set(False)
            item.set(False)
            self.assertTrue(self.app.toast[0].startswith("Still busy"))
            self.release.set()
            self.wait_done()
        off.assert_called_once()
        self.assertEqual(self.app.toast[0], "Wi-Fi off")

    def test_on_with_no_network_opens_the_list(self):
        # owner's pick A, 2026-11-30 (review-wifi-no-network-before-after.png): it only said "Choose a network first"
        dev = self.app.device
        dev.conf.set("wifi.ssid", "")
        page = self.app.menu = menus.controls(self.app).load()
        page.sel = [i.label for i in page.items].index("Wi-Fi")
        with mock.patch.object(dev, "wifi_enabled", lambda: False),                 mock.patch.object(dev, "wifi_scan", return_value=["Home", "Cafe"]), mock.patch.object(dev, "wifi_connect") as connect:
            page.items[page.sel].change(True)
            self.assertEqual((self.app.menu.title, self.app.menu.parent), ("Choose network", page))
            self.assertIs(page.items[page.sel].value, False)                  # the switch as it really is
            self.wait_done()
            self.assertEqual([i.label for i in self.app.menu.items], ["Home", "Cafe"])
        connect.assert_not_called()                                           # nothing joined without a choice

    def test_the_network_page_opens_at_once_and_fills_in(self):
        with mock.patch.object(self.app.device, "wifi_scan", side_effect=self.slow(["Home", "Cafe"])):
            page = menus.wifi_networks(self.app)
            self.assertEqual((page.items, page.paragraph), ([], ("Scanning for networks...",)))
            self.release.set()
            self.wait_done()
        self.assertEqual(([i.label for i in page.items], page.paragraph), (["Home", "Cafe"], ()))

    def test_connecting_to_a_network_runs_on_the_thread(self):
        with mock.patch.object(self.app.device, "wifi_scan", return_value=["Home"]):
            page = menus.wifi_networks(self.app)
            self.wait_done()
        typed = {}
        with mock.patch.object(self.app, "open_keyboard", lambda title, value, done, secret=False: typed.update(done=done)):
            page.items[0].action()
        with mock.patch.object(self.app.device, "wifi_connect", side_effect=self.slow()), \
                mock.patch.object(self.app.device, "ip_address", return_value="192.168.1.70"):
            typed["done"]("secret")
            self.assertEqual(self.app.toast[0], "Connecting to Home...")
            self.release.set()
            self.wait_done()
        self.assertEqual(self.app.toast[0], "Connected to Home")

    def test_a_failing_job_says_so_and_frees_the_slot(self):
        def boom():
            raise RuntimeError("no radio")
        with self.assertLogs("cartshelf.app", "ERROR"):
            self.assertTrue(self.app.background("Scanning...", boom))
            self.wait_done()
        self.assertIn("failed", self.app.toast[0])
        self.assertIsNone(self.app._bg)


if __name__ == "__main__":
    unittest.main()
