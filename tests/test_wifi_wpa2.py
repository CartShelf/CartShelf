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


class SeenTests(unittest.TestCase):
    """What a network announces is kept from the list to the join, however long the password page is open (SP, 2026-12-25)."""
    def setUp(self):
        self.asked, self.says = [], {}

        def run(*cmd, timeout=10):
            self.asked.append("dump" if cmd[-1] == "dump" else "scan")
            said = self.says.get(self.asked[-1], "")
            return said.pop(0) if isinstance(said, list) else said
        self.dev = SimpleNamespace(live=True, run=run)
        for obj, name, value in ((w2, "_wlans", lambda: ["wlan1"]), (w2, "KNOWN", {}), (w2.time, "sleep", lambda s: None)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_known_from_the_list_when_iw_has_forgotten_it(self):
        self.says = {"dump": SCAN}
        w2.note_scan(self.dev)
        self.assertEqual(self.asked, ["dump"])
        self.says = {}                                                   # a minute later: an empty list, and scans are refused
        self.assertTrue(w2.mixed(w2.seen(self.dev, "Mixed Net")))
        self.assertEqual(self.asked, ["dump", "dump"])                   # nothing to wait for

    def test_what_is_read_now_wins(self):
        w2.KNOWN["Mixed Net"] = {"auth": {"PSK"}, "signal": -40.0}
        self.says = {"dump": SCAN}
        self.assertTrue(w2.mixed(w2.seen(self.dev, "Mixed Net")))

    def test_a_scan_that_misses_a_band_does_not_make_it_a_plain_one(self):
        w2.KNOWN["Mixed Net"] = {"auth": {"PSK", "SAE"}, "signal": -40.0}
        self.says = {"dump": "BSS 02:00:00:00:00:01(on wlan0)\n\tsignal: -61.00 dBm\n\tSSID: Mixed Net\n\tRSN:\t * Version: 1\n"
                             "\t\t * Authentication suites: PSK\n"}
        self.assertEqual(w2.seen(self.dev, "Mixed Net"), {"auth": {"PSK", "SAE"}, "signal": -61.0})

    def test_a_refused_scan_is_asked_for_again(self):
        self.says = {"scan": ["", "", SCAN]}
        self.assertTrue(w2.mixed(w2.seen(self.dev, "Mixed Net")))
        self.assertEqual(self.asked, ["dump", "scan", "scan", "scan"])

    def test_not_in_range_ends_after_two_scans_that_worked(self):
        self.says = {"scan": SCAN}
        self.assertIsNone(w2.seen(self.dev, "Elsewhere"))
        self.assertEqual(self.asked, ["dump", "scan", "scan"])

    def test_the_network_list_reads_it(self):
        from cartshelf import device
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(device, "WIFI_BUSY", Path(tmp) / "busy"):
            dev = device.Device(Path(tmp), live=True)
            with mock.patch.object(dev, "run", lambda *cmd, timeout=10: SCAN if cmd[0] == "iw" else "Mixed Net\n"):
                self.assertEqual(dev.wifi_scan(), ["Mixed Net"])
        self.assertTrue(w2.mixed(w2.KNOWN["Mixed Net"]))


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
            if told is not None:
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

    def test_a_look_that_shows_one_band_only_does_not_take_the_note_away(self):
        ws.switch(self.dev, "Mixed", PW)
        self.net = {"auth": {"PSK"}, "signal": -50.0}
        self.assertEqual(ws.switch(self.dev, "Mixed"), "ok")
        self.assertEqual(self.tried[-1], (self.key, True))
        self.assertTrue(w2.noted(self.dev.conf, "Mixed"))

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

    def looks(self, *found):
        """What each look at the networks in range finds, in turn (the last one again after that)."""
        found = list(found)
        p = mock.patch.object(w2, "seen", lambda dev, ssid: found.pop(0) if len(found) > 1 else found[0])
        p.start()
        self.addCleanup(p.stop)

    def test_a_network_not_known_is_tried_as_wpa2_first(self):
        self.looks(None, self.net)                                       # (joined: then it is in the list)
        self.assertEqual(ws.switch(self.dev, "Mixed", PW), "ok")
        self.assertEqual(self.tried, [(self.key, True)])
        self.assertTrue(w2.noted(self.dev.conf, "Mixed"))

    def test_a_plain_one_joined_like_that_is_not_noted_as_mixed(self):
        self.looks(None, {"auth": {"PSK"}, "signal": -50.0})
        self.assertEqual(ws.switch(self.dev, "Plain", PW), "ok")
        self.assertFalse(w2.noted(self.dev.conf, "Plain"))

    def test_not_known_and_not_joined_as_wpa2_the_old_ways_follow(self):
        self.looks(None)
        self.joins = lambda key, wpa2: key == PW                         # a WPA3-only one: the password as typed
        self.assertEqual(ws.switch(self.dev, "Net", PW), "ok-typed")
        self.assertEqual(self.tried, [(ws.wpa_key("Net", PW), True), (ws.wpa_key("Net", PW), False), (PW, False)])
        self.assertFalse(w2.noted(self.dev.conf, "Net"))

    def test_not_known_and_seen_as_mixed_after_it_failed_ends_it(self):
        self.looks(None, self.net)
        self.joins = lambda key, wpa2: False
        self.assertEqual(ws.switch(self.dev, "Mixed", PW), "failed")
        self.assertEqual(self.tried, [(self.key, True)])

    def test_not_known_and_the_password_refused_ends_it_and_says_so(self):
        self.looks(None)
        self.joins, self.says, why = lambda key, wpa2: False, {"listed", "4way_handshake", "reason 15", "connect-failed"}, []
        self.assertEqual(ws.switch(self.dev, "Mixed", PW, why=why), "failed")
        self.assertEqual(self.tried, [(self.key, True)])
        self.assertIn("refused the password", why[0])

    def test_an_open_network_not_known_joins_as_before(self):
        self.looks(None)
        self.joins = lambda key, wpa2: True
        self.assertEqual(ws.switch(self.dev, "Cafe", ""), "ok")
        self.assertEqual(self.tried, [("", False)])

    def test_a_saved_mixed_network_not_seen_at_first(self):
        self.looks(None, self.net)
        ws._write(self.dev.conf, [("Home", "homehomehome"), ("Mixed", self.key)])
        self.assertEqual(ws.switch(self.dev, "Mixed"), "ok")
        self.assertEqual(self.tried, [(self.key, False), (self.key, True)])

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

    def away(self, *listed, ip="not connected"):
        """Home chosen, two others saved; `listed` = what connman lists"""
        ws._write(self.dev.conf, [("Home", "homehomehome"), ("Phone", "p" * 64), ("Mixed", self.key), ("Bare", "")])
        self.dev.live, self.dev.ip_address = False, lambda: ip            # (live only matters to the lock: a file on the device)
        self.net = {"auth": {"PSK"}, "signal": -50.0}
        p = mock.patch.object(ws, "_services", lambda dev: [(ws._hex_name(n), n) for n in listed])
        p.start()
        self.addCleanup(p.stop)
        return ws.other(self.dev)

    def test_another_saved_one_is_joined_when_the_chosen_one_is_gone(self):
        self.joins = lambda key, wpa2: True
        self.assertEqual(self.away("Stranger", "Mixed", "Phone"), 0)
        self.assertEqual([n for n, _ in ws.saved(self.dev.conf)], ["Phone", "Home", "Mixed", "Bare"])       # nothing lost

    def test_nothing_is_done_when_the_chosen_one_is_there_or_none_is(self):
        self.assertEqual(self.away("Home", "Phone"), 1)
        self.assertEqual(self.away("Bare", "Stranger"), 1)
        self.assertEqual(self.away("Phone", ip="192.0.2.5"), 1)
        self.assertEqual(self.tried, [])

    def test_another_one_that_fails_gives_the_choice_back(self):
        self.joins = lambda key, wpa2: False
        self.assertEqual(self.away("Phone"), 2)
        self.assertEqual(ws.saved(self.dev.conf)[:2], [("Home", "homehomehome"), ("Phone", "p" * 64)])
        self.assertEqual(self.tried[-1][0], "homehomehome")               # connman has the chosen one again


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
                            ((net("PSK", "SAE"), listed | {"4way_handshake", "reason 15"}, True, PW), "refused the password"),
                            ((net("PSK", "SAE"), listed | {"4way_handshake", "reason 2"}, True, PW), "refused the password"),
                            ((net("PSK", "SAE"), listed | {"4way_handshake", "completed", "reason 3"}, True, PW), "or move closer"),
                            ((net("PSK", "SAE"), listed | {"status 31"}, True, PW), "asks for WPA3 protection"),
                            ((net("PSK"), listed | {"status 17"}, False, PW), "no more devices"),
                            ((None, listed | {"invalid-key"}, False, PW), "or a WPA3 network"),
                            ((None, listed | {"connect-failed"}, False, PW), "or a WPA3 network"),
                            ((net("PSK", "SAE"), {"listed", "failure", "connect-failed"}, True, PW), "or move closer"),
                            ((net("PSK"), {"listed", "failure", "connect-failed"}, False, None), "forget it (Y)"),
                            ((net("PSK"), listed, False, PW), "check the password, or move closer"),
                            ((net("PSK", "SAE"), listed, True, PW), "check the password, or move closer"),
                            ((net("PSK"), listed, False, None), "no reason given"),
                            ((net(), listed, False, ""), "no reason given"),
                            ((None, listed, False, PW), "check the password, or move closer")):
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

    def test_what_wpa_supplicant_says(self):
        paths = "(<[objectpath '/fi/w1/wpa_supplicant1/Interfaces/4', '/fi/w1/wpa_supplicant1/Interfaces/5']>,)"
        one = "({'State': <'4way_handshake'>, 'Scanning': <false>, 'DisconnectReason': <-15>, 'AuthStatusCode': <0>, 'AssocStatusCode': <31>},)"

        def run(*cmd, timeout=10):
            path = cmd[cmd.index("--object-path") + 1]
            return paths if path.endswith("wpa_supplicant1") else one if path.endswith("/4") else None
        with mock.patch.object(w2.shutil, "which", lambda name: "/usr/bin/" + name):
            self.assertEqual(w2.supplicant(SimpleNamespace(live=True, run=run)), {"/fi/w1/wpa_supplicant1/Interfaces/4": ("4way_handshake", 15, 31)})
            self.assertEqual(w2.supplicant(SimpleNamespace(live=True, run=lambda *a, **k: None)), {})
        with mock.patch.object(w2.shutil, "which", lambda name: None):
            self.assertEqual(w2.supplicant(SimpleNamespace(live=True, run=run)), {})


class WatchTests(unittest.TestCase):
    """The wait for a join (_watch), against a router played back second by second."""
    PATH = "/fi/w1/wpa_supplicant1/Interfaces/4"

    def watch(self, play, wpa2=True, before=None):
        """play(seconds, asked at) -> (connman's words, wpa_supplicant's (state, reason, status), an address there)."""
        self.t, self.asked = 0.0, []

        def ask(dev, ssid):
            self.asked.append(self.t)
            return SimpleNamespace(is_alive=lambda: False)

        def sleep(s):
            self.t += s
        now = lambda: play(self.t, self.asked)                                                          # noqa: E731
        told = set()
        dev = SimpleNamespace(ip_address=lambda: "192.0.2.9" if now()[2] else "not connected")
        with mock.patch.object(ws, "_on", lambda *a: now()[2]), mock.patch.object(ws, "_told", lambda *a: {"listed"} | now()[0]), \
                mock.patch.object(w2, "supplicant", lambda dev: {self.PATH: now()[1]}), mock.patch.object(ws, "_ask", ask), \
                mock.patch.object(ws.time, "sleep", sleep), mock.patch.object(ws.time, "monotonic", lambda: self.t):
            return ws._watch(dev, "Net", wpa2, before or {}, told), told

    def test_a_slow_join_and_a_slow_address_are_waited_for(self):
        def play(t, asked):
            if t < 18:
                return {"association"}, ("associating", 0, 0), False
            return ({"configuration"}, ("completed", 0, 0), False) if t < 50 else ({"ready"}, ("completed", 0, 0), True)
        self.assertTrue(self.watch(play)[0])

    def test_no_address_ends_and_is_told(self):
        got, told = self.watch(lambda t, asked: ({"configuration"}, ("completed", 0, 0), False))
        self.assertFalse(got)
        self.assertLessEqual(self.t, ws.WAIT_ADDRESS + 1)
        self.assertIn("configuration", told)

    def test_a_first_attempt_that_is_cut_off_is_asked_for_again(self):
        def play(t, asked):
            if len(asked) < 2:
                return {"failure"}, ("disconnected", 3, 0), False
            return {"ready"}, ("completed", 0, 0), t > asked[1] + 5
        self.assertTrue(self.watch(play)[0])
        self.assertEqual(self.asked, [0.0, 8.0])
        self.assertFalse(self.watch(play, wpa2=False)[0])                # the old way is asked for once, as before
        self.assertEqual(self.asked, [0.0])

    def test_a_refused_password_is_not_waited_for_or_asked_again(self):
        def play(t, asked):
            return {"association"}, ("4way_handshake", 15 if t > 4 else 0, 0), False
        got, told = self.watch(play)
        self.assertEqual((got, self.asked), (False, []))
        self.assertLessEqual(self.t, ws.WAIT + 1)
        self.assertTrue(ws.refused(told))

    def test_an_answer_from_before_does_not_count(self):
        play = lambda t, asked: ({"idle"}, ("disconnected", 15, 31), False)                              # noqa: E731
        self.assertEqual(self.watch(play, before={self.PATH: ("completed", 15, 31)})[1], {"listed", "idle"})

    def test_a_join_that_never_ends_does(self):
        for wpa2, limit in ((True, ws.WAIT_JOIN), (False, ws.WAIT_JOIN_OLD)):
            self.assertFalse(self.watch(lambda t, asked: ({"association"}, ("associating", 0, 0), False), wpa2)[0])
            self.assertLessEqual(self.t, limit + 1)


if __name__ == "__main__":
    unittest.main()
