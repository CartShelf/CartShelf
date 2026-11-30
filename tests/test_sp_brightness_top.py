"""The RG SP's brightness top (SP operator, 2026-11-28; owner: "Fix it"): Knulli's `brightness set` turns 255 into 200 (78 %), so
holding MENU + Vol+ (and the Display slider at 100) went 98 % -> 78 %. CartShelf now asks for 254 at most: volume-key.sh steps the
brightness itself (5 % steps, repeated while held), Device.set_backlight uses `brightness set`, and the level card shows 254 as 100 %.
A made-up `brightness` program and made-up files only; nothing of this PC's screen is touched."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import device, osd  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "device" / "knulli" / "volume-key.sh"
SH = shutil.which("sh")
FAKE = """#!/bin/sh
# made-up Knulli `brightness`: get / set a raw value kept in a file; 255 becomes 200 as the real one does
case "$1" in
	get) cat "$LIGHT_FILE" ;;
	set) v=$2; [ "$v" -ge 255 ] && v=200; echo "$v" > "$LIGHT_FILE"; echo "$v" >> "$LIGHT_FILE.log" ;;
esac
"""


class Numbers(unittest.TestCase):
    def test_raw_for_a_percent(self):
        self.assertEqual(osd.LIGHT_TOP, 254)
        for pct, raw in ((100, 254), (95, 241), (50, 127), (5, 13), (0, 1), (120, 254)):
            self.assertEqual(device.light_raw(pct), raw, pct)

    def test_the_card_shows_254_and_255_as_100(self):
        with tempfile.TemporaryDirectory() as tmp:
            disp = Path(tmp) / "sys"
            b = osd.Backlight(classes=str(Path(tmp) / "none" / "*" / "brightness"), disp=disp, program=[])
            text = "\tlcd output\tbacklight({})\tfps:60.2\n"
            for raw, pct in ((254, 100), (255, 100), (241, 95), (13, 5), (200, 79)):
                disp.write_text(text.format(raw))
                self.assertEqual(b.percent(), pct, raw)
            for pct in range(5, 101, 5):                                   # every step of the slider and the keys shows as itself
                disp.write_text(text.format(device.light_raw(pct)))
                self.assertEqual(b.percent(), pct, pct)

    def test_the_slider_asks_brightness_for_254(self):
        dev = device.Device.__new__(device.Device)
        dev.live = True
        calls = []
        dev.run = lambda *cmd, timeout=10: calls.append(cmd) or ""
        with mock.patch("glob.glob", return_value=[]), mock.patch("shutil.which", lambda n: "/usr/bin/brightness" if n == "brightness" else None):
            self.assertTrue(dev.set_backlight(100))
            self.assertTrue(dev.set_backlight(5))
        self.assertEqual(calls, [("brightness", "set", "254"), ("brightness", "set", "13")])

    def test_without_the_program_knulli_s_never_asked_for_100(self):
        dev = device.Device.__new__(device.Device)
        dev.live, calls = True, []
        dev.run = lambda *cmd, timeout=10: calls.append(cmd) or None
        dev.conf = mock.Mock()
        with mock.patch("glob.glob", return_value=[]), mock.patch("shutil.which", lambda n: None):
            dev.set_brightness(100)
        self.assertEqual(calls, [("batocera-brightness", "99")])                   # (99 % = raw 252, not the 255 that becomes 200)


@unittest.skipUnless(SH, "no sh")
class Keys(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        bin_ = self.dir / "bin"
        bin_.mkdir()
        (bin_ / "brightness").write_bytes(FAKE.encode())
        os.chmod(bin_ / "brightness", 0o755)
        (bin_ / "volume-button-release").write_bytes(b'#!/bin/sh\nrm -f "$CARTSHELF_HELD"\n')        # Knulli's let-go: its held file goes
        self.light = self.dir / "light"
        self.held = self.dir / "held"
        self.env = dict(os.environ, PATH=str(bin_) + os.pathsep + os.environ.get("PATH", ""), LIGHT_FILE=str(self.light),
                        CARTSHELF_BRI_MARK=str(self.dir / "mark"), CARTSHELF_HELD=str(self.held),
                        CARTSHELF_BRI_LOOP=str(self.dir / "loop"), CARTSHELF_BRI_FIRST="0.3", CARTSHELF_BRI_EVERY="0.05",
                        CARTSHELF_BRI_OLD_MARK=str(self.dir / "old-mark"), CARTSHELF_KEY_DOWN=str(self.dir / "down"),
                        CARTSHELF_KEY_UP=str(self.dir / "up"), CARTSHELF_VOLUME_BUTTON_RELEASE=str(bin_ / "volume-button-release"))

    def press(self, key, raw, until=None):
        self.light.write_text(f"{raw}\n")
        log = Path(str(self.light) + ".log")
        if log.exists():
            log.unlink()
        p = subprocess.Popen([SH, str(SCRIPT), key], env=self.env)
        if until is not None:                                       # held until the light reaches `until` (a slow PC: up to 20 s)
            end = time.monotonic() + 20
            while time.monotonic() < end and self.light.read_text().split()[:1] != [str(until)]:
                time.sleep(0.05)
            time.sleep(0.6)                                         # still held at the top: nothing more may be asked
        else:
            time.sleep(0.15)
        subprocess.run([SH, str(SCRIPT), "release"], env=self.env, timeout=10)   # let go: the release rule (2026-11-28)
        p.wait(10)
        return int(self.light.read_text().split()[0]), (log.read_text().split() if log.exists() else [])

    def test_one_press_one_5_percent_step(self):
        self.assertEqual(self.press("briup", 249)[0], 254)          # 98 % -> 100 % = 254, never 255 (which becomes 200)
        self.assertEqual(self.press("briup", 254), (254, []))        # at the top: nothing asked
        self.assertEqual(self.press("briup", 255), (255, []))        # (255 already: shown as 100 %, nothing asked)
        self.assertEqual(self.press("bridown", 254)[0], 241)        # 100 -> 95 %
        self.assertEqual(self.press("bridown", 13), (13, []))        # 5 % is the bottom
        self.assertEqual(self.press("briup", 10)[0], 13)            # 4 % (between steps) -> 5 %: onto the 5 % steps
        self.assertEqual(self.press("bridown", 100)[0], 89)         # 39 % -> 35 %
        self.assertTrue(self.held.parent.joinpath("mark").exists())  # the card's brightness mark

    def test_held_it_repeats_to_the_top_and_stays(self):
        top, asked = self.press("briup", 127, until=254)             # 50 % held: 55 ... 100, then no more
        self.assertEqual(top, 254)
        self.assertEqual(asked, [str(device.light_raw(p)) for p in range(55, 101, 5)])
        self.assertNotIn("255", asked)
        self.assertNotIn("200", asked)

    def test_a_tap_whose_release_ran_first_is_one_step(self):
        """2026-11-28: triggerhappy may run the release handler before the press's own; the press then sees the key already up."""
        self.light.write_text("127\n")
        subprocess.run([SH, str(SCRIPT), "release"], env=self.env, timeout=10)
        subprocess.Popen([SH, str(SCRIPT), "briup"], env=self.env).wait(10)
        time.sleep(0.6)
        self.assertEqual(self.light.read_text().split()[0], str(device.light_raw(55)))   # 50 % -> 55 %, once
        self.assertFalse(self.held.exists())                                              # its own held file: gone

    def test_the_line_ends_lf(self):
        self.assertNotIn(b"\r", SCRIPT.read_bytes())


if __name__ == "__main__":
    unittest.main()
