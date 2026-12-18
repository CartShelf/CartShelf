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


def networks(page):
    return [i.label for i in page.items]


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
        self.assertEqual(self.app.toast[0], "Wi-Fi is on, not connected yet")     # (no address: never "connected", owner 2026-12-18)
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
        page = self.app.menu = menus.wifi_page(self.app).load()   # (Wi-Fi has its own tile since 2026-12-18)
        page.sel = [i.label for i in page.items].index("Wi-Fi")
        with mock.patch.object(dev, "wifi_enabled", lambda: False),                 mock.patch.object(dev, "wifi_scan", return_value=["Home", "Cafe"]), mock.patch.object(dev, "wifi_connect") as connect:
            page.items[page.sel].change(True)
            self.assertEqual((self.app.menu.title, self.app.menu.parent), ("Choose network", page))
            self.assertIs(page.items[page.sel].value, False)                  # the switch as it really is
            self.wait_done()
            self.assertEqual(networks(self.app.menu), ["Home", "Cafe"])
        connect.assert_not_called()                                           # nothing joined without a choice

    def test_the_network_page_opens_at_once_and_fills_in(self):
        with mock.patch.object(self.app.device, "wifi_scan", side_effect=self.slow(["Home", "Cafe"])):
            page = menus.wifi_networks(self.app)
            self.assertEqual((networks(page), page.paragraph), ([], ("Scanning for networks...",)))
            self.release.set()
            self.wait_done()
        self.assertEqual((networks(page), page.paragraph), (["Home", "Cafe"], ()))

    def test_connecting_to_a_network_runs_on_the_thread(self):
        with mock.patch.object(self.app.device, "wifi_scan", return_value=["Home"]):
            page = menus.wifi_networks(self.app)
            self.wait_done()
        page.items[0].action()
        typed = {"done": self.app.entry.on_done}
        self.assertTrue(self.app.entry.secret)
        self.assertEqual(self.app.entry.rows[-1][-1], "Save: On")         # the Save key, on by default
        from cartshelf import wifi_saved
        with mock.patch.object(wifi_saved, "_restart", side_effect=self.slow(True)):
            typed["done"]("secret")
            self.assertEqual(self.app.toast[0], "Connecting to Home...")
            self.release.set()
            self.wait_done()
        self.assertEqual(self.app.toast[0], "Connected to Home")

    def test_the_wifi_page_behind_shows_the_new_network(self):
        # owner, 2026-12-11: back on Controls & Wi-Fi (now the Wi-Fi page) it still named the old network until reopened
        from cartshelf import wifi_saved
        dev = self.app.device
        dev.conf.set("wifi.ssid", "Home")
        dev.conf.set("wifi.key", "k" * 64)
        dev.conf.set("wifi.enabled", "1")
        self.app.menu = menus.wifi_page(self.app).load()   # (Wi-Fi has its own tile since 2026-12-18)
        with mock.patch.object(dev, "wifi_scan", return_value=["Home", "Phone"]):
            self.app.open_submenu(menus.wifi_networks(self.app))
            self.wait_done()
        page = self.app.menu
        self.assertEqual(page.items[0].right, "Not connected")          # chosen, but no address: not "In use" (owner, 2026-12-18)
        online = mock.patch.object(dev, "ip_address", return_value="192.168.1.50")
        online.start()
        self.addCleanup(online.stop)
        page.items[1].action()
        with mock.patch.object(wifi_saved, "_restart", return_value=True):
            self.app.entry.on_done("phone-pass-1")
            self.wait_done()
        line = next(i for i in page.parent.items if i.label == "Network")
        self.assertIn(" on Phone", line.shown())          # "<device name> on Phone (IP)" since the device-name row (0.9.12)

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
