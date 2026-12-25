"""Networks with WPA2 and WPA3 joined as WPA2 (wifi_wpa2.py), and a failed join that says why (wifi_saved.why_not). Owner, 2026-12-25."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import wifi_saved as ws, wifi_wpa2 as w2  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402

PW = "a test password"
SCAN = """BSS 02:00:00:00:00:01(on wlan0)
\tfreq: 2437
\tsignal: -61.00 dBm
\tSSID: Mixed Net
\tRSN:\t * Version: 1
\t\t * Group cipher: CCMP
\t\t * Authentication suites: PSK SAE
\t\t * Capabilities: 16-PTKSA-RC 1-GTKSA-RC MFP-capable (0x008c)
BSS 02:00:00:00:00:02(on wlan0)
\tsignal: -48.00 dBm
\tSSID: Mixed Net
\tRSN:\t * Version: 1
\t\t * Authentication suites: PSK 00-0f-ac:8
BSS 02:00:00:00:00:03(on wlan0) -- associated
\tsignal: -85.00 dBm
\tSSID: Caf\\xc3\\xa9
\tRSN:\t * Version: 1
\t\t * Authentication suites: PSK
BSS 02:00:00:00:00:04(on wlan0)
\tsignal: -50.00 dBm
\tSSID: New
\tRSN:\t * Version: 1
\t\t * Authentication suites: SAE
BSS 02:00:00:00:00:05(on wlan0)
\tsignal: -50.00 dBm
\tSSID: 
"""


class ScanTests(unittest.TestCase):
    def test_what_each_network_announces(self):
        nets = w2.read_scan(SCAN)
        self.assertEqual(nets, {"Mixed Net": {"auth": {"PSK", "SAE"}, "signal": -48.0},      # its best sender
                                "Café": {"auth": {"PSK"}, "signal": -85.0},
                                "New": {"auth": {"SAE"}, "signal": -50.0}})
        self.assertEqual([w2.mixed(nets[n]) for n in nets], [True, False, False])
        self.assertFalse(w2.mixed(None))
        self.assertEqual(w2.read_scan(None), {})


class CopyTests(unittest.TestCase):
    """on / off against a stand-in connmand (a shell script holding the word) and a stand-in mount."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.prog, self.copy, self.mounts = self.dir / "connmand", self.dir / "copy", self.dir / "mounts"
        self.prog.write_bytes(b"#!/bin/sh\0sae\0 1.42")
        self.mounts.write_text("overlay / overlay rw 0 0\n")
        self.version = {"copy": (0, "1.42\n"), "connmand": (0, "1.42\n")}
        self.ran = []

        def run(*cmd):
            self.ran.append(cmd)
            if cmd[0] == "mount":
                self.mounts.write_text(f"overlay / overlay rw 0 0\ntmpfs {self.prog.as_posix()} tmpfs rw 0 0\n")
            elif cmd[0] == "umount":
                self.mounts.write_text("overlay / overlay rw 0 0\n")
            else:
                code, out = self.version[Path(cmd[0]).name]
                return SimpleNamespace(returncode=code, stdout=out)
            return SimpleNamespace(returncode=0, stdout="")
        for name, value in (("CONNMAND", self.prog), ("COPY", self.copy), ("MOUNTS", self.mounts), ("_run", run)):
            p = mock.patch.object(w2, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_on_and_off_never_touch_the_program_itself(self):
        before = self.prog.read_bytes()
        self.assertTrue(w2.on())
        self.assertTrue(w2.active())
        self.assertEqual(self.prog.read_bytes(), before)
        self.assertEqual(len(self.copy.read_bytes()), len(before))
        self.assertNotIn(b"sae", self.copy.read_bytes())
        n = len(self.ran)
        self.assertTrue(w2.on())                                         # already there: nothing done twice
        self.assertEqual(len(self.ran), n)
        w2.off()
        self.assertFalse(w2.active())

    def test_another_connman_is_left_alone(self):
        for program in (b"no such word", b"\0sae\0 \0sae\0"):
            self.prog.write_bytes(program)
            self.assertFalse(w2.on())
        self.assertFalse(self.copy.exists())
        self.assertEqual(self.ran, [])

    def test_a_copy_that_does_not_run_is_not_used(self):
        for bad in ((126, ""), (0, "")):
            self.version["copy"] = bad
            self.assertFalse(w2.on())
            self.assertFalse(w2.active())

    def test_power_on_asks_only_for_the_chosen_network(self):
        conf = self.dir / "knulli.conf"
        note = f"{w2.KEY}={w2.hex_name('Mixed Net')}\n"
        for text, code in (("wifi.enabled=1\nwifi.ssid=Home\n" + note, 1), ("wifi.enabled=0\nwifi.ssid=Mixed Net\n" + note, 1),
                           ("wifi.enabled=1\nwifi.ssid=Mixed Net\n", 1), ("wifi.enabled=1\nwifi.ssid=Mixed Net\n" + note, 0)):
            conf.write_text(text)
            self.assertEqual(w2.boot(conf), code, text)
        self.assertEqual(w2.boot(conf), 1)                               # in place already: connman isn't restarted again


class SwitchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "knulli.conf"
        path.write_text("wifi.enabled=1\nwifi.ssid=Home\nwifi.key=homehomehome\n")
        import contextlib
        self.dev = SimpleNamespace(conf=BatoceraConf(path), live=True, wifi_busy=contextlib.nullcontext, run=lambda *a, **k: "")
        self.net = {"auth": {"PSK", "SAE"}, "signal": -50.0}
        self.joins = lambda key, wpa2: wpa2
        self.says, self.tried, self.possible, self.now = set(), [], True, False

        def restart(dev, others, ssid="", wpa2=False, told=None):
            self.now = wpa2 and self.possible
            self.tried.append((dev.conf.get("wifi.key"), self.now))
            told |= self.says
            return self.joins(self.tried[-1][0], self.now)
        for obj, name, value in ((ws, "_restart", restart), (w2, "seen", lambda dev, ssid: self.net), (w2, "active", lambda: self.now)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.key = ws.wpa_key("Mixed", PW)

    def test_a_mixed_network_is_joined_as_wpa2_at_once_and_remembered(self):
        self.assertEqual(ws.switch(self.dev, "Mixed", PW), "ok")
        self.assertEqual(self.tried, [(self.key, True)])
        self.assertTrue(w2.noted(self.dev.conf, "Mixed"))
        self.assertNotIn(PW, self.dev.conf.path.read_text())
        ws.switch(self.dev, "Mixed")                                     # saved: the same way
        self.assertEqual(self.tried[-1], (self.key, True))
        ws.switch(self.dev, "Home", "homehomehome")
        ws.forget(self.dev.conf, "Mixed")
        self.assertFalse(w2.noted(self.dev.conf, "Mixed"))

    def test_other_networks_join_exactly_as_before(self):
        self.net, self.joins = {"auth": {"PSK"}, "signal": -50.0}, lambda key, wpa2: True
        self.assertEqual(ws.switch(self.dev, "Plain", PW), "ok")
        self.assertEqual(self.tried, [(ws.wpa_key("Plain", PW), False)])
        self.assertFalse(w2.noted(self.dev.conf, "Plain"))

    def test_a_saved_mixed_network_that_works_stays_as_it_is(self):
        self.joins = lambda key, wpa2: True
        self.assertEqual(ws.switch(self.dev, "Home"), "ok")
        self.assertEqual(self.tried, [("homehomehome", False)])

    def test_where_it_is_not_possible_the_old_ways_are_tried_once_each(self):
        self.possible, why = False, []
        self.assertEqual(ws.switch(self.dev, "Mixed", PW, why=why), "failed")
        self.assertEqual(self.tried, [(self.key, False), (PW, False)])
        self.assertIn("mixes WPA2 and WPA3", why[0])
        self.assertFalse(w2.noted(self.dev.conf, "Mixed"))

    def test_a_join_that_fails_as_wpa2_is_not_tried_the_other_ways(self):
        self.joins, self.says, why = lambda key, wpa2: False, {"listed", "failure", "connect-failed"}, []      # what connman gave for a wrong one
        self.assertEqual(ws.switch(self.dev, "Mixed", PW, why=why), "failed")
        self.assertEqual(self.tried, [(self.key, True)])
        self.assertIn("check the password", why[0])

    def test_a_refused_password_ends_it_and_says_so_without_logging_it(self):
        self.joins, self.says, why = lambda key, wpa2: False, {"listed", "failure", "invalid-key"}, []
        with self.assertLogs("cartshelf", "INFO") as logs:
            self.assertEqual(ws.switch(self.dev, "Mixed", PW, why=why), "failed")
        self.assertEqual(self.tried, [(self.key, True)])
        self.assertIn("refused the password", why[0])
        said = "\n".join(logs.output)
        self.assertIn("password refused", said)
        for secret in (PW, self.key, "Mixed"):
            self.assertNotIn(secret, said)


class WhyTests(unittest.TestCase):
    def test_each_reason_only_when_it_is_known(self):
        def net(*auth, signal=-50.0):
            return {"auth": set(auth), "signal": signal}
        listed = {"listed", "idle"}
        for args, words in (((net("SAE"), listed, False, PW), "WPA3 only"),
                            ((net("802.1X"), listed, False, PW), "user name"),
                            ((net("PSK"), listed, False, "short"), "8 or more"),
                            ((None, set(), False, PW), "isn't in range"),
                            ((net("PSK"), listed | {"configuration"}, False, PW), "no address"),
                            ((net("PSK", signal=-88.0), listed | {"invalid-key"}, False, PW), "too weak"),
                            ((net("PSK"), listed | {"invalid-key"}, False, PW), "refused the password"),
                            ((net("PSK"), listed | {"invalid-key"}, False, None), "refused the saved password"),
                            ((net("PSK", "SAE"), listed | {"invalid-key"}, True, PW), "refused the password"),
                            ((net("PSK", "SAE"), listed | {"invalid-key"}, False, PW), "mixes WPA2 and WPA3"),
                            ((net("PSK", "SAE"), listed | {"configuration"}, False, PW), "mixes WPA2 and WPA3"),
                            ((None, listed | {"invalid-key"}, False, PW), "or a WPA3 network"),
                            ((None, listed | {"connect-failed"}, False, PW), "or a WPA3 network"),
                            ((net("PSK", "SAE"), {"listed", "failure", "connect-failed"}, True, PW), "or move closer"),
                            ((net("PSK"), {"listed", "failure", "connect-failed"}, False, None), "forget it (Y)"),
                            ((net("PSK"), listed, False, PW), "no reason given"),
                            ((None, listed, False, PW), "no reason given")):
            text, _word = ws.why_not("Net", *args)
            self.assertIn(words, text, args)
            if words != "refused the password" and "saved" not in words and "8 or" not in words and "or a" not in words and "move" not in words:
                self.assertNotIn("password", text)

    def test_what_connman_says(self):
        sid = "wifi_020000000001_4e6574_managed_psk"
        out = {("connmanctl", "services"): f"*A  Net   {sid}\n    Other  wifi_020000000001_4f_managed_psk\n",
               ("connmanctl", "services", sid): f"/net/connman/service/{sid}\n  Type = wifi\n  State = failure\n  Error = invalid-key\n"}
        dev = SimpleNamespace(run=lambda *cmd, timeout=10: out.get(cmd, ""))
        self.assertEqual(ws._told(dev, "Net"), {"listed", "failure", "invalid-key"})
        self.assertEqual(ws._told(dev, "Gone"), set())


if __name__ == "__main__":
    unittest.main()
