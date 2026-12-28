"""device/knulli/wifi-wake.sh (2026-11-28): Wi-Fi switched off and on once when it is stuck after a wake, on a fake
handheld (fake connmanctl / ping / ip / pgrep on PATH, a fake sleep / date clock as bash functions, a fake /proc).
Never on a real device."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "device" / "knulli" / "wifi-wake.sh"
BASH = shutil.which("bash")

TECH = """/net/connman/technology/bluetooth
  Name = Bluetooth
  Type = bluetooth
  Powered = True
  Connected = True
/net/connman/technology/wifi
  Name = WiFi
  Type = wifi
  Powered = {powered}
  Connected = {connected}
"""

ROUTE_HEAD = "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\n"
ROUTE_OUT = "wlan0\t00000000\t0101A8C0\t0003\t0\t0\t0\t00000000\n"
ROUTE_LAN = "wlan0\t0001A8C0\t00000000\t0001\t0\t0\t0\t00FFFFFF\n"
HOME = "Home Net".encode().hex()

FAKES = {
    # connman: the state from a file; disable / enable are written down
    # ("services" lists $FAKE/services; enable / connect run $FAKE/on_enable / on_connect, when a test made one: what they do to the connection)
    "connmanctl": 'case "$1" in technologies) cat "$FAKE/tech" ;; services) cat "$FAKE/services" 2>/dev/null ;; '
                  '*) echo "$*" >> "$FAKE/connman.calls"; if [ -f "$FAKE/on_$1" ]; then . "$FAKE/on_$1"; fi ;; '
                  'esac\n',
    "ping": 'echo "$*" >> "$FAKE/ping.calls"; exit $(cat "$FAKE/ping.exit")\n',
    # (generic example addresses, tools/dev/example_ips.txt: never a real network's)
    # ("ip -o -4 addr show": $FAKE/addr, when a test made one)
    "ip": 'case "$*" in *addr*) cat "$FAKE/addr" 2>/dev/null; exit ;; esac; echo "default via 192.168.1.1 dev rename_wlan0"; echo "192.168.1.0/24 dev rename_wlan0 scope link"\n',
    "pgrep": 'cat "$FAKE/games" 2>/dev/null\n',
}

# A fake clock: sleep moves it on (and, once, by 4 hours: the handheld slept); past $FAKE/stop it ends the script.
# These two are bash functions handed to the script in its environment (BASH_FUNC_<name>%%, which bash takes in as it
# starts), not programs on PATH: the loop tests run up to 180 ticks, and a program there was a new Git Bash process per
# sleep and per date, ~0.1 s each and far more on a busy PC (test_no_wake_no_more_checks: over 60 s 2026-11-30, over
# its 240 s limit in a full suite 2026-12-05; 251 s for the module alone). Same clock, same ticks: only no process
# starts. `local` keeps the script's own variables (t, now, ...) untouched; `exit` ends the script, as the old
# program's kill of its parent did (sleep is never called in a subshell).
FUNCS = {
    "sleep": ('local t n w stop\n'
              'read -r t < "$FAKE/clock"; n=${1%.*}; t=$((t + n))\n'
              'if [ -f "$FAKE/wake_at" ]; then read -r w < "$FAKE/wake_at"\n'
              '  if [ "$t" -ge "$w" ]; then t=$((t + 14400)); rm -f "$FAKE/wake_at"; fi; fi\n'
              'echo "$t" > "$FAKE/clock"\n'
              'if [ -f "$FAKE/at" ]; then read -r w < "$FAKE/at"\n'            # something happens at that time: $FAKE/at_do
              '  if [ "$t" -ge "$w" ]; then rm -f "$FAKE/at"; . "$FAKE/at_do"; fi; fi\n'
              'stop=999999999999; [ -f "$FAKE/stop" ] && read -r stop < "$FAKE/stop"\n'
              '[ "$t" -ge "$stop" ] && exit 0\n'
              'return 0\n'),
    "date": ('local t\n'
             'case "$1" in +%s) read -r t < "$FAKE/clock"; echo "$t" ;; *) echo "2026-11-28 12:00:00" ;; esac\n'),
}


@unittest.skipUnless(BASH, "needs bash")
class WifiWakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake = self.tmp / "fake"
        self.bin = self.tmp / "bin"
        self.data = self.tmp / "userdata/system/cartshelf"
        self.proc = self.tmp / "proc"
        for d in (self.fake, self.bin, self.data, self.proc):
            d.mkdir(parents=True)
        for name, body in FAKES.items():
            f = self.bin / name
            f.write_bytes(("#!/bin/bash\n" + body).encode())
            f.chmod(0o755)
        self.wifi(True, True)
        self.ping_ok(False)
        self.route(True)
        (self.fake / "knulli.conf").write_text("wifi.enabled=1\nwifi.ssid=Home Net\nwifi.key=k\n")
        (self.fake / "clock").write_text("1000000")

    def wifi(self, powered, connected):
        (self.fake / "tech").write_text(TECH.format(powered=powered, connected=connected))

    def route(self, there):
        """/proc/net/route: the network's own line always, the way out (destination 0) only when connected"""
        (self.fake / "route").write_text(ROUTE_HEAD + (ROUTE_OUT if there else "") + ROUTE_LAN * there, newline="\n")

    def ping_ok(self, ok):
        (self.fake / "ping.exit").write_text("0" if ok else "1")

    def game(self, age_s):
        """a running game process (in the fake /proc) that started age_s seconds ago, by the fake clock"""
        pid = "4242"
        (self.fake / "games").write_text(pid + "\n")
        d = self.proc / pid
        d.mkdir(exist_ok=True)
        t = int((self.fake / "clock").read_text()) - age_s
        os.utime(d, (t, t))

    def env(self):
        env = dict(os.environ, FAKE=self.fake.as_posix(), PATH=self.bin.as_posix() + os.pathsep + os.environ["PATH"],
                   CARTSHELF_WW_PROC=self.proc.as_posix(), CARTSHELF_WW_PIDFILE=(self.fake / "ww.pid").as_posix(),
                   CARTSHELF_WW_ROUTES=(self.fake / "route").as_posix(), CARTSHELF_WIFI_BUSY=(self.fake / "busy").as_posix(),
                   CARTSHELF_WIFI_NOW=(self.fake / "now").as_posix(),
                   CARTSHELF_WW_CONFS=(self.fake / "knulli.conf").as_posix(), CARTSHELF_WW_NET=(self.fake / "net").as_posix(),
                   CARTSHELF_WW_INIT=(self.fake / "S20connman").as_posix(),
                   CARTSHELF_WW_GAP="0", CARTSHELF_WW_LISTED="4")
        for name, body in FUNCS.items():
            env[f"BASH_FUNC_{name}%%"] = "() { " + body + "}"
        return env

    def run_script(self, mode, timeout=240):   # a hung loop still fails; a busy PC's slow process starts don't
        r = subprocess.run([BASH, SCRIPT.as_posix(), mode, self.data.as_posix()], env=self.env(), capture_output=True,
                           text=True, timeout=timeout)
        return r.returncode

    def test_the_fake_clock_reaches_the_script(self):
        """bash took the fake sleep / date in (else the loop tests would wait on the real ones until their timeout)"""
        r = subprocess.run([BASH, "-c", 'type -t sleep date; date +%s; sleep 5; date +%s'], env=self.env(),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.split(), ["function", "function", "1000000", "1000005"], r.stderr)

    def toggles(self):
        f = self.fake / "connman.calls"
        return [c for c in f.read_text().splitlines() if c in ("disable wifi", "enable wifi")] if f.exists() else []

    def asked(self):
        """how often connman was asked to join, and which service"""
        f = self.fake / "connman.calls"
        return [c.split()[1] for c in f.read_text().splitlines() if c.startswith("connect ")] if f.exists() else []

    def log(self):
        f = self.data / "wifi-wake.log"
        return f.read_text() if f.exists() else ""

    # -- one check ---------------------------------------------------------------------------------------------
    def test_stuck_connection_is_switched_off_and_on(self):
        self.assertEqual(self.run_script("check"), 0)
        self.assertEqual(self.toggles(), ["disable wifi", "enable wifi"])
        self.assertEqual(len((self.fake / "ping.calls").read_text().splitlines()), 3)      # 3 pings first
        self.assertIn("192.168.1.1", (self.fake / "ping.calls").read_text())                # the gateway
        self.assertIn("switching Wi-Fi off and on", self.log())

    def test_a_working_connection_is_left_alone(self):
        self.ping_ok(True)
        self.run_script("check")
        self.assertEqual(self.toggles(), [])
        self.assertEqual(self.log(), "")

    def test_wifi_switched_off_or_still_connecting_is_left_alone(self):
        for powered, connected in ((False, False), (True, False)):
            with self.subTest(powered=powered, connected=connected):
                self.wifi(powered, connected)
                self.run_script("check")
                self.assertEqual(self.toggles(), [])
                self.assertFalse((self.fake / "ping.calls").exists())

    def test_the_off_switch(self):
        (self.data / "wifi-wake.off").write_text("")
        self.run_script("check")
        self.assertEqual(self.toggles(), [])

    def test_not_while_a_game_is_starting(self):
        self.game(age_s=10)
        self.assertEqual(self.run_script("check"), 2)                # "later"
        self.assertEqual(self.toggles(), [])
        self.game(age_s=600)                                          # running for 10 minutes: not starting
        self.assertEqual(self.run_script("check"), 0)
        self.assertEqual(self.toggles(), ["disable wifi", "enable wifi"])

    def test_the_log_stays_small(self):
        (self.data / "wifi-wake.log").write_text("old line\n" * 5000)
        self.run_script("check")
        self.assertLess(len(self.log().encode()), 32768)              # cut back to its last 100 lines when too big
        self.assertLessEqual(len(self.log().splitlines()), 102)
        self.assertIn("Wi-Fi switched on again", self.log())

    # -- the loop: once after the boot, once after each wake --------------------------------------------------
    def test_once_at_boot_and_once_per_wake(self):
        start = int((self.fake / "clock").read_text())
        (self.fake / "wake_at").write_text(str(start + 300))         # sleeps 4 hours at the 5-minute mark
        (self.fake / "stop").write_text(str(start + 14400 + 1200))   # then runs on for 20 minutes
        self.run_script("run")
        self.assertEqual(self.toggles(), ["disable wifi", "enable wifi"] * 2)  # the boot, the wake: never more

    def test_no_wake_no_more_checks(self):
        start = int((self.fake / "clock").read_text())
        (self.fake / "stop").write_text(str(start + 3600))
        self.run_script("run")
        self.assertEqual(self.toggles(), ["disable wifi", "enable wifi"])      # only the boot's check
        self.assertEqual(len((self.fake / "ping.calls").read_text().splitlines()), 3)

    def test_a_game_starting_puts_the_check_off_not_away(self):
        self.game(age_s=0)
        start = int((self.fake / "clock").read_text())
        (self.fake / "stop").write_text(str(start + 600))
        self.run_script("run")
        self.assertEqual(self.toggles(), ["disable wifi", "enable wifi"])      # done once the game had started
        self.assertIn("a game is starting", self.log())

    # -- a dropped connection (2026-12-16) ----------------------------------------------------------------------
    ON_OFF = ["disable wifi", "enable wifi"]

    def drop(self, services=f"*A  Home Net             wifi_00aa_{HOME}_managed_psk\n", fixed_by=None):
        """The router dropped it: connman on, not connected, no way out. `fixed_by` = which request to join brings it back (None: none)"""
        self.wifi(True, False)
        self.route(False)
        (self.fake / "services").write_text(services, encoding="utf-8", newline="\n")
        (self.fake / "good_route").write_text(ROUTE_HEAD + ROUTE_OUT, newline="\n")
        (self.fake / "good_tech").write_text(TECH.format(powered=True, connected=True), newline="\n")
        if fixed_by:
            self.fixed("connect", fixed_by)

    def fixed(self, by, n):
        """the n-th `connmanctl connect` / `enable` brings the connection back"""
        (self.fake / f"on_{by}").write_text(
            f'if [ "$(grep -c "^{by} " "$FAKE/connman.calls")" -ge {n} ]; then\n'
            'cp "$FAKE/good_route" "$FAKE/route"; cp "$FAKE/good_tech" "$FAKE/tech"; fi\n', newline="\n")

    def run_for(self, seconds):
        (self.fake / "stop").write_text(str(int((self.fake / "clock").read_text()) + seconds))
        self.run_script("run")

    def tries(self):
        self.assertEqual(self.toggles(), self.ON_OFF * (len(self.toggles()) // 2))     # always off then on, never left off
        return self.log().count("lost its connection")

    def running(self, *argv):
        d = self.proc / "777"
        d.mkdir(exist_ok=True)
        (d / "cmdline").write_bytes("\0".join(argv).encode() + b"\0")

    def test_a_dropped_connection_comes_back_when_connman_is_asked(self):
        self.drop(fixed_by=1)
        self.run_for(1800)
        self.assertEqual((self.tries(), self.toggles()), (1, []))      # back: no more tries, Wi-Fi was never switched off
        self.assertEqual(self.asked(), [f"wifi_00aa_{HOME}_managed_psk"])
        self.assertIn("lost its connection (seen)", self.log())
        self.assertIn("connected again", self.log())
        self.assertNotIn("Home Net", self.log())                       # no network name in the log
        self.assertNotIn(HOME, self.log())

    def test_off_and_on_when_asking_is_not_enough_and_a_second_time(self):
        """SP 4, 2026-12-16: after the first off / on connman only kept scanning; the second one joined"""
        for n, switches in ((2, 1), (3, 2)):
            with self.subTest(n=n):
                self.setUp()
                self.drop(fixed_by=n)
                self.run_for(600)
                self.assertEqual((self.tries(), self.toggles()), (1, self.ON_OFF * switches))   # all in the first try
                self.assertIn("connected again", self.log())

    def test_the_third_try_restarts_the_network_service(self):
        self.drop()
        (self.fake / "S20connman").write_text(
            '#!/bin/bash\necho "$1" >> "$FAKE/init.calls"\n'
            '[ "$1" = start ] && { cp "$FAKE/good_route" "$FAKE/route"; cp "$FAKE/good_tech" "$FAKE/tech"; }\ntrue\n', newline="\n")
        (self.fake / "S20connman").chmod(0o755)
        self.run_for(700)
        self.assertEqual(self.tries(), 3)
        self.assertEqual((self.fake / "init.calls").read_text().split(), ["stop", "start"])
        self.assertEqual(len(self.toggles()), 8)                       # the first two tries only

    def test_a_mixed_network_not_joined_as_wpa2_at_power_on_is_by_the_first_try(self):
        """cartshelf/wifi_wpa2.py couldn't run then (CartShelf was using Wi-Fi): only its copy of connman gets in"""
        fix = 'cp "$FAKE/good_route" "$FAKE/route"; cp "$FAKE/good_tech" "$FAKE/tech"\n'
        for name, body in (("S20connman", '#!/bin/bash\necho "$1" >> "$FAKE/init.calls"\n[ "$1" = start ] && [ -f "$FAKE/copy" ] && { ' + fix.strip() + "; }\ntrue\n"),
                           ("../bin/python3", '#!/bin/bash\necho "$*" >> "$FAKE/py.calls"\n[ -f "$FAKE/copy" ] && exit 1\n'
                                              '[ "$(wc -l < "$FAKE/py.calls")" -gt 1 ] || exit 1\n: > "$FAKE/copy"\n')):
            (self.fake / name).write_text(body, newline="\n")
            (self.fake / name).chmod(0o755)
        self.drop()
        with open(self.fake / "knulli.conf", "a") as f:
            f.write(f"cartshelf.wifi.wpa2={HOME}\n")
        self.run_for(300)
        self.assertEqual((self.tries(), self.toggles()), (1, []))
        self.assertEqual((self.fake / "init.calls").read_text().split(), ["stop", "start"])
        self.assertIn("-m cartshelf.wifi_wpa2 boot", (self.fake / "py.calls").read_text())
        self.assertIn("connected again", self.log())

    OTHER = "Phone\u2019s Net".encode().hex()

    def others(self, listed=True, key="k2", code=0):
        """another saved network, and a python3 that joins it (code 0) or not"""
        with open(self.fake / "knulli.conf", "a", encoding="utf-8") as f:
            f.write(f"cartshelf.wifi.1.ssid=Phone\u2019s Net\ncartshelf.wifi.1.key={key}\n")
        body = '#!/bin/bash\nread -r t < "$FAKE/clock"; echo "$t $*" >> "$FAKE/py.calls"\n' \
               + ('cp "$FAKE/good_route" "$FAKE/route"; cp "$FAKE/good_tech" "$FAKE/tech"\n' if code == 0 else f"exit {code}\n")
        (self.bin / "python3").write_text(body, newline="\n")
        (self.bin / "python3").chmod(0o755)
        return f"    Phone\u2019s Net     wifi_00aa_{self.OTHER}_managed_psk\n" if listed else ""

    def joins(self):
        f = self.fake / "py.calls"
        return [int(c.split()[0]) - 1000000 for c in f.read_text().splitlines() if "cartshelf.wifi_saved other" in c] if f.exists() else []

    def test_another_saved_network_when_the_chosen_one_is_not_there(self):
        self.drop(services=self.others())
        self.run_for(1200)
        self.assertEqual(len(self.joins()), 1)
        self.assertTrue(60 <= self.joins()[0] <= 130, self.joins())
        self.assertEqual((self.tries(), self.toggles()), (0, []))
        self.assertIn("  joined", self.log())
        self.assertNotIn("Phone", self.log())

    def test_the_chosen_one_is_never_left_while_it_is_there(self):
        self.drop(services=f"*A  Home Net   wifi_00aa_{HOME}_managed_psk\n" + self.others())
        self.run_for(1500)
        self.assertEqual(self.joins(), [])
        self.assertGreater(self.tries(), 3)

    def test_no_other_one_here_or_its_password_not_kept(self):
        for listed, key in ((False, "k2"), (True, "")):
            with self.subTest(listed=listed, key=key):
                self.setUp()
                self.drop(services=self.others(listed, key))
                self.run_for(600)
                self.assertEqual(self.joins(), [])

    def test_another_one_that_fails_is_left_alone_for_a_while(self):
        self.drop(services=self.others(code=2))
        self.run_for(1500)
        self.assertEqual(len(self.joins()), 2)
        self.assertGreaterEqual(self.joins()[1] - self.joins()[0], 900)

    def test_never_another_one_during_a_game(self):
        self.drop(services=self.others())
        self.running("/usr/bin/retroarch", "-L", "core.so", "/userdata/roms/snes/A.sfc")
        self.run_for(900)
        self.assertEqual(self.joins(), [])

    def test_a_router_that_restarts_gets_its_two_tries_first(self):
        self.ping_ok(True)
        line = self.others()
        (self.fake / "good_route").write_text(ROUTE_HEAD + ROUTE_OUT, newline="\n")
        (self.fake / "good_tech").write_text(TECH.format(powered=True, connected=True), newline="\n")
        (self.fake / "gone_tech").write_text(TECH.format(powered=True, connected=False), newline="\n")
        (self.fake / "gone_route").write_text(ROUTE_HEAD, newline="\n")
        (self.fake / "services").write_text(line, encoding="utf-8", newline="\n")
        (self.fake / "at").write_text("1000100")
        (self.fake / "at_do").write_text('cp "$FAKE/gone_tech" "$FAKE/tech"; cp "$FAKE/gone_route" "$FAKE/route"\n', newline="\n")
        self.run_for(1500)
        self.assertEqual((self.tries(), len(self.joins())), (2, 1))
        self.assertGreater(self.joins()[0], 100 + 150)

    def test_an_empty_list_after_the_switch_is_not_out_of_range(self):
        """the network was there at the drop and is missing from the list after the off / on: tried again soon, not in 15 minutes"""
        self.drop()
        (self.fake / "on_disable").write_text(': > "$FAKE/services"\n', newline="\n")
        self.run_for(420)
        self.assertGreaterEqual(self.tries(), 2)

    def test_every_look_is_in_the_log_when_asked(self):
        self.drop(services="")
        self.run_for(240)
        once = self.log().count("isn't in range")
        (self.fake / "ww.pid").unlink()
        with mock.patch.dict(os.environ, {"CARTSHELF_WW_VERBOSE": "1"}):
            self.run_for(240)
        self.assertEqual(once, 1)
        self.assertGreater(self.log().count("isn't in range"), 2)

    def test_a_router_that_goes_dark_is_tried_early_too(self):
        """SP 4's third check: connected, then gone from connman's list before the first look: "not in range" for 15 minutes"""
        for asleep, tries in ((False, (2, 3, 4)), (True, (0,))):
            with self.subTest(asleep=asleep):
                self.setUp()
                self.ping_ok(True)
                start = int((self.fake / "clock").read_text())
                (self.fake / "services").write_text("")
                (self.fake / "gone_tech").write_text(TECH.format(powered=True, connected=False), newline="\n")
                (self.fake / "gone_route").write_text(ROUTE_HEAD, newline="\n")
                (self.fake / "at_do").write_text('cp "$FAKE/gone_tech" "$FAKE/tech"; cp "$FAKE/gone_route" "$FAKE/route"\n', newline="\n")
                (self.fake / "at").write_text(str(start + 100))
                slept = 0
                if asleep:                                            # carried away while it slept: not tried early
                    (self.fake / "wake_at").write_text(str(start + 100))
                    slept = 14400
                (self.fake / "stop").write_text(str(start + slept + 600))
                self.run_script("run")
                self.assertIn(self.tries(), tries)

    def test_connected_in_name_only(self):
        """SP 4's second check: the link was cut, and connman went on saying online, with its route still there"""
        self.drop()
        self.wifi(True, True)
        self.route(True)
        carrier = self.fake / "net/wlan0/carrier"
        carrier.parent.mkdir(parents=True)
        for up, tries in (("1", 0), ("0", 1), ("", 1)):               # "": what a switched-off interface gives
            with self.subTest(up=up):
                (self.fake / "connman.calls").unlink(missing_ok=True)
                (self.data / "wifi-wake.log").unlink(missing_ok=True)
                (self.fake / "ww.pid").unlink(missing_ok=True)
                self.ping_ok(True)                                    # (not the check after a boot: this one's own job)
                carrier.write_text(up + "\n" * bool(up), newline="\n")
                (self.fake / "on_enable").write_text('echo 1 > "$FAKE/net/wlan0/carrier"\n', newline="\n")
                self.run_for(200)
                self.assertEqual((self.tries(), self.toggles()), (tries, self.ON_OFF * tries))
                self.assertEqual("but the link is down" in self.log(), bool(tries))

    def test_a_test_handheld_can_have_it_during_games(self):
        self.drop(fixed_by=1)
        self.running("/usr/bin/retroarch", "-L", "core.so", "/userdata/roms/snes/A.sfc")
        (self.data / "wifi-wake.games").write_text("")
        self.run_script("lost")
        self.assertEqual(self.tries(), 1)

    def test_connman_gets_its_own_chance_first(self):
        self.drop()
        self.run_for(60)                                               # 40 s without a way out are over at the third look
        self.assertEqual(self.tries(), 0)

    def test_the_tries_get_rarer(self):
        self.drop()
        self.run_for(1500)
        # 1, 1, 2, 3, 5 and 5 minutes apart (each a look or so later, and a try takes a while): not 70 in 25 minutes
        self.assertIn(self.tries(), (6, 7))

    def test_a_connection_that_is_fine_costs_no_program(self):
        self.ping_ok(True)
        self.run_for(1200)
        self.assertEqual((self.toggles(), self.log()), ([], ""))

    def test_it_waits_for_the_game_to_end(self):
        self.drop(fixed_by=1)
        self.running("/usr/bin/retroarch", "-L", "core.so", "/userdata/roms/snes/A.sfc")
        self.run_for(400)
        self.assertEqual(self.tries(), 0)
        shutil.rmtree(self.proc / "777")
        (self.fake / "ww.pid").unlink()
        self.run_for(300)
        self.assertEqual(self.tries(), 1)

    def test_cartshelf_back_from_a_game_asks_for_a_try_now(self):
        """owner 2026-12-18: when a game closes and the Wi-Fi is gone. The network isn't even listed: tried all the same, once per ask"""
        self.drop(services="")
        (self.fake / "now").write_text("")
        self.run_for(30)                                              # one look: far less than LOST
        self.assertEqual(self.tries(), 1)
        self.assertFalse((self.fake / "now").exists())

    def test_asked_while_a_game_still_runs_or_connected(self):
        self.drop()
        (self.fake / "now").write_text("")
        self.running("/usr/bin/retroarch", "-L", "core.so", "/userdata/roms/snes/A.sfc")
        self.run_for(45)
        self.assertEqual(self.tries(), 0)                             # games first
        (self.fake / "ww.pid").unlink()
        shutil.rmtree(self.proc / "777")
        self.ping_ok(True)
        self.wifi(True, True)
        self.route(True)
        (self.fake / "now").write_text("")
        self.run_for(45)
        self.assertEqual((self.tries(), (self.fake / "now").exists()), (0, False))    # nothing to do, and not kept for later

    def test_connected_without_an_address(self):
        """connman says connected, the network gave no address: off and on (with one, a network without a way out, it is left alone)"""
        for addr, tries in (("", 1), ("3: wlan0    inet 169.254.7.7/16 scope link wlan0\n", 1), ("3: wlan0    inet 192.168.1.60/24 scope global wlan0\n", 0)):
            with self.subTest(addr=addr):
                self.setUp()
                self.ping_ok(True)
                self.drop(services=f"*R Home Net             wifi_00aa_{HOME}_managed_psk\n")
                self.wifi(True, True)
                self.fixed("enable", 1)
                (self.fake / "addr").write_text("1: lo    inet 127.0.0.1/8 scope host lo\n" + addr, newline="\n")
                self.run_for(300)
                self.assertEqual(self.tries(), tries)

    def test_cartshelf_itself_is_no_game(self):
        self.drop(fixed_by=1)
        self.running("/bin/bash", "/userdata/roms/ports/cartshelf/app/device/knulli/wifi-wake.sh", "run")
        self.run_script("lost")
        self.assertEqual(self.tries(), 1)

    def test_left_alone(self):
        def conf(text):
            return lambda: (self.fake / "knulli.conf").write_text(text)
        cases = {
            "switched off in the settings": conf("wifi.enabled=0\nwifi.ssid=Home Net\n"),
            "never set up": conf("wifi.enabled=1\n#wifi.ssid=Home Net\n"),
            "switched off in connman only": lambda: self.wifi(False, False),
            "connected, without a way out": lambda: self.wifi(True, True),
            "CartShelf is joining": lambda: ((self.fake / "busy").write_text(""), os.utime(self.fake / "busy", (999990, 999990))),
            "the off switch": lambda: (self.data / "wifi-wake.off").write_text(""),
            "connman is joining": lambda: (self.fake / "services").write_text(f"*Aa Home Net wifi_00aa_{HOME}_managed_psk\n"),
            "out of range": lambda: (self.fake / "services").write_text("    Cafe   wifi_00aa_43616665_managed_psk\n"),
        }
        for name, make in cases.items():
            with self.subTest(name):
                self.setUp()
                self.drop()
                make()
                self.run_script("lost")
                self.assertEqual((self.toggles(), self.asked()), ([], []))

    def test_a_left_over_busy_file_is_ignored(self):
        self.drop()
        (self.fake / "busy").write_text("")
        os.utime(self.fake / "busy", (1000000 - 600, 1000000 - 600))
        self.run_script("lost")
        self.assertEqual(self.tries(), 1)

    def test_out_of_range_one_try_in_a_long_while(self):
        self.drop(services="")                                         # away from home (or a hidden network)
        with mock.patch.dict(os.environ, {"CARTSHELF_WW_FAR": "300"}):  # (900 s on the device)
            self.run_for(300)
            self.assertEqual(self.tries(), 0)
            (self.fake / "ww.pid").unlink()
            self.run_for(500)
        self.assertEqual(self.tries(), 1)

    def test_a_network_without_a_kept_password_gets_two_tries(self):
        self.drop()
        (self.fake / "knulli.conf").write_text("wifi.enabled=1\nwifi.ssid=Home Net\ncartshelf.wifi.unsaved=Home Net\n")
        self.run_for(800)
        self.assertEqual(self.tries(), 2)

    def test_turned_off_while_it_switches_stays_off(self):
        self.drop()
        f = self.bin / "connmanctl"
        f.write_bytes(f.read_bytes() + b'[ "$1" = disable ] && echo "wifi.enabled=0" > "$FAKE/knulli.conf"\ntrue\n')
        self.run_script("lost")
        self.assertEqual(self.toggles(), ["disable wifi"])

    def test_a_wifi_that_does_not_come_on_is_switched_on_later(self):
        """our own off must never leave Wi-Fi off: connman refuses the first 4 switch-ons"""
        self.drop()
        (self.fake / "off_tech").write_text(TECH.format(powered=False, connected=False), newline="\n")
        (self.fake / "on_enable").write_text(
            'cp "$FAKE/off_tech" "$FAKE/tech"\n'
            'if [ "$(grep -c enable "$FAKE/connman.calls")" -ge 5 ]; then\n'
            'cp "$FAKE/good_route" "$FAKE/route"; cp "$FAKE/good_tech" "$FAKE/tech"; fi\n', newline="\n")
        self.run_for(900)
        self.assertEqual(self.toggles(), ["disable wifi"] + ["enable wifi"] * 5)     # (no second "disable")
        self.assertIn("connected again", self.log())

    def test_settings_are_only_read(self):
        self.drop(fixed_by=1)
        before = (self.fake / "knulli.conf").read_bytes()
        self.run_for(600)
        self.assertEqual((self.fake / "knulli.conf").read_bytes(), before)
        code = [x for x in SCRIPT.read_text(encoding="utf-8").splitlines() if not x.lstrip().startswith("#")]
        self.assertFalse([x for x in code if "samba" in x or "smbd" in x or "knulli-services" in x or "conf.set" in x or ">> $CONFS" in x])

class WiringTests(unittest.TestCase):
    def test_custom_sh_starts_it_in_the_background(self):
        s = (ROOT / "device" / "knulli" / "custom.sh").read_text(encoding="utf-8")
        self.assertIn('/bin/bash "$APP/device/knulli/wifi-wake.sh" run "$DATA" > /dev/null 2>&1 < /dev/null &', s)
        self.assertLess(s.index("wifi-wake.sh\" run"), s.index("( run_cartshelf ) &"))   # also when CartShelf can't start
        self.assertGreater(s.index("wifi-wake.sh\" run"), s.index('[ -f "$DATA/disable" ]'))  # not when turned off

    def test_lf_line_endings_and_it_only_sleeps_between_checks(self):
        raw = SCRIPT.read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.startswith(b"#!/bin/bash\n"))
        self.assertNotIn(b"sp-operator.pause", raw)                   # never holds off Knulli's sleep
        self.assertNotIn(b"battery-saver", raw)

    def test_shipped_in_the_handheld_zip(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import make_port
        self.assertIn("device", make_port.APP_ITEMS)
        self.assertFalse(make_port.skipped(Path("device/knulli/wifi-wake.sh")))


if __name__ == "__main__":
    unittest.main()
