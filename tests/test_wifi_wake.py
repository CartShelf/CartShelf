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

FAKES = {
    # connman: the state from a file; disable / enable are written down
    "connmanctl": 'case "$1" in technologies) cat "$FAKE/tech" ;; *) echo "$*" >> "$FAKE/connman.calls" ;; esac\n',
    "ping": 'echo "$*" >> "$FAKE/ping.calls"; exit $(cat "$FAKE/ping.exit")\n',
    # (generic example addresses, tools/dev/example_ips.txt: never a real network's)
    "ip": 'echo "default via 192.168.1.1 dev rename_wlan0"; echo "192.168.1.0/24 dev rename_wlan0 scope link"\n',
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
        (self.fake / "clock").write_text("1000000")

    def wifi(self, powered, connected):
        (self.fake / "tech").write_text(TECH.format(powered=powered, connected=connected))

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
                   CARTSHELF_WW_GAP="0")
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
        return f.read_text().split("\n")[:-1] if f.exists() else []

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
