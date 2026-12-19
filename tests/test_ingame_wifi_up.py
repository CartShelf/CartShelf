"""ingame.watcher.wifi_up: a Wi-Fi interface whatever its name (SP 1 2026-12-19: "rename_wlan0")."""
import tempfile
import unittest
from pathlib import Path

from cartshelf.ingame.watcher import wifi_up


class WifiUpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def iface(self, name, state="up", wireless=False, phy=False):
        d = self.net / name
        d.mkdir()
        (d / "operstate").write_text(state + "\n")
        if wireless:
            (d / "wireless").mkdir()
        if phy:
            (d / "phy80211").mkdir()

    def test_a_renamed_interface_with_wireless_is_wifi(self):
        self.iface("rename_wlan0", wireless=True)
        self.assertTrue(wifi_up(str(self.net)))

    def test_any_name_with_phy80211(self):
        self.iface("wifi0", phy=True)
        self.assertTrue(wifi_up(str(self.net)))

    def test_wlan_in_the_name_without_sysfs_marks(self):
        self.iface("rename_wlan0")
        self.assertTrue(wifi_up(str(self.net)))

    def test_down_or_wired_is_not(self):
        self.iface("wlan0", state="down", wireless=True)
        self.iface("eth0")
        self.iface("lo")
        self.assertFalse(wifi_up(str(self.net)))


if __name__ == "__main__":
    unittest.main()
