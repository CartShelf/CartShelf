"""device/knulli/power-key.sh (2026-12-10, gift readiness): the power key's short press. Nothing in the first minute after boot
(SP 4 slept and woke at 10 / 12 / 16 / 19 s after a power-on whose 1 % screen looked off); screen off / on instead of sleep with
the settings folder's power-key-screen-off; else Knulli's own power-button. A long hold powers off in every case. On a fake
handheld only: fake Knulli tools and a folder as /var/run."""
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "device" / "knulli" / "power-key.sh"
SH = shutil.which("sh")
TOOLS = {
    "power-button": 'echo knulli >> "$FAKE/calls"\n',
    "knulli-shutdown": 'echo "shutdown $*" >> "$FAKE/calls"\n',
    "knulli-brightness": 'echo "brightness $*" >> "$FAKE/calls"\n',
    "knulli-board-capability": 'exit 1\n',
}


@unittest.skipUnless(SH and os.name != "nt" and shutil.which("flock"), "needs sh + flock")
class PowerKey(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake, self.bin, self.run_dir, self.data = (self.tmp / n for n in ("fake", "bin", "run", "data"))
        for d in (self.fake, self.bin, self.run_dir, self.data):
            d.mkdir()
        for name, body in TOOLS.items():
            f = self.bin / name
            f.write_text("#!/bin/sh\n" + body)
            f.chmod(0o755)
        self.uptime(500)

    def uptime(self, secs):
        (self.tmp / "uptime").write_text(f"{secs}.50 100.00\n")

    def press(self, hold=0.0):
        env = {**os.environ, "FAKE": str(self.fake), "PATH": f"{self.bin}:{os.environ.get('PATH', '')}",
               "CARTSHELF_DATA": str(self.data), "CARTSHELF_RUN": str(self.run_dir), "CARTSHELF_UPTIME": str(self.tmp / "uptime"),
               "CARTSHELF_KNULLI_POWER": str(self.bin / "power-button")}
        p = subprocess.Popen([SH, str(SCRIPT)], env=env)
        state = self.run_dir / "power-button.held"

        def release():                      # what power-button-release (KEY_POWER 0) does
            time.sleep(hold + 0.3)
            state.unlink(missing_ok=True)
        t = threading.Thread(target=release)
        t.start()
        p.wait(timeout=20)
        t.join()
        f = self.fake / "calls"
        return f.read_text().split("\n")[:-1] if f.exists() else []

    def test_usual_case_is_knullis_own(self):
        self.assertEqual(self.press(), ["knulli"])

    def test_first_minute_a_short_press_does_nothing_a_hold_powers_off(self):
        self.uptime(12)
        self.assertEqual(self.press(), [])
        self.assertEqual(self.press(hold=2.5), ["shutdown -s"])

    def test_screen_off_instead_of_sleep(self):
        (self.data / "power-key-screen-off").write_text("")
        self.assertEqual(self.press(), ["brightness dispoff"])
        (self.run_dir / "knulli-brightness").write_text("40\n")     # knulli-brightness keeps the level here while off
        self.assertEqual(self.press(), ["brightness dispoff", "brightness dispon"])
        self.assertEqual(self.press(hold=2.5)[-1], "shutdown -s")

    def test_the_press_that_woke_it_does_nothing(self):
        (self.data / "power-key-screen-off").write_text("")
        (self.run_dir / "power-button.wake").write_text("")
        self.assertEqual(self.press(), [])
        self.assertFalse((self.run_dir / "power-button.wake").exists())

    def test_unix_file(self):
        self.assertNotIn(b"\r", SCRIPT.read_bytes())


if __name__ == "__main__":
    unittest.main()
