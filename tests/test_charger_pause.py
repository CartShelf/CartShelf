"""device/knulli/charger-pause.sh (owner's pick A, 2026-12-01: "Sleep after ..., not charging"): CartShelf's pause file in
/var/run/battery-saver follows the charger, so Knulli's sleep hook skips while the SP charges. A made-up /sys/class/power_supply (the SP's
own: axp2202-battery + axp2202-usb, SP operator), a made-up udevadm and a temporary pause path; nothing real is touched."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "device" / "knulli" / "charger-pause.sh"
BASH = shutil.which("bash")


def write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode())


@unittest.skipUnless(BASH, "needs bash")
class ChargerPause(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.data, self.power, self.tmp = self.d / "data", self.d / "power", self.d / "tmp"
        self.pause = self.d / "run" / "battery-saver" / "cartshelf-charging.pause"
        for p in (self.data, self.tmp):
            p.mkdir()
        self.supply(usb=1, status="Full")
        self.env = {**os.environ, "CARTSHELF_POWER": self.power.as_posix(), "CARTSHELF_CHARGE_PAUSE": self.pause.as_posix(),
                    "CARTSHELF_TMP": self.tmp.as_posix(), "CARTSHELF_CHARGER_PID": (self.d / "charger.pid").as_posix()}

    def supply(self, usb, status):
        write(self.power / "axp2202-battery" / "type", "Battery\n")
        write(self.power / "axp2202-battery" / "capacity", "100\n")
        write(self.power / "axp2202-battery" / "status", status + "\n")
        write(self.power / "axp2202-usb" / "type", "USB\n")
        write(self.power / "axp2202-usb" / "online", f"{usb}\n")

    def rule(self, on=True):
        f = self.data / "awake-on-charger"
        if on:
            f.write_text("x")
        else:
            f.unlink(missing_ok=True)

    def run_script(self, *args, env=None, timeout=60):
        return subprocess.run([BASH, SCRIPT.as_posix(), *args], env=env or self.env, capture_output=True, text=True, timeout=timeout)

    def test_check_follows_the_rule_and_the_charger(self):
        for rule, usb, status, paused in ((True, 1, "Full", True), (True, 1, "Charging", True), (True, 0, "Discharging", False),
                                          (True, 0, "Charging", True),            # (no online file seen as 1: the battery says so)
                                          (False, 1, "Full", False)):
            with self.subTest(rule=rule, usb=usb, status=status):
                self.rule(rule)
                self.supply(usb, status)
                self.assertEqual(self.run_script("check", self.data.as_posix()).returncode, 0)
                self.assertEqual(self.pause.exists(), paused)

    def test_watch_checks_at_each_power_event(self):
        """A made-up udevadm: one event with the charger in, then the charger out and one more event, then it ends."""
        fake = self.d / "bin" / "udevadm"
        write(fake, "#!/bin/bash\n"
                    'echo "KERNEL[1.0] change /devices/platform/axp2202-usb/power_supply/axp2202-usb (power_supply)"\n'
                    f'sleep 0.5; echo 0 > "{(self.power / "axp2202-usb" / "online").as_posix()}"; '
                    f'echo Discharging > "{(self.power / "axp2202-battery" / "status").as_posix()}"\n'
                    'echo "KERNEL[2.0] change /devices/platform/axp2202-usb/power_supply/axp2202-usb (power_supply)"\n'
                    'echo "KERNEL[2.1] add /devices/platform/other (input)"\n')
        fake.chmod(0o755)
        self.rule(True)
        r = self.run_script("watch", self.data.as_posix(), env={**self.env, "CARTSHELF_UDEVADM": fake.as_posix()})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.pause.exists())                              # unplugged at the last event: the sleep is back
        self.assertEqual(list(self.tmp.iterdir()), [])                     # its pipe is gone
        self.assertFalse((self.d / "charger.pid").exists())                # and its pid file

    def test_no_choice_nothing_runs(self):
        """A plain "15 min": watch ends at once, udevadm is never started (the no-overhead rule)."""
        fake = self.d / "bin" / "udevadm"
        marker = self.d / "udevadm-ran"
        write(fake, f'#!/bin/bash\n: > "{marker.as_posix()}"\nsleep 30\n')
        fake.chmod(0o755)
        self.rule(False)
        r = self.run_script("watch", self.data.as_posix(), env={**self.env, "CARTSHELF_UDEVADM": fake.as_posix()}, timeout=20)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(marker.exists())
        self.assertFalse((self.d / "charger.pid").exists())

    def test_it_ends_by_itself_once_the_choice_is_gone(self):
        fake = self.d / "bin" / "udevadm"
        flag = self.data / "awake-on-charger"
        write(fake, "#!/bin/bash\n"
                    f'rm -f "{flag.as_posix()}"\n'                                    # (the row went back to a plain time)
                    'echo "KERNEL[1.0] change /devices/platform/axp2202-usb/power_supply/axp2202-usb (power_supply)"\n'
                    "sleep 30\n")
        fake.chmod(0o755)
        self.rule(True)
        started = time.monotonic()
        r = self.run_script("watch", self.data.as_posix(), env={**self.env, "CARTSHELF_UDEVADM": fake.as_posix()}, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertLess(time.monotonic() - started, 20)                    # at that event, not when udevadm ends
        self.assertFalse(self.pause.exists())
        self.assertFalse((self.d / "charger.pid").exists())

    def test_a_term_stops_udevadm_too(self):
        """The loop ending: nothing stays blocked on the kernel's events."""
        fake = self.d / "bin" / "udevadm"
        pidfile = self.d / "udevadm.pid"
        write(fake, f'#!/bin/bash\necho $$ > "{pidfile.as_posix()}"\nexec sleep 60\n')
        fake.chmod(0o755)
        driver = self.d / "drive.sh"
        write(driver, "#!/bin/bash\n"
                      f'"$BASH" "{SCRIPT.as_posix()}" watch "{self.data.as_posix()}" &\n'
                      "w=$!\n"
                      f'for i in $(seq 1 100); do [ -s "{pidfile.as_posix()}" ] && break; sleep 0.1; done\n'
                      'kill -TERM "$w"; wait "$w"; echo "watch ended $?"\n'
                      f'sleep 0.5; if kill -0 "$(cat "{pidfile.as_posix()}")" 2>/dev/null; then echo "udevadm alive"; else echo "udevadm gone"; fi\n')
        r = subprocess.run([BASH, driver.as_posix()], env={**self.env, "CARTSHELF_UDEVADM": fake.as_posix(), "BASH": BASH},
                           capture_output=True, text=True, timeout=60)
        self.assertIn("watch ended", r.stdout, r.stderr)
        self.assertIn("udevadm gone", r.stdout)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_usage_and_unix_lines(self):
        self.assertEqual(self.run_script("sideways").returncode, 1)
        self.assertNotIn(b"\r", SCRIPT.read_bytes())


class WatchOnlyWithTheChoice(unittest.TestCase):
    """cartshelf/knulli_saver.charger_watch: started detached only with a ", not charging" choice, stopped without it."""

    def test_start_stop_and_nothing(self):
        import signal
        import sys
        from unittest import mock
        sys.path.insert(0, str(ROOT))
        from cartshelf import knulli_saver as ks
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        data, proc, pidfile = d / "data", d / "proc", d / "charger.pid"
        data.mkdir()
        proc.mkdir()
        started = []
        popen = lambda cmd, **kw: started.append((cmd, kw))               # noqa: E731
        self.assertEqual(ks.charger_watch(data, pidfile=pidfile, proc=proc, popen=popen), "")    # plain time, none running: nothing
        self.assertEqual(started, [])
        (data / ks.AWAKE_FLAG).write_text("x")
        self.assertEqual(ks.charger_watch(data, pidfile=pidfile, proc=proc, popen=popen), "started")
        cmd, kw = started[0]
        self.assertEqual(cmd[2:], ["watch", str(data)])
        self.assertTrue(kw["start_new_session"])                           # (keeps running while CartShelf is closed for a game)
        (proc / "4242").mkdir()
        (proc / "4242" / "cmdline").write_bytes(b"/bin/sh\0/userdata/system/cartshelf/app/device/knulli/charger-pause.sh\0watch\0")
        pidfile.write_text("4242\n")
        self.assertEqual(ks.charger_watch(data, pidfile=pidfile, proc=proc, popen=popen), "")    # running: not twice
        self.assertEqual(len(started), 1)
        (data / ks.AWAKE_FLAG).unlink()
        with mock.patch("os.kill") as kill:
            self.assertEqual(ks.charger_watch(data, pidfile=pidfile, proc=proc, popen=popen), "stopped")
        kill.assert_called_once_with(4242, signal.SIGTERM)
        (proc / "4242" / "cmdline").write_bytes(b"something-else\0")       # the pid used again by another program: left alone
        (data / ks.AWAKE_FLAG).write_text("x")
        self.assertIsNone(ks.watching(pidfile, proc))

        with mock.patch("os.kill") as kill:
            self.assertFalse(ks.stop_charger_watch(pidfile, proc))        # (another program's pid: never signalled)
        kill.assert_not_called()
        (proc / "4242" / "cmdline").write_bytes(b"/bin/sh\0charger-pause.sh\0watch\0")
        with mock.patch("os.kill") as kill:
            self.assertTrue(ks.stop_charger_watch(pidfile, proc))         # control Off (2026-12-21): stopped whatever the choice says
        kill.assert_called_once_with(4242, signal.SIGTERM)

class SameRuleInPython(unittest.TestCase):
    def test_the_sp_layout(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from cartshelf import knulli_saver as ks
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        for usb, status, want in ((1, "Full", True), (0, "Discharging", False), (0, "Charging", True)):
            with self.subTest(usb=usb, status=status):
                write(d / "axp2202-battery" / "type", "Battery\n")
                write(d / "axp2202-battery" / "capacity", "100\n")
                write(d / "axp2202-battery" / "status", status + "\n")
                write(d / "axp2202-usb" / "type", "USB\n")
                write(d / "axp2202-usb" / "online", f"{usb}\n")
                self.assertEqual(ks.on_charger(d), want)


if __name__ == "__main__":
    unittest.main()
