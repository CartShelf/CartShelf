"""Saved Wi-Fi networks (wifi_saved.py, owner 2026-12-11): home Wi-Fi <-> phone hotspot without retyping, the password
optional to keep, never kept as typed, never in config.json or a log, connman's learned copy of the others forgotten."""
import contextlib
import hashlib
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import wifi_saved as ws  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402

PW = "correct horse battery"          # test passwords only
HOT = "hotspot-pass-1"


class Dev:
    """A Device stand-in: live, with a fake connman (`joins` says which keys connect)."""
    def __init__(self, path, joins):
        self.conf = BatoceraConf(path)
        self.live = True
        self.joins = joins
        self.tried = []
        self.busy = 0

    def wifi_enabled(self):
        return self.conf.get("wifi.enabled") == "1"

    def run(self, *cmd, timeout=10):
        return ""                                  # no iw, no connman: nothing is known about the network

    @contextlib.contextmanager
    def wifi_busy(self):
        self.busy += 1
        yield


class WifiSavedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "knulli.conf"
        self.path.write_text("# Knulli\nwifi.enabled=1\nwifi.ssid=Home\nwifi.key=" + PW + "\naudio.volume=60\n", encoding="utf-8")
        self.dev = Dev(self.path, joins=lambda ssid, key: True)
        self.forgotten = []

        def restart(dev, others, ssid="", wpa2=False, told=None):
            self.forgotten.append(list(others))
            dev.tried.append((dev.conf.get("wifi.ssid"), dev.conf.get("wifi.key")))
            return dev.joins(*dev.tried[-1])
        p = mock.patch.object(ws, "_restart", restart)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def text(self):
        return self.path.read_text(encoding="utf-8")

    def test_wpa_key_matches_wpa_passphrase(self):
        # IEEE 802.11i test vector: "password" / "IEEE" (also what wpa_passphrase prints)
        self.assertEqual(ws.wpa_key("IEEE", "password"), "f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e")
        self.assertEqual(ws.wpa_key("x", "short"), "short")              # not a WPA password: unchanged
        self.assertEqual(ws.wpa_key("x", ""), "")                        # an open network
        self.assertEqual(ws.wpa_key("x", "a" * 64), "a" * 64)            # a 64-hex key typed in

    def test_joining_keeps_the_key_never_the_password_and_the_old_one_stays_saved(self):
        self.assertEqual(ws.switch(self.dev, "Phone", HOT), "ok")
        text = self.text()
        self.assertNotIn(HOT, text)
        self.assertIn("wifi.ssid=Phone", text)
        self.assertIn("wifi.key=" + ws.wpa_key("Phone", HOT), text)
        self.assertEqual(ws.saved(self.dev.conf)[1], ("Home", PW))      # Knulli's old entry moves to the list as it was
        self.assertNotIn("wifi2.ssid", text)                             # only the chosen network joins by itself
        self.assertEqual(self.forgotten, [["Home"]])                     # connman's learned copy of home Wi-Fi goes
        self.assertEqual(self.dev.busy, 2)                               # wifi-wake.sh keeps its hands off meanwhile
        self.assertIn("audio.volume=60", text)                           # the rest of the file as it was

    def test_switching_back_needs_no_password(self):
        ws.switch(self.dev, "Phone", HOT)
        self.assertFalse(ws.needs_password(self.dev.conf, "Home", PW))
        self.assertEqual(ws.switch(self.dev, "Home"), "ok")
        self.assertEqual(self.dev.tried[-1], ("Home", PW))
        self.assertEqual(ws.saved(self.dev.conf), [("Home", PW), ("Phone", ws.wpa_key("Phone", HOT))])
        self.assertEqual(self.forgotten[-1], ["Phone"])

    def test_remember_off_keeps_nothing(self):
        ws.set_remember(self.dev.conf, False)
        self.assertEqual(ws.switch(self.dev, "Phone", HOT), "ok")
        self.assertEqual(self.dev.tried[-1], ("Phone", ws.wpa_key("Phone", HOT)))   # connman got it for now
        text = self.text()
        self.assertNotIn("wifi.key=" + ws.wpa_key("Phone", HOT), text)
        self.assertNotIn(HOT, text)
        self.assertTrue(ws.needs_password(self.dev.conf, "Phone", ""))
        ws.switch(self.dev, "Home")
        self.assertEqual([n for n, _ in ws.saved(self.dev.conf)], ["Home"])          # dropped once another is chosen

    def test_wpa3_only_falls_back_to_the_password_as_typed(self):
        self.dev.joins = lambda ssid, key: key == HOT
        self.assertEqual(ws.switch(self.dev, "Phone", HOT), "ok-typed")
        self.assertEqual([k for _, k in self.dev.tried], [ws.wpa_key("Phone", HOT), HOT])

    def test_a_wrong_password_is_never_saved(self):
        self.dev.joins = lambda ssid, key: ssid == "Home"
        self.assertEqual(ws.switch(self.dev, "Phone", "wrong-password"), "failed")
        self.assertNotIn("wifi.key=", self.text())
        self.assertTrue(ws.needs_password(self.dev.conf, "Phone", ""))
        self.assertEqual(ws.switch(self.dev, "Home"), "ok")                          # home is still one press away
        self.assertEqual([n for n, _ in ws.saved(self.dev.conf)], ["Home"])

    def test_save_off_on_the_password_screen_wins_over_the_last_choice(self):
        self.assertEqual(ws.switch(self.dev, "Phone", HOT, keep=False), "ok")
        self.assertTrue(ws.needs_password(self.dev.conf, "Phone", ""))
        self.assertNotIn(ws.wpa_key("Phone", HOT), self.text())

    def test_forget(self):
        ws.switch(self.dev, "Phone", HOT)
        ws.forget(self.dev.conf, "Home")
        self.assertEqual([n for n, _ in ws.saved(self.dev.conf)], ["Phone"])
        self.assertNotIn(PW, self.text())
        ws.forget(self.dev.conf, "Phone")                               # the one in use keeps its name, not its key
        self.assertEqual(ws.saved(self.dev.conf), [("Phone", "")])

    def test_knulli_own_second_and_third_networks_are_read(self):
        self.path.write_text("wifi.enabled=1\nwifi.ssid=Home\nwifi.key=k1k1k1k1\nwifi2.ssid=Work\nwifi2.key=k2k2k2k2\n", encoding="utf-8")
        self.assertEqual([n for n, _ in ws.saved(self.dev.conf)], ["Home", "Work"])
        ws.switch(self.dev, "Home")                                      # moved to our list: Knulli no longer joins it by itself
        self.assertNotIn("wifi2.", self.text())
        self.assertEqual([n for n, _ in ws.saved(self.dev.conf)], ["Home", "Work"])
        self.assertEqual(self.forgotten[-1], ["Work"])

    @unittest.skipUnless(os.name == "posix", "file modes")
    def test_the_file_is_owner_only(self):
        os.chmod(self.path, 0o644)
        ws.switch(self.dev, "Phone", HOT)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_nothing_logs_a_password_or_key(self):
        self.dev.joins = lambda ssid, key: key == HOT
        with self.assertLogs("cartshelf", logging.DEBUG) as logs:
            logging.getLogger("cartshelf").debug("start")
            ws.switch(self.dev, "Phone", HOT)
        said = "\n".join(logs.output)
        self.assertNotIn(HOT, said)
        self.assertNotIn(ws.wpa_key("Phone", HOT), said)


class SaveKeyTests(unittest.TestCase):
    def test_the_save_key_flips_and_only_shows_when_asked(self):
        from cartshelf.keyboard import TextEntry
        self.assertNotIn("Save: On", TextEntry("t", "", lambda v: None).rows[-1])
        save, got = [True], []
        e = TextEntry("t", "", got.append, secret=True, save=save)
        e.row, e.col = len(e.rows) - 1, len(e.rows[-1]) - 1
        e.action("a")
        self.assertEqual((save, e.rows[-1][-1], e.value), ([False], "Save: Off", ""))   # nothing typed into the password
        e.action("start")
        self.assertEqual(got, [""])


class ForgetLearnedTests(unittest.TestCase):
    def test_only_the_named_networks_go(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ("Home", "Phone"):
                (root / f"wifi_0011aabbccdd_{name.encode().hex()}_managed_psk").mkdir()
                (root / f"wifi_0011aabbccdd_{name.encode().hex()}_managed_psk" / "settings").write_text("x")
            (root / "batocera_wifi.config").write_text("x")
            self.assertEqual(ws.forget_learned(["Home"], root), 1)
            self.assertEqual(sorted(p.name for p in root.iterdir()),
                             sorted(["batocera_wifi.config", f"wifi_0011aabbccdd_{'Phone'.encode().hex()}_managed_psk"]))


class RestartTests(unittest.TestCase):
    def test_connman_is_stopped_while_the_learned_copies_go(self):
        calls = []
        home, phone = "Home".encode().hex(), "Phone".encode().hex()
        listing = f"*AO Home  wifi_00aa_{home}_managed_psk\n*A  Phone  wifi_00aa_{phone}_managed_psk\n"

        def run(*a, **k):
            if a[0] == "gdbus":
                return ""
            calls.append(a[1:] if a[0] == "connmanctl" else a[1])
            if a[:2] == ("connmanctl", "services"):
                return listing if ("connect", f"wifi_00aa_{phone}_managed_psk") not in calls else \
                    f"*AR Phone  wifi_00aa_{phone}_managed_psk\n"
            return ""
        dev = SimpleNamespace(live=True, conf=SimpleNamespace(get=lambda k, d="": ""), run=run, ip_address=lambda: "192.168.1.50")
        with mock.patch.object(ws, "_init_script", lambda: "/etc/init.d/S20connman"), mock.patch.object(ws.time, "sleep"), \
                mock.patch.object(ws, "forget_learned", side_effect=lambda n: calls.append(("forget", tuple(n)))):
            self.assertTrue(ws._restart(dev, ["Home"], "Phone"))
        calls = [c for c in calls if c != ("services",)]
        self.assertEqual(calls[:3], ["stop", ("forget", ("Home",)), "start"])
        self.assertIn(("config", f"wifi_00aa_{home}_managed_psk", "--remove"), calls)          # home forgotten on the live connman
        self.assertEqual(calls[-1], ("connect", f"wifi_00aa_{phone}_managed_psk"))


class WifiBusyTests(unittest.TestCase):
    """Device.wifi_busy: the file wifi-wake.sh looks at, there only while CartShelf uses Wi-Fi (2026-12-16)"""
    def test_there_during_the_job_and_gone_after_also_after_an_error(self):
        from cartshelf import device
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(device, "WIFI_BUSY", Path(tmp) / "busy"):
            dev = device.Device(Path(tmp), live=False)
            with dev.wifi_busy():
                self.assertFalse(device.WIFI_BUSY.exists())              # a PC: nothing written
            dev.live = True
            seen = []
            with mock.patch.object(dev, "run", side_effect=lambda *a, **k: seen.append(device.WIFI_BUSY.exists()) or ""):
                dev.wifi_scan()
                dev.wifi_connect("Home", "k")
                dev.wifi_disable()
            self.assertEqual(seen, [True] * 3)
            self.assertFalse(device.WIFI_BUSY.exists())
            with self.assertRaises(RuntimeError), dev.wifi_busy():
                raise RuntimeError
            self.assertFalse(device.WIFI_BUSY.exists())

    def test_the_script_looks_at_the_same_file(self):
        from cartshelf import device
        script = Path(__file__).resolve().parent.parent / "device/knulli/wifi-wake.sh"
        self.assertIn("{CARTSHELF_WIFI_BUSY:-" + device.WIFI_BUSY.as_posix() + "}", script.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
