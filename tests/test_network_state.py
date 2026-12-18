"""The Network row says whether the handheld is really connected, and a game's end asks for the Wi-Fi back (owner, 2026-12-18: "Please don't
list the network if it's not actually connected"). On a fake /proc/net/route and /sys/class/net; nothing on the PC is asked."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import device, device_name, menus  # noqa: E402

HEAD = "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\n"
OUT = "rename_wlan0\t00000000\t0101A8C0\t0003\t0\t0\t0\t00000000\n"
LAN = "rename_wlan0\t0001A8C0\t00000000\t0001\t0\t0\t0\t00FFFFFF\n"
LO = "1: lo    inet 127.0.0.1/8 scope host lo\n"
ADDR = "4: rename_wlan0    inet 192.168.1.60/24 scope global rename_wlan0\n"
OWN = "4: rename_wlan0    inet 169.254.9.9/16 brd 169.254.255.255 scope link rename_wlan0\n"


class NetworkStateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        conf = device.BatoceraConf(self.dir / "knulli.conf")
        conf.set("wifi.enabled", "1")
        conf.set("wifi.ssid", "Home")
        self.dev = device.Device(self.dir, live=True)
        self.dev.conf = conf
        self.addr = LO + ADDR
        self.ran = []
        (self.dir / "net" / "rename_wlan0").mkdir(parents=True)
        for name, value in (("ROUTES", self.dir / "route"), ("NET", self.dir / "net"), ("WIFI_NOW", self.dir / "now")):
            p = mock.patch.object(device, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(self.dev, "run", side_effect=self.run_)
        p.start()
        self.addCleanup(p.stop)
        self.link(True)

    def run_(self, *cmd, timeout=10):
        self.ran.append(cmd)
        return self.addr

    def link(self, up):
        (self.dir / "net" / "rename_wlan0" / "carrier").write_text("1\n" if up else "0\n")
        (self.dir / "route").write_text(HEAD + (OUT + LAN if up else ""))

    def row(self):
        app = SimpleNamespace(device=self.dev)
        with mock.patch.object(device_name, "current", lambda app: "SP-1"):
            item = device_name.row(app, lambda: menus.network_line(self.dev))
            item.load()
        return item

    def test_address(self):
        self.assertEqual(self.dev.ip_address(), "192.168.1.60")
        for addr in (LO, "", LO + OWN):                        # none, nothing to ask, the handheld's own stand-in
            self.addr = addr
            self.assertEqual(self.dev.ip_address(), "not connected")
        self.addr = LO + ADDR
        self.link(False)                                        # an old address over a link that is gone
        self.assertEqual(self.dev.ip_address(), "not connected")

    def test_the_network_is_only_named_when_connected(self):
        self.assertEqual(self.row().shown(), "SP-1 on Home (192.168.1.60)")
        self.addr = LO
        self.assertEqual(self.row().shown(), "SP-1: Not connected")

    def test_the_row_follows_the_connection(self):
        with mock.patch.object(device_name, "current", lambda app: "SP-1"):
            item = self.row()
            self.ran.clear()
            self.assertFalse(item.follow(100.0))
            item.shown()
            self.assertEqual(self.ran, [])                      # nothing changed: no program, nor for drawing
            self.link(False)
            self.assertFalse(item.follow(100.5))                # not at every frame
            self.assertTrue(item.follow(103.0))
            self.assertEqual(item.shown(), "SP-1: Not connected")
            self.link(True)
            self.assertTrue(item.follow(106.0))
            self.assertEqual(item.shown(), "SP-1 on Home (192.168.1.60)")

    def test_after_a_game(self):
        now = self.dir / "now"
        self.assertFalse(self.dev.wifi_back_soon())             # connected: nothing asked
        self.assertFalse(now.exists())
        self.link(False)
        self.assertTrue(self.dev.wifi_back_soon())
        self.assertTrue(now.exists())
        now.unlink()
        self.dev.conf.set("wifi.enabled", "0")                  # switched off by its user: stays off
        self.assertFalse(self.dev.wifi_back_soon())
        self.dev.conf.set("wifi.enabled", "1")
        self.dev.conf.set("wifi.ssid", "")
        self.assertFalse(self.dev.wifi_back_soon())
        self.assertFalse(now.exists())
        self.assertEqual(self.ran, [])                          # no program started for it

    def test_every_game_end_asks(self):
        import inspect
        from cartshelf.app import App
        self.assertIn("self.device.wifi_back_soon()", inspect.getsource(App._game_ended))

    def test_the_watcher_reads_the_same_file(self):
        script = Path(__file__).resolve().parent.parent / "device" / "knulli" / "wifi-wake.sh"
        self.assertIn(":-/var/run/cartshelf-wifi-now}", script.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
